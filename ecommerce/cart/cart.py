from decimal import Decimal

from catalog.models import Product
from promotions.pricing import get_effective_price, quantize_price, with_store_prices


class CartError(Exception):
    """Raised when an item cannot be added/updated (stock, inactive, ...)."""


class Cart:
    """Session-based cart.

    SECURITY / PRICING MODEL
    ------------------------
    Only ``quantity`` is authoritative in the session.  The ``price`` stored
    alongside it is a *display cache* only — every read (``__iter__``,
    ``get_total``) re-prices each line from the database via
    ``promotions.pricing.get_effective_price`` so flash-sale / offer prices
    are always current and a tampered session or browser can never set the
    price that is charged.
    """

    MAX_QTY_PER_LINE = 10

    def __init__(self, request):
        self.session = request.session
        cart = self.session.get('cart')
        if not isinstance(cart, dict):
            cart = self.session['cart'] = {}
        self.cart = cart
        self._priced_cache = None
        self._products = {}

    # ------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------
    def add(self, product, quantity=1, override=False):
        """Add ``quantity`` units (or set the line to ``quantity`` when
        ``override``).  Silently clamps to the purchasable maximum; use
        ``add_validated`` when you need the error surfaced."""
        pid = str(product.id)
        quantity = max(int(quantity), 0)
        current = self.cart.get(pid, {}).get('quantity', 0)
        new_qty = quantity if override else current + quantity

        price = get_effective_price(product)
        return self._set_line(product, min(new_qty, self.quantity_limit(price)), price)

    def _set_line(self, product, new_qty, price):
        pid = str(product.pk)

        if new_qty <= 0:
            self.remove(product)
            return 0

        self.cart[pid] = {
            'quantity': new_qty,
            # display cache only — recomputed on every read
            'price': str(price.unit_price),
        }
        self.save()
        return new_qty

    def add_validated(self, product, quantity=1, override=False, *, price=None):
        """Like ``add`` but raises ``CartError`` with a user-friendly message
        instead of clamping.  Returns the resulting line quantity."""
        try:
            quantity = int(quantity)
        except (TypeError, ValueError):
            raise CartError('Invalid quantity.')
        if quantity < 1:
            raise CartError('Quantity must be at least 1.')
        if not product.is_active:
            raise CartError(f'"{product.name}" is no longer available.')
        if not product.in_stock:
            raise CartError(f'"{product.name}" is out of stock.')

        pid = str(product.id)
        current = 0 if override else self.cart.get(pid, {}).get('quantity', 0)
        requested = current + quantity
        price = price or get_effective_price(product)
        limit = self.quantity_limit(price)

        if requested > limit:
            if current >= limit:
                raise CartError(
                    f'You already have the maximum available quantity ({limit}) of "{product.name}" in your cart.'
                )
            raise CartError(
                f'Only {limit} unit(s) of "{product.name}" can be purchased right now.'
            )
        return self._set_line(product, requested, price)

    def remove(self, product):
        pid = str(product.id)
        if pid in self.cart:
            del self.cart[pid]
            self.save()

    def save(self):
        self.session.modified = True
        self._priced_cache = None

    def clear(self):
        self.session.pop('cart', None)
        self.session['cart'] = {}
        self.save()

    # ------------------------------------------------------------------
    # Limits
    # ------------------------------------------------------------------
    def max_quantity_for(self, product):
        """Purchasable ceiling for one line: flash-sale cap / product stock,
        further capped by ``MAX_QTY_PER_LINE``."""
        return self.quantity_limit(get_effective_price(product))

    @classmethod
    def quantity_limit(cls, price):
        return max(0, min(price.max_quantity, cls.MAX_QTY_PER_LINE))

    # ------------------------------------------------------------------
    # Reads (always re-priced from DB)
    # ------------------------------------------------------------------
    def load_products(self, *extra_ids):
        """Batch fresh prices and images for this request, including a proposed addition."""
        ids = set(self.cart).union(map(str, extra_ids))
        missing = ids.difference(self._products)
        if missing:
            products = with_store_prices(Product.objects.filter(pk__in=missing))
            self._products.update((str(product.pk), product) for product in products)
        return self._products

    def _priced_items(self):
        if self._priced_cache is not None:
            return self._priced_cache

        products = self.load_products()
        items = []
        for pid, data in self.cart.items():
            product = products.get(pid)
            if product is None:
                continue  # product deleted — skip without crashing
            ep = get_effective_price(product)
            qty = int(data.get('quantity', 0))
            unit = ep.unit_price
            items.append({
                'product': product,
                'quantity': qty,
                'price': unit,
                'original_price': ep.original_price,
                'total': quantize_price(unit * qty),
                'original_total': quantize_price(ep.original_price * qty),
                'savings': quantize_price(ep.savings * qty),
                'is_discounted': ep.is_discounted,
                'discount_percent': ep.discount_percent,
                'price_source': ep.source,
                'flash_sale': ep.flash_sale,
                'max_quantity': max(0, min(ep.max_quantity, self.MAX_QTY_PER_LINE)),
            })
        self._priced_cache = items
        return items

    def __iter__(self):
        for item in self._priced_items():
            yield item

    def __len__(self):
        return sum(int(item.get('quantity', 0)) for item in self.cart.values())

    def get_total(self):
        return quantize_price(sum((item['total'] for item in self._priced_items()), Decimal('0.00')))

    def get_original_total(self):
        return quantize_price(sum((item['original_total'] for item in self._priced_items()), Decimal('0.00')))

    def get_savings(self):
        return quantize_price(self.get_original_total() - self.get_total())

    def sync_prices(self):
        """Refresh the per-line 'last seen' price cache in the session and
        return a list of ``(product, old_price, new_price)`` for lines whose
        effective price changed (e.g. a flash sale ended or sold out).
        Checkout uses this to force the customer to re-confirm the cart."""
        changes = []
        for item in self._priced_items():
            pid = str(item['product'].id)
            old = self.cart.get(pid, {}).get('price')
            new = str(item['price'])
            if old is not None and old != new:
                changes.append((item['product'], Decimal(old), item['price']))
            if old != new:
                self.cart[pid]['price'] = new
                self.session.modified = True
        return changes

    def validate_stock(self):
        """Return a list of (product, requested, available) problems — used by
        checkout to refuse orders that can no longer be fulfilled."""
        problems = []
        for item in self._priced_items():
            available = item['max_quantity']
            if item['quantity'] > available or not item['product'].is_active:
                problems.append((item['product'], item['quantity'], available))
        return problems
