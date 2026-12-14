import json
from datetime import timedelta
from typing import Literal
from pydantic import Field

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Count, Exists, OuterRef, Sum
from django.urls import reverse
from django.utils import timezone

from cart.cart import Cart
from gamification.models import GamificationProfile, Mission, MissionProgress, Reward
from orders.models import OrderItem
from payments import razorpay, upi
from payments.models import Payment
from promotions.coupons import CouponError, pricing_summary, selected_coupon
from promotions.pricing import get_effective_price
from wishlist.utils import get_wishlist_products

from .shop import CARD_LIMIT, SEARCH_LIMIT, Args, ProductArgs, card, eligible_coupons, public_product, storefront_products


class PromotionArgs(Args):
    kind: Literal['all', 'flash_sale'] = 'all'


class ActivityArgs(ProductArgs):
    kind: Literal['trending', 'together'] = 'trending'


class AccountArgs(Args):
    view: Literal['cart', 'cart_discount', 'wishlist', 'wishlist_sales', 'coupons', 'coupon_check',
                  'coupon_expiry', 'points', 'rewards', 'missions']


def link_panel(turn, route, label, items=None, args=()):
    turn.panel = {'kind': 'link' if items is None else 'items', 'url': reverse(route, args=args), 'label': label}
    if items is not None:
        turn.panel['items'] = items


def active_promotions(turn, args):
    turn.topic = 'promotions'
    matches = []
    for product in storefront_products().filter(stock__gt=0).order_by('pk')[:SEARCH_LIMIT]:
        price = get_effective_price(product)
        if not price.is_discounted or (args.kind == 'flash_sale' and not price.flash_sale):
            continue
        promo = price.flash_sale or price.offer
        matches.append((card(product, price), promo.end_date))
    matches.sort(key=lambda entry: (entry[1], -entry[0]['discount_percent']))
    rows = []
    for row, ends in matches[:CARD_LIMIT]:
        row['ends_at'] = ends.isoformat()
        rows.append(row)
    turn.remember(rows)
    if args.kind == 'flash_sale':
        link_panel(turn, 'flash_sales', 'View flash sales')
    else:
        link_panel(turn, 'offers', 'View offers')
    return {'products': [{**public_product(row), 'ends_at': row['ends_at']} for row in rows]}


def shopping_activity(turn, args):
    turn.topic = 'shopping_activity'
    # Aggregate store sales. Return only public products, never order identifiers or purchasers.
    recent = OrderItem.objects.filter(product__is_active=True, order__payment_demo=False, order__created_at__gte=timezone.now() - timedelta(days=30),
                                      order__status='delivered').exclude(order__payment_status='failed')
    if args.kind == 'together':
        product = turn.get_product(args.product_id, args.query)
        if not product:
            return {'needs_product': True, 'products': []}
        recent = recent.filter(order_id__in=recent.filter(product=product).values('order_id')).exclude(product=product)
        # Only show a pattern when it appears in more than one completed order.
        ranked = (recent.values('product_id').annotate(total=Count('order_id', distinct=True)).filter(total__gte=2)
                  .order_by('-total', 'product_id'))
    else:
        ranked = recent.values('product_id').annotate(total=Sum('quantity')).order_by('-total', 'product_id')
    ids = list(ranked.values_list('product_id', flat=True)[:CARD_LIMIT * 2])
    products = storefront_products().filter(pk__in=ids, stock__gt=0).in_bulk()
    rows = [card(products[pk]) for pk in ids if pk in products][:CARD_LIMIT]
    turn.remember(rows)
    return {'products': [public_product(row) for row in rows], 'days': 30}


