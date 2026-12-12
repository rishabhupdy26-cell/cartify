from .models import ChatbotSettings


def is_enabled():
    return not ChatbotSettings.objects.filter(pk=1, enabled=False).exists()


def assistant_widget(request):
    return {'assistant_enabled': is_enabled()}
