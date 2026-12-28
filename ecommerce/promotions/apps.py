from django.apps import AppConfig
from django.contrib import admin


class PromotionsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'promotions'

    def ready(self):
        # Patch admin.site.index to inject premium dashboard stats used by
        # templates/admin/adm_dashboard.html, without creating a duplicate
        # admin site or overriding the existing admin URLs. All numbers below
        # come from real Django ORM queries against the live database.
        original_index = admin.site.index

        def patched_index(request, extra_context=None):
            from django.db.models import Sum, Count, F
            from django.db.models.functions import TruncMonth
            from django.utils import timezone

            from .models import (
                FlashSale, Offer, DailyCoupon,
                ComparisonLog, Coupon, CouponUsage,
            )
            from catalog.models import PriceHistory, Product
            from users.models import OTPVerification, User
            from orders.models import Order, OrderItem
            from orders.aftercare import RefundTransaction
            from orders.analytics.metrics import ELIGIBLE
            from .context_processors import LOW_STOCK_THRESHOLD

            extra_context = extra_context or {}

            # ---- Core catalog / order / user KPIs (real data) ----
            total_products = Product.objects.count()
            production_orders = Order.objects.filter(payment_demo=False)
            total_orders = production_orders.count()
            total_users = User.objects.count()
            eligible = Order.objects.filter(ELIGIBLE)
            # Keep the admin summary on the report's original-order refund basis.
            refunds_by_month = {
                (row['month'].year, row['month'].month): row['amount']
                for row in RefundTransaction.objects.filter(
                    verified__isnull=False, request__item__order__in=eligible,
                ).annotate(month=TruncMonth('request__item__order__created_at'))
                .values('month').annotate(amount=Sum('amount'))
            }
            total_revenue = (eligible.aggregate(total=Sum('total_amount'))['total'] or 0) - sum(refunds_by_month.values())
            pending_orders = production_orders.filter(status='pending').count()
            orders_to_pack = production_orders.filter(status='confirmed').exclude(
                payment_method='upi', payment_status='refund_pending',
            ).count()
            shipped_orders = production_orders.filter(status='shipped').count()
            out_for_delivery_orders = production_orders.filter(status='out_for_delivery').count()
            low_stock_threshold = LOW_STOCK_THRESHOLD
            low_stock_products = Product.objects.filter(
                is_active=True, stock__lte=low_stock_threshold
            ).count()

            # ---- Monthly sales / revenue / orders trend (last 6 months, real data) ----
            now = timezone.localtime()
            year, month = now.year, now.month
            pairs = []
            for _ in range(6):
                pairs.append((year, month))
                month -= 1
                if month == 0:
                    month = 12
                    year -= 1
            pairs.reverse()
            month_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
            months_labels = [f"{month_names[m - 1]} {y}" for (y, m) in pairs]

            monthly_orders = (
                production_orders.annotate(month=TruncMonth('created_at'))
                .values('month')
                .annotate(order_count=Count('id'), revenue=Sum('total_amount', filter=ELIGIBLE))
                .order_by('month')
            )
            monthly_map = {
                (row['month'].year, row['month'].month): row
                for row in monthly_orders if row['month']
            }
            unit_map = {
                (row['month'].year, row['month'].month): row['units']
                for row in OrderItem.objects.filter(order__in=eligible)
                .annotate(month=TruncMonth('order__created_at')).values('month').annotate(units=Sum('quantity'))
            }
            sales_series = []
            revenue_series = []
            orders_series = []
            for key in pairs:
                row = monthly_map.get(key)
                orders_series.append(row['order_count'] if row else 0)
                revenue_series.append(float((row['revenue'] or 0) - refunds_by_month.get(key, 0)) if row else 0)
                sales_series.append(unit_map.get(key, 0))

            # ---- Order status distribution (real data, for donut chart) ----
            status_counts = dict(
                production_orders.values_list('status').annotate(c=Count('id')).order_by()
            )
            order_status_labels = ['Pending', 'Confirmed', 'Packed', 'Shipped', 'Out for Delivery', 'Delivered', 'Cancelled']
            order_status_keys = ['pending', 'confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered', 'cancelled']
            order_status_data = [status_counts.get(k, 0) for k in order_status_keys]

            # ---- Top selling products (real data, by quantity sold) ----
            top_products_qs = (
                OrderItem.objects.filter(order__in=eligible).values('product_name')
                .annotate(qty=Sum('quantity'))
                .order_by('-qty')[:5]
            )
            top_products_labels = [row['product_name'] for row in top_products_qs]
            top_products_data = [row['qty'] for row in top_products_qs]

            # ---- Sales by category (real data) ----
            cat_sales_qs = (
                OrderItem.objects.filter(order__in=eligible, product__category__isnull=False)
                .values('product__category__name')
                .annotate(rev=Sum(F('price') * F('quantity')))
                .order_by('-rev')[:6]
            )
            cat_labels = [r['product__category__name'] for r in cat_sales_qs]
            cat_data = [float(r['rev'] or 0) for r in cat_sales_qs]

            # ---- Extra KPIs ----
            delivered_orders = production_orders.filter(status='delivered').count()

            # ---- Recent orders (real data, for dashboard table) ----
            recent_orders = list(production_orders.select_related('user').order_by('-created_at')[:8])

            # ---- Low stock alert list (real data) ----
            low_stock_list = list(
                Product.objects.filter(is_active=True, stock__lte=low_stock_threshold)
                .order_by('stock')[:8]
            )

            extra_context.update({
                # KPI cards
                'kpi_total_products': total_products,
                'kpi_total_orders': total_orders,
                'kpi_total_users': total_users,
                'kpi_total_revenue': total_revenue,
                'kpi_pending_orders': pending_orders,
                'kpi_orders_to_pack': orders_to_pack,
                'kpi_shipped_orders': shipped_orders,
                'kpi_out_for_delivery': out_for_delivery_orders,
                'kpi_low_stock_products': low_stock_products,
                'kpi_delivered_orders': delivered_orders,
                'low_stock_threshold': low_stock_threshold,

                # Charts
                'chart_month_labels': months_labels,
                'chart_sales_data': sales_series,
                'chart_revenue_data': revenue_series,
                'chart_orders_data': orders_series,
                'chart_status_labels': order_status_labels,
                'chart_status_data': order_status_data,
                'chart_top_products_labels': top_products_labels,
                'chart_top_products_data': top_products_data,
                'chart_cat_labels': cat_labels,
                'chart_cat_data': cat_data,

                # Tables / panels
                'recent_orders': recent_orders,
                'low_stock_list': low_stock_list,

                # Premium feature counts (existing, kept as-is)
                'flash_sale_count': FlashSale.objects.count(),
                'offer_count': Offer.objects.count(),
                'coupon_count': DailyCoupon.objects.count(),
                'admin_coupon_count': Coupon.objects.count(),
                'coupon_usage_count': CouponUsage.objects.count(),

                'price_history_count': PriceHistory.objects.count(),
                'otp_count': OTPVerification.objects.count(),
                'comparison_count': ComparisonLog.objects.count(),
            })
            return original_index(request, extra_context)

        admin.site.index = patched_index