def account_help(turn, args):
    turn.private = True
    user = turn.request.user
    view = args.view
    if view in ('cart', 'cart_discount'):
        turn.topic = 'cart'
        cart = Cart(turn.request)
        subtotal = cart.get_total()
        try:
            applied = selected_coupon(turn.request, subtotal) if user.is_authenticated else None
            coupon_note = ''
        except CouponError:
            applied = None
            coupon_note = ' The previously selected coupon no longer applies. Check the cart to review it.'
        quote = pricing_summary(subtotal, applied)
        rows = [f'{item["product"].name} × {item["quantity"]} · ₹{item["price"]:,.2f} each' for item in list(cart)[:6]]
        if view == 'cart_discount':
            turn.local_answer = (f'Your cart saves ₹{cart.get_savings():,.2f} from product promotions and '
                                 f'₹{quote["discount_amount"]:,.2f} from the applied coupon.{coupon_note}')
        else:
            turn.local_answer = (f'Your cart has {len(cart)} item(s). The subtotal is ₹{subtotal:,.2f} and the '
                                 f'current total after coupons is ₹{quote["total_after_discount"]:,.2f}.{coupon_note}')
        link_panel(turn, 'cart', 'Open cart', rows)
        return
    if view in ('wishlist', 'wishlist_sales'):
        turn.topic = 'wishlist'
        products = get_wishlist_products(turn.request)
        discounted = []
        if view == 'wishlist_sales':
            for product in products.select_related('category').prefetch_related('images', 'flash_sales')[:SEARCH_LIMIT]:
                price = get_effective_price(product)
                if price.is_discounted and product.in_stock:
                    discounted.append(card(product, price))
            turn.remember(discounted)
            turn.local_answer = ('These available products in your wishlist have active price reductions.' if discounted else
                                 'I found no available products on sale in your wishlist.')
        else:
            turn.local_answer = f'Your wishlist has {products.count()} available product(s).'
        link_panel(turn, 'wishlist', 'Open wishlist', list(products.values_list('name', flat=True)[:6]) if view == 'wishlist' else None)
        return
    turn.topic = 'coupons' if view.startswith('coupon') else 'rewards'
    if not user.is_authenticated:
        turn.local_answer = f'Sign in to see your {turn.topic} securely.'
        link_panel(turn, 'login', 'Sign in')
        return
    if view.startswith('coupon'):
        coupon_help(turn, view)
    else:
        rewards_help(turn, view)


def coupon_help(turn, view):
    coupons = eligible_coupons(turn.request.user)
    if view == 'coupons':
        turn.local_answer = ('Here are the active coupons available to your account. Eligibility is checked at checkout.'
                             if coupons else 'There are no active coupons available to your account right now.')
    else:
        subtotal = Cart(turn.request).get_total()
        try:
            coupon = selected_coupon(turn.request, subtotal)
        except CouponError as exc:
            turn.local_answer = f'The selected coupon cannot be applied: {exc}'
        else:
            if coupon:
                expiry = getattr(coupon, 'expires_at', None) or coupon.expiry_date
                turn.local_answer = f'Your selected coupon {coupon.code} expires on {timezone.localtime(expiry):%d %b %Y at %I:%M %p}.'
                if view == 'coupon_check':
                    turn.local_answer = f'Your selected coupon {coupon.code} is valid for the current cart subtotal.'
            elif view == 'coupon_expiry':
                turn.local_answer = 'Select a coupon in your cart to check its specific expiry. Dates for available coupons are shown below.'
            else:
                turn.local_answer = ('Select the coupon in your cart to check it against your subtotal. Expiry, usage limits, '
                                     'and minimum order value can affect eligibility.')
    turn.panel = {'kind': 'coupons', 'coupons': coupons, 'url': reverse('my_coupons')}


def rewards_help(turn, view):
    user = turn.request.user
    if view == 'missions':
        progress = {m.mission_id: m for m in MissionProgress.objects.filter(user=user, date=timezone.now().date())}
        rows = []
        for mission in Mission.objects.filter(is_active=True).exclude(mission_type='review')[:6]:
            current = progress.get(mission.pk)
            count = current.current_count if current else 0
            rows.append(f'{mission.title} · {count}/{mission.target_count} · {mission.reward_xp} XP')
        turn.local_answer = 'These missions are available for your account today.' if rows else 'There are no active shopping missions to show.'
        link_panel(turn, 'gamification_dashboard', 'Open shopping missions', rows)
        return
    profile = GamificationProfile.objects.filter(user=user).first()
    balance = profile.available_points if profile else 0
    if view == 'points':
        turn.local_answer = f'Your available rewards balance is {balance:,} points.'
        link_panel(turn, 'gamification_dashboard', 'Open rewards dashboard')
        return
    rewards = Reward.objects.filter(is_active=True, points_required__lte=balance).exclude(stock=0)[:6]
    rows = [] if profile and profile.is_suspended else [f'{reward.name} · {reward.points_required} points' for reward in rewards]
    turn.local_answer = 'Open the Reward Shop and select a reward you qualify for. Cartify checks your balance and availability before redemption.'
    link_panel(turn, 'gamification_rewards', 'Open Reward Shop', rows)


