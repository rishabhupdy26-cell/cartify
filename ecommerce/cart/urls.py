from django.urls import path
from . import views

urlpatterns = [
    path('', views.cart_view, name='cart'),
    path('add/<int:product_id>/', views.cart_add, name='cart_add'),
    path('remove/<int:product_id>/', views.cart_remove, name='cart_remove'),
    path('update/<int:product_id>/', views.cart_update, name='cart_update'),
    # Buy Now — instant single-product checkout
    path('buy-now/<int:product_id>/', views.buy_now_view, name='buy_now'),
    path('buy-now/resume/', views.buy_now_resume_view, name='buy_now_resume'),
]
