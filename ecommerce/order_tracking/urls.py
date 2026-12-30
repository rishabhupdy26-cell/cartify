from django.urls import path
from . import views

urlpatterns = [
    path('', views.track_latest, name='track_latest'),
    path('guide/', views.tracking_guide, name='tracking_guide'),
    path('preview/', views.tracking_guide, name='tracking_preview'),
    path('<int:order_id>/', views.track_order_view, name='track_order'),
    path('api/<int:order_id>/', views.api_tracking_data, name='api_tracking_data'),
    # Lightweight endpoint: GET the latest driver lat/lng/speed only.
    path('api/<int:order_id>/latest-location/', views.api_latest_location, name='api_latest_location'),
    # POST an updated driver location (staff-only).
    path('api/<int:order_id>/update-location/', views.api_update_driver_location, name='api_update_location'),
]
