from django.urls import path

from catalog.views import product_list_view

from . import views
from .price_compare import views as market

urlpatterns = [
    # Flash Sales & Offers (public display data / home page banners)
    path('flash-sales/', views.flash_sales_view, name='flash_sales'),
    path('flash-sales/status/', views.flash_sales_status_api, name='flash_sales_status_api'),
    path('offers/', views.offers_view, name='offers'),

    # Spin & Win
    path('spin-win/', views.spin_win_view, name='spin_win'),
    path('spin/api/', views.spin_wheel_api, name='spin_wheel_api'),

    # Coupons (Daily Lucky + Admin-managed)
    path('my-coupons/', views.my_coupons_view, name='my_coupons'),
    path('daily-coupon/claim/', views.claim_daily_coupon_api, name='claim_daily_coupon_api'),
    path('coupon/apply/', views.apply_coupon_code_api, name='apply_coupon_api'),
    path('coupon/remove/', views.remove_coupon_code_api, name='remove_coupon_api'),

    # Admin-managed Coupon APIs
    path('coupons/available/', views.available_coupons_api, name='available_coupons_api'),
    path('coupons/apply-code/', views.apply_coupon_code_api, name='apply_coupon_code_api'),
    path('coupons/remove-code/', views.remove_coupon_code_api, name='remove_coupon_code_api'),
    path('coupons/applied/', views.get_applied_coupon_api, name='get_applied_coupon_api'),

    # Product Comparison
    path('compare/', views.compare_view, name='compare'),
    path('compare/add/<int:product_id>/', views.compare_add_api, name='compare_add_api'),
    path('compare/remove/<int:product_id>/', views.compare_remove_api, name='compare_remove_api'),
    path('compare/clear/', views.compare_clear_api, name='compare_clear_api'),
    path('price-alerts/', market.alerts_page, name='market_alerts'),
    path('price-alerts/<int:pk>/delete/', market.alert_delete, name='market_alert_delete'),
    path('price-alerts/product/<slug:slug>/', market.alert_edit, name='market_alert_edit'),
    path('price-compare/', product_list_view, {'price_comparison': True}, name='market_catalog'),
    path('price-compare/<slug:slug>/', market.comparison_page, name='market_compare'),
    path('price-compare/<slug:slug>/analysis/', market.analysis_view, name='market_analysis'),
    path('price-compare/<slug:slug>/refresh/', market.refresh_view, name='market_refresh'),
]
