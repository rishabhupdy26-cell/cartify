from django.urls import path

from . import views

urlpatterns = [
    path('', views.wishlist_view, name='wishlist'),
    path('toggle/<int:product_id>/', views.wishlist_toggle, name='wishlist_toggle'),
    path('remove/<int:product_id>/', views.wishlist_remove, name='wishlist_remove'),
    path('move-to-cart/<int:product_id>/', views.wishlist_move_to_cart, name='wishlist_move_to_cart'),
]

