from django.contrib import admin
from django.urls import path

from . import upi_views


urlpatterns = [
    path('', admin.site.admin_view(upi_views.admin_dashboard), name='upi_admin'),
    path('review/<int:payment_id>/', admin.site.admin_view(upi_views.admin_review), name='upi_admin_review'),
    path('evidence/<int:submission_id>/', admin.site.admin_view(upi_views.admin_evidence), name='upi_admin_evidence'),
    path('receipt/<int:payment_id>/', admin.site.admin_view(upi_views.admin_receipt), name='upi_admin_receipt'),
]
