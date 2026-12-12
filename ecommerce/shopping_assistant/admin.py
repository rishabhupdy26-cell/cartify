from collections import Counter
from datetime import timedelta

from django.contrib import admin
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from catalog.models import Product

from .models import ChatFeedback, ChatMessage, ChatSession, ChatbotSettings, ChatbotUsage


TOPICS = {
    'general': 'General shopping questions', 'product_search': 'Find products and deals',
    'product_details': 'Product specifications', 'comparison': 'Compare products', 'price_history': 'Price history',
    'availability': 'Stock and availability', 'recommendations': 'Personal recommendations', 'orders': 'Track my order',
    'coupons': 'Available coupons', 'cart': 'Cart assistance', 'wishlist': 'Wishlist assistance',
    'delivery': 'Shipping and delivery', 'returns': 'Returns', 'payments': 'Payment options',
    'account': 'Account and sign-in', 'support': 'Customer support',
    'shopping_activity': 'Trending and bought-together products', 'promotions': 'Live promotions', 'rewards': 'Points and shopping missions',
}


@admin.register(ChatbotSettings)
class ChatbotSettingsAdmin(admin.ModelAdmin):
    fields = ('enabled',)

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not ChatbotSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ChatbotUsage)
class ChatbotUsageAdmin(admin.ModelAdmin):
    change_list_template = 'shopping_assistant/admin_dashboard.html'
    list_display = ('created_at', 'topic', 'outcome', 'error_type', 'model', 'elapsed_ms', 'input_tokens', 'output_tokens')
    list_filter = ('outcome', 'topic', 'model')
    list_per_page = 30
    date_hierarchy = 'created_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            return super().changelist_view(request, extra_context=extra_context)
        now = timezone.now()
        current = ChatSession.objects.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        recent = current.filter(updated_at__gte=now - timedelta(days=7))
        usage = ChatbotUsage.objects.all()
        recent_usage = usage.filter(created_at__gte=now - timedelta(days=30))
        sent = usage.exclude(outcome=ChatbotUsage.Outcome.PENDING)
        totals = sent.aggregate(input=Sum('input_tokens', default=0), output=Sum('output_tokens', default=0),
                                cost=Sum('estimated_usd', default=0), latency=Avg('elapsed_ms'))
        counts = dict(usage.values('outcome').annotate(total=Count('pk')).values_list('outcome', 'total'))
        feedback = ChatFeedback.objects.aggregate(total=Count('pk'), likes=Count('pk', filter=Q(liked=True)))
        scores = recent_usage.values('topic').annotate(total=Count('pk')).order_by('-total', 'topic')[:8]
        popular = Counter()
        for ids in (recent_usage.filter(topic__in=['product_search', 'recommendations']).order_by('-created_at')
                    .values_list('products', flat=True)[:2500]):
            popular.update(set(ids))
        products = Product.objects.in_bulk([product_id for product_id, _ in popular.most_common(8)])
        info = {
            'sessions': current.count(), 'total_messages': ChatMessage.objects.filter(session__in=current).count(),
            'active_accounts': recent.exclude(owner__isnull=True).values('owner').distinct().count(),
            'active_guests': recent.filter(owner__isnull=True).values('guest_key').distinct().count(),
            'success': counts.get(ChatbotUsage.Outcome.SUCCESS, 0),
            'failures': usage.filter(outcome=ChatbotUsage.Outcome.FAILED).exclude(model='').count(),
            'local': counts.get(ChatbotUsage.Outcome.LOCAL, 0) + counts.get(ChatbotUsage.Outcome.FALLBACK, 0),
            'feedback': feedback, 'totals': totals, 'topics': [(TOPICS.get(row['topic'], row['topic']), row['total']) for row in scores],
            'popular': [(products[pk].name, count) for pk, count in popular.most_common(8) if pk in products],
        }
        return super().changelist_view(request, extra_context={**(extra_context or {}), 'assistant_analytics': info})
