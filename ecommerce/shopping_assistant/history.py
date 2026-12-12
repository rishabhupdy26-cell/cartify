from datetime import timedelta
from ipaddress import ip_address
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import get_random_string, salted_hmac

from .conversation import redact
from .formatting import render_reply
from .models import ChatAction, ChatFeedback, ChatMessage, ChatRateBucket, ChatSession, ChatbotUsage


GUEST_TTL = timedelta(days=1)
TURN_TTL = timedelta(seconds=90)
ACTION_TTL = timedelta(minutes=5)
PAGE_SIZE = 30


class ChatConflict(Exception):
    pass


class ChatLimit(Exception):
    pass


def fingerprint(namespace, value):
    return salted_hmac(f'cartify.assistant.{namespace}', value, algorithm='sha256').hexdigest()


def browser_key(request):
    token = request.session.get('cartify_assistant_browser')
    if not token:
        token = request.session['cartify_assistant_browser'] = get_random_string(40)
    return fingerprint('browser', token)


def owned_sessions(request):
    if request.user.is_authenticated:
        return ChatSession.objects.filter(owner=request.user)
    return ChatSession.objects.filter(owner__isnull=True, guest_key=browser_key(request), expires_at__gt=timezone.now())


def client_address(request):
    header = settings.CHATBOT_CLIENT_IP_HEADER
    for value in (request.META.get(header), request.META.get('REMOTE_ADDR')):
        try:
            return str(ip_address(value))
        except ValueError:
            continue
    return 'unknown'


def increment_bucket(key, window, limit):
    bucket, _ = ChatRateBucket.objects.get_or_create(key=key, window=window)
    if not ChatRateBucket.objects.filter(pk=bucket.pk, hits__lt=limit).update(hits=F('hits') + 1):
        raise ChatLimit


@transaction.atomic
def enforce_rate(request, scope, limit):
    now = timezone.now().replace(second=0, microsecond=0)
    identity = f'user:{request.user.pk}' if request.user.is_authenticated else browser_key(request)
    increment_bucket(fingerprint(f'{scope}.client', identity), now, limit)
    increment_bucket(fingerprint(f'{scope}.network', client_address(request)), now, limit * 4)


def allow_gemini():
    if not settings.GEMINI_API_KEY or settings.CHATBOT_DAILY_AI_LIMIT <= 0:
        return False
    window = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        increment_bucket(fingerprint('gemini', 'deployment'), window, settings.CHATBOT_DAILY_AI_LIMIT)
    except ChatLimit:
        return False
    return True


def session_data(chat):
    return {'id': str(chat.pk), 'title': chat.title, 'updated_at': chat.updated_at.isoformat()}


def action_data(action):
    return {'id': str(action.pk), 'kind': action.kind, 'product': action.product.name,
            'quantity': action.quantity, 'expires_at': action.expires_at.isoformat(),
            'confirmed': action.confirmed_at is not None}


def message_data(message, key):
    return {
        'id': message.pk, 'role': message.role, 'text': message.text, 'created_at': message.created_at.isoformat(),
        **message.data,
        'html': render_reply(message.text) if message.role == ChatMessage.Role.ASSISTANT and message.data.get('mode') == 'gemini' else None,
        'feedback': message.feedback.liked if hasattr(message, 'feedback') else None,
        'actions': [action_data(action) for action in message.actions.all()
                    if action.browser_key == key and (action.confirmed_at or action.expires_at > timezone.now())],
    }


def history_page(chat, key, before=None):
    messages = chat.messages.select_related('feedback').prefetch_related('actions__product').order_by('-pk')
    if before:
        messages = messages.filter(pk__lt=before)
    page = list(messages[:PAGE_SIZE + 1])
    earlier = page[PAGE_SIZE - 1].pk if len(page) > PAGE_SIZE else None
    return {'messages': [message_data(item, key) for item in reversed(page[:PAGE_SIZE])], 'before': earlier}


def new_action(message, kind, product_id, quantity, key):
    return ChatAction.objects.create(message=message, kind=kind, product_id=product_id, quantity=quantity,
                                     browser_key=key, expires_at=timezone.now() + ACTION_TTL)


def acquire_turn(chat):
    now = timezone.now()
    if chat.active_turn and chat.turn_expires_at and chat.turn_expires_at > now:
        raise ChatConflict('This conversation is already receiving an answer.')
    chat.active_turn = uuid4()
    chat.turn_expires_at = now + TURN_TTL
    if not chat.owner_id:
        chat.expires_at = now + GUEST_TTL


def begin_turn(chat, text, image=False):
    acquire_turn(chat)
    item = ChatMessage.objects.create(session=chat, role=ChatMessage.Role.USER,
                                      text=redact(text), data={'photo': True} if image else {})
    if chat.title == 'New chat':
        chat.title = item.text[:80] or 'Photo search'
    chat.save(update_fields=['active_turn', 'turn_expires_at', 'expires_at', 'title', 'updated_at'])
    return item


def previous_messages(chat, user_message):
    return list(reversed(chat.messages.filter(pk__lt=user_message.pk, share_with_ai=True).order_by('-pk')[:8]))


def previous_products(chat, user_message):
    messages = chat.messages.filter(pk__lt=user_message.pk, role=ChatMessage.Role.ASSISTANT).order_by('-pk')
    for data in messages.values_list('data', flat=True)[:6]:
        if data.get('cards'):
            return [item['id'] for item in data['cards'][:6]]
    return []


@transaction.atomic
def finish_turn(chat, replacement, user_message, key, turn, text, usage, statistics):
    locked = ChatSession.objects.select_for_update().filter(pk=chat.pk, active_turn=chat.active_turn).first()
    if not locked:
        raise ChatConflict('This conversation is no longer active.')
    cards = list(turn.cards.values())
    panel = turn.panel
    if turn.private and turn.local_answer:
        panel = {'kind': 'account', **panel, 'account_summary': turn.local_answer}
    static_data = {'cards': cards, 'panel': panel, 'mode': 'gemini', 'regenerable': not (turn.private or user_message.data.get('photo'))}
    message = replacement or ChatMessage(session=locked, role=ChatMessage.Role.ASSISTANT)
    if replacement:
        message.actions.filter(confirmed_at__isnull=True).delete()
        ChatFeedback.objects.filter(message=message).delete()
    message.text, message.data, message.share_with_ai = text, static_data, not turn.private
    message.save()
    actions = [new_action(message, kind, product_id, quantity, key) for kind, product_id, quantity in turn.proposals]
    if turn.private and user_message.share_with_ai:
        ChatMessage.objects.filter(pk=user_message.pk).update(share_with_ai=False)
    ChatbotUsage.objects.filter(pk=usage.pk).update(topic=turn.topic, products=[row['id'] for row in cards], **statistics)
    locked.active_turn = locked.turn_expires_at = None
    locked.save(update_fields=['active_turn', 'turn_expires_at', 'updated_at'])
    return {
        'id': message.pk, 'role': message.role, 'text': message.text, 'created_at': message.created_at.isoformat(),
        **static_data, 'html': render_reply(text), 'feedback': None, 'actions': [action_data(action) for action in actions],
    }
