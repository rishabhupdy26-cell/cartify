from django.views.generic import TemplateView
from django.urls import path
from . import views

urlpatterns = [
    path('help/', TemplateView.as_view(template_name='catalog/help.html'), name='shopping_help'),
    path('', views.home_view, name='home'),
    path('products/', views.product_list_view, name='product_list'),
    path('products/search-prompts/', views.search_prompts, name='search_prompts'),
    path('product/<slug:slug>/', views.product_detail_view, name='product_detail'),
    path('product/<slug:slug>/price-history/', views.product_price_history_api, name='product_price_history_api'),
    path('product/<slug:slug>/review/', views.submit_review, name='product_submit_review'),
]
