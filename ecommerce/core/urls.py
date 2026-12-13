from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.db import DatabaseError, connection
from django.http import HttpResponse


def health_check(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
    except DatabaseError:
        return HttpResponse('Database unavailable', status=503, content_type='text/plain')
    return HttpResponse('OK', content_type='text/plain')


urlpatterns = [
    path('healthz/', health_check, name='health_check'),
    path('admin/analytics/', include('orders.analytics.urls')),
    path('admin/upi/', include('payments.admin_urls')),
    path('admin/', admin.site.urls),
    path('i18n/', include('django.conf.urls.i18n')),
    path('', include('catalog.urls')),
    path('users/', include('users.urls')),
    path('cart/', include('cart.urls')),
    path('wishlist/', include('wishlist.urls')),

    path('orders/', include('orders.urls')),
    path('orders/track/', include('order_tracking.urls')),
    path('payment/', include('payments.urls')),
    path('promo/', include('promotions.urls')),
    path('gamification/', include('gamification.urls')),
    path('assistant/', include('shopping_assistant.urls')),

] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