GUIDANCE = {
    'apply_coupon': ('Open your cart or checkout, choose an eligible coupon or enter its code, and select Apply.', 'cart', 'Open cart'),
    'spin': ('Open Spin & Win to check your eligibility and spin for an available reward.', 'spin_win', 'Open Spin & Win'),
    'discount': ('Compare the active offers, flash sales, and eligible coupons. The checkout total reflects the promotion rules and any valid applied coupon.', 'offers', 'View offers'),
    'checkout': ('Add products to your cart, proceed to checkout, confirm the delivery details and choose an available payment method before placing the order.', 'cart', 'Open cart'),
    'cancel': ('Open My Payments to cancel an eligible unconfirmed UPI order. If money left your account, keep the bank reference and submit it for reconciliation.', 'payment_history', 'My Payments'),
    'returns': ('Open a delivered item in My Orders for the deadline and options. Choose a quantity, add evidence and confirm pickup preferences. The default is seven days unless the product policy differs.', 'my_orders', 'My orders'),
    'refund': ('For returned items, open My Returns to track review and download verified refund receipts. For other UPI payment issues, open My Payments.', 'returns', 'My returns'),
    'damaged': ('Keep the packaging and take photos of the damage. Open the order to find its reference and retain it when raising the issue with the store.', 'my_orders', 'My orders'),
    'signup': ('Select Sign up and complete the registration form to create a Cartify account.', 'register', 'Sign up'),
    'password': ('A password reset form is not currently available. If email login is configured, use an email code to regain access.', 'otp_login', 'Open email login'),
    'google_auth': ('Google sign-in is not currently enabled. Use your Cartify password, or an email code when email login is available.', 'login', 'Sign in'),
    'phone': ('Sign in, open My Profile, and edit your mobile number in the profile form.', 'profile', 'Open My Profile'),
    'address': ('Update your address in My Profile or review and change the delivery details during checkout.', 'profile', 'Open My Profile'),
    'support': ('Cartify does not currently publish a working support contact on the site. For order information, use My orders and keep the order reference handy.', 'my_orders', 'My orders'),
    'login': ('Check the email and password you registered with. If email delivery is configured, you can also try signing in with a code.', 'login', 'Open sign-in'),
    'language': ('Open the globe icon in the navigation bar and select your preferred website language.', None, ''),
    'dark_mode': ('Select the moon or sun icon in the navigation bar to switch between light and dark mode.', None, ''),
    'privacy': ('Cartify requires authentication for account information. Keep your password, email codes, and payment details out of chat.', None, ''),
    'ratings': ('Cartify shows approved customer reviews on product pages when available. Use the product reviews tool for actual ratings and review text.', 'product_list', 'Browse products'),
    'alerts': ('Open AI Price Comparison for a product to set an alert for its delivered total. Open My price alerts to manage alerts.', 'market_alerts', 'My price alerts'),
    'marketplaces': ('AI Price Comparison shows Cartify and fresh, approved retailer offers when authorized data is available. Ask which product to compare.', 'product_list', 'Browse products'),
}


class GuidanceArgs(Args):
    topic: Literal['apply_coupon', 'spin', 'discount', 'checkout', 'cancel', 'returns', 'refund', 'damaged',
                   'signup', 'password', 'google_auth', 'phone', 'address', 'support', 'login', 'language',
                   'dark_mode', 'privacy', 'ratings', 'alerts', 'marketplaces', 'payment', 'upi']


