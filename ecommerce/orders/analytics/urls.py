from django.contrib import admin
from django.urls import path

from . import views


app_name = 'business_analytics'
urlpatterns = [
    path('', admin.site.admin_view(views.dashboard), name='overview'),
    path('data/', admin.site.admin_view(views.refresh_data), name='data'),
    path('export/<slug:output>/', admin.site.admin_view(views.download), name='download'),
    path('insights/', admin.site.admin_view(views.ask_insights), name='insights'),
]
