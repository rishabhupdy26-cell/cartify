from django.urls import path
from . import views

urlpatterns = [
    path('checkout/', views.checkout_view, name='checkout'),
    path('success/<int:order_id>/', views.order_success_view, name='order_success'),
    path('my-orders/', views.my_orders_view, name='my_orders'),
    path('detail/<int:order_id>/', views.order_detail_view, name='order_detail'),
]

from . import return_views as returns

urlpatterns += [
    path('invoice/<int:pk>/', returns.invoice, name='order_invoice'),
    path('support/<int:pk>/', returns.support, name='order_support'),
    path('returns/manage/support/<int:pk>/', returns.support, {'staff':True}, name='order_support_staff'),
    path('returns/version/', returns.version, name='return_version'),
    path('returns/read/', returns.read_updates, name='read_return_updates'),
    path('returns/<uuid:key>/destination/', returns.destination, name='return_destination'),
    path('returns/', returns.index, name='returns'),
    path('returns/start/<int:pk>/<str:kind>/', returns.start, name='return_start'),
    path('returns/<uuid:key>/', returns.detail, name='return_detail'),
    path('returns/<uuid:key>/photo/<int:pk>/', returns.evidence, name='return_photo'),
    path('returns/<uuid:key>/pdf/<str:kind>/', returns.document, name='return_pdf'),
    path('returns/manage/', returns.index, {'staff':True}, name='return_admin'),
    path('returns/manage/<uuid:key>/', returns.detail, {'staff':True}, name='return_review'),
]
