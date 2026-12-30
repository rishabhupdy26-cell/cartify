from django.urls import path
from . import upi_views, views

urlpatterns = [
    path('history/', upi_views.history, name='payment_history'),
    path('upi/<int:order_id>/', upi_views.detail, name='upi_payment'),
    path('upi/<int:order_id>/review-state/', upi_views.review_state, name='upi_review_state'),
    path('upi/<int:order_id>/qr/', upi_views.qr, name='upi_qr'),
    path('upi/<int:order_id>/receipt/', upi_views.receipt, name='upi_receipt'),
    path('<int:order_id>/', views.payment_view, name='payment'),
]