def storefront_guidance(turn, args):
    turn.topic = 'support'
    if args.topic == 'marketplaces':
        return compare_external_prices(turn, ProductArgs())
    if args.topic in ('payment', 'upi'):
        if upi.configuration():
            payment = ('Cartify offers Cash on Delivery and UPI Scan & Pay for signed-in customers. Use PhonePe or a compatible UPI app, then submit your bank reference in My Payments. Cartify verifies the transfer manually. Never share your UPI PIN or OTP.')
        elif razorpay.configured():
            payment = 'Cash on Delivery is available. Cartify also has Razorpay Checkout in test mode; it does not accept real payments.'
        else:
            payment = 'Cash on Delivery is available. Online payments, including UPI, are currently unavailable.'
        answer, route, label = payment, 'payment_history', 'My Payments'
    else:
        answer, route, label = GUIDANCE[args.topic]
    if args.topic == 'alerts' and (product := turn.get_product()):
        turn.add_card(product)
        link_panel(turn, 'market_alert_edit', 'Set Price Alert', args=(product.slug,))
    elif route:
        link_panel(turn, route, label)
    return {'answer': answer}


def compare_external_prices(turn, args):
    from promotions.price_compare.ai import comparison_facts
    from promotions.price_compare.service import collect_offers

    turn.topic = 'market_prices'
    product = turn.get_product(args.product_id, args.query)
    if product is None:
        return {'found': False, 'next_step': 'Ask which Cartify product or model to compare.'}
    turn.add_card(product)
    facts = comparison_facts(product, collect_offers(product, presentation=False))
    data = json.loads(json.dumps(facts, cls=DjangoJSONEncoder))
    turn.panel = {'kind': 'market_prices', 'url': reverse('market_compare', args=[product.slug]),
                  'offers': data['offers'], 'best_store': data['best_store'], 'savings': data['max_savings']}
    return data


class PaymentArgs(Args):
    order_number: str = Field(default='', pattern='^(?:(?:ORD)?[0-9]{1,12})?$')


def customer_payment(turn, args):
    turn.topic, turn.private = 'payments', True
    user = turn.request.user
    if not user.is_authenticated:
        turn.local_answer = 'Sign in to view your payment status securely.'
        turn.panel = {'kind': 'link', 'label': 'Sign in', 'url': reverse('login')}
        return
    number = args.order_number.removeprefix('ORD')
    rows = Payment.objects.filter(order__user=user, payment_method='upi', order__payment_demo=False).defer(
        'receipt_pdf', 'payment_gateway_response',
    ).annotate(has_receipt=Exists(Payment.objects.filter(pk=OuterRef('pk'), receipt_pdf__isnull=False)))
    if number:
        rows = rows.filter(order_id=int(number))
    payment = rows.first()
    if not payment:
        turn.local_answer = 'No matching UPI payment was found in your account.'
        turn.panel = {'kind': 'link', 'label': 'My Payments', 'url': reverse('payment_history')}
        return
    turn.local_answer = f'Your UPI payment status is {payment.get_status_display().lower()}. Open the payment to view available next steps and receipts.'
    turn.panel = {'kind': 'payment', 'status': 'Paid' if payment.status == 'completed' else payment.get_status_display(),
                  'label': 'View my payment', 'url': reverse('upi_payment', args=[payment.order_id])}
    if payment.has_receipt:
        turn.panel['receipt'] = reverse('upi_receipt', args=[payment.order_id])


CAPABILITY_TOOLS = {
    'get_customer_payment_status': (PaymentArgs, customer_payment, 'Securely show the signed-in customer their UPI state, receipt availability or refund status, optionally by order number. Never request a PIN, OTP or card information.'),
    'compare_external_prices': (ProductArgs, compare_external_prices, 'Compare a Cartify product across retailers, lowest listed or delivered price, savings, and recent price trend using verified same-variant live offers. Use query for a product name, product_id when known. Always refer to the generated comparison panel for figures. Use this for marketplace price questions.'),
    'get_live_promotions': (PromotionArgs, active_promotions, 'Show live, in-stock effective promotions and their ending times. Use kind=flash_sale for flash sales.'),
    'get_shopping_activity': (ActivityArgs, shopping_activity, 'Use aggregated completed purchases to find trending products or products bought together with the current product.'),
    'get_account_shopping_details': (AccountArgs, account_help, 'Show cart, discounts, wishlist sales, coupon eligibility and expiry, reward points, redemption options or missions privately in Cartify.'),
    'get_storefront_guidance': (GuidanceArgs, storefront_guidance, 'Get verified Cartify support and payment availability, cancellation, login, help controls, and limits on ratings, external prices and alerts.'),
}
