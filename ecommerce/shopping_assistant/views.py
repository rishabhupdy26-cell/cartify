import json
import logging
from contextlib import closing
from functools import wraps
from time import monotonic

from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import OperationalError, transaction
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from cart.cart import Cart, CartError
from catalog.models import Product
from wishlist.utils import add_to_wishlist, wishlist_count

from .context_processors import is_enabled
from .conversation import MAX_TEXT, assistant_faq, cart_change, fallback_answer, guidance_answer, prepare_image, private_answer
from .gemini import TokenUsage, api_error_type, stream_answer
from .history import (
    GUEST_TTL, ChatConflict, ChatLimit, acquire_turn, action_data, allow_gemini, begin_turn,
    browser_key, enforce_rate, finish_turn, history_page, message_data, new_action,
    owned_sessions, previous_messages, previous_products, session_data,
)
from .models import ChatAction, ChatFeedback, ChatMessage, ChatSession, ChatbotUsage
from .shop import ShoppingTurn


logger = logging.getLogger(__name__)


def problem(message, status):
    response = JsonResponse({'error': message}, status=status)
    if status == 429:
        response['Retry-After'] = '60'
    return response


def assistant_api(view):
    @never_cache
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not is_enabled():
            return problem('The Cartify assistant is currently disabled.', 503)
        try:
            return view(request, *args, **kwargs)
        except Http404:
            return problem('This conversation or action was not found.', 404)
        except ChatLimit:
            return problem('Please wait a minute before making more assistant requests.', 429)
        except ChatConflict as exc:
            return problem(str(exc), 409)
        except ValueError as exc:
            return problem(str(exc), 400)
        except OperationalError:
            logger.warning('Cartify assistant database temporarily unavailable')
            return problem('The assistant is busy. Please try again in a moment.', 503)
    return wrapped


def body(request):
    if request.content_type == 'application/json':
        if len(request.body) > 8192:
            raise ValueError('The request is too large.')
        try:
            values = json.loads(request.body)
        except (ValueError, UnicodeError) as exc:
            raise ValueError('Send a valid JSON object.') from exc
        if not isinstance(values, dict):
            raise ValueError('Send a valid JSON object.')
        return values
    return request.POST


def positive_int(value, limit=2_147_483_647):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 19:
        value = int(value)
    if type(value) is not int or not 1 <= value <= limit:
        raise ValueError('Enter a valid number.')
    return value


def load_message(request, message_id):
    return get_object_or_404(ChatMessage.objects.filter(session__in=owned_sessions(request), role=ChatMessage.Role.ASSISTANT), pk=message_id)


@require_http_methods(['GET', 'POST'])
@assistant_api
def chats(request):
    sessions = owned_sessions(request)
    if request.method == 'GET':
        start = request.GET.get('before')
        if start:
            stamp = parse_datetime(start)
            if stamp is None or timezone.is_naive(stamp):
                raise ValueError('Invalid history cursor.')
            sessions = sessions.filter(updated_at__lt=stamp)
        page = list(sessions.order_by('-updated_at')[:31])
        return JsonResponse({'chats': [session_data(chat) for chat in page[:30]],
                             'before': page[29].updated_at.isoformat() if len(page) > 30 else None})
    enforce_rate(request, 'chats', 8)
    now = timezone.now()
    expired = list(ChatSession.objects.filter(expires_at__lte=now).values_list('pk', flat=True)[:100])
    if expired:
        ChatSession.objects.filter(pk__in=expired, expires_at__lte=now).delete()
    owner = request.user if request.user.is_authenticated else None
    if owner:
        chat = ChatSession.objects.create(owner=owner)
    else:
        key = browser_key(request)
        chat = ChatSession.objects.create(guest_key=key, expires_at=now + GUEST_TTL)
    return JsonResponse({'chat': session_data(chat)}, status=201)


@require_http_methods(['GET', 'DELETE'])
@assistant_api
def chat(request, chat_id):
    session = get_object_or_404(owned_sessions(request), pk=chat_id)
    if request.method == 'DELETE':
        enforce_rate(request, 'history', 15)
        session.delete()
        return JsonResponse({'deleted': True})
    before = request.GET.get('before')
    before = positive_int(before, 9_223_372_036_854_775_807) if before else None
    return JsonResponse({'chat': session_data(session), **history_page(session, browser_key(request), before)})


def event(name, **values):
    return json.dumps({'event': name, **values}, ensure_ascii=False, separators=(',', ':')) + '\n'


def render_turn(request, chat, item, usage, text, context, image=None, replacement=None):
    key = browser_key(request)
    latest_reply = (chat.messages.filter(role=ChatMessage.Role.ASSISTANT, pk__lt=item.pk).order_by('-pk')
                    .values_list('data', flat=True).first() or {})
    turn = ShoppingTurn(request, text, context_id=context, previous_ids=previous_products(chat, item),
                        previous_panel=latest_reply.get('panel') or {})
    history = previous_messages(chat, item)
    user_data = message_data(item, key)

    def stream():
        began = monotonic()
        tokens = TokenUsage()
        mode, error_type, model = 'fallback', '', ''
        outcome = ChatbotUsage.Outcome.FAILED
        completed = False
        try:
            yield event('start', chat=session_data(chat), user=user_data, replace=replacement.pk if replacement else None)
            if private_answer(turn):
                reply, mode, outcome = turn.local_answer, 'local', ChatbotUsage.Outcome.LOCAL
            elif not image and (answer := (assistant_faq(turn) or guidance_answer(turn) or cart_change(turn))) is not None:
                reply, mode, outcome = answer, 'local', ChatbotUsage.Outcome.LOCAL
            elif allow_gemini():
                model = settings.GEMINI_MODEL[:100]
                try:
                    with closing(stream_answer(turn, history, image, tokens)) as chunks:
                        while True:
                            try:
                                delta = next(chunks)
                            except StopIteration as end:
                                reply = end.value
                                break
                            yield event('delta', text=delta)
                    mode, outcome = ('local' if turn.private else 'gemini'), ChatbotUsage.Outcome.SUCCESS
                except Exception as exc:
                    error_type = api_error_type(exc)
                    logger.warning('Cartify Gemini request failed (%s)', error_type)
                    turn.cards.clear()
                    turn.panel.clear()
                    turn.proposals.clear()
                    reply = fallback_answer(turn, image=bool(image))
            else:
                error_type = 'daily_limit' if settings.GEMINI_API_KEY else 'unconfigured'
                outcome = ChatbotUsage.Outcome.FALLBACK
                reply = fallback_answer(turn, image=bool(image))
            payload = finish_turn(chat, replacement, item, key, turn, reply, mode, usage, {
                'input_tokens': tokens.input_tokens, 'output_tokens': tokens.output_tokens,
                'elapsed_ms': int((monotonic() - began) * 1000), 'estimated_usd': tokens.estimate(model),
                'outcome': outcome, 'error_type': error_type, 'model': model,
            })
            completed = True
            yield event('done', message=payload)
        except ChatConflict:
            yield event('error', error='This conversation is no longer active.')
        except Exception as exc:
            logger.error('Cartify assistant turn could not be saved (%s)', type(exc).__name__)
            yield event('error', error='The assistant could not save its answer. Please try again.')
        finally:
            if not completed:
                ChatSession.objects.filter(pk=chat.pk, active_turn=chat.active_turn).update(active_turn=None, turn_expires_at=None)
                ChatbotUsage.objects.filter(pk=usage.pk).update(outcome=ChatbotUsage.Outcome.FAILED,
                    error_type='interrupted', input_tokens=tokens.input_tokens, output_tokens=tokens.output_tokens,
                    model=model, estimated_usd=tokens.estimate(model), elapsed_ms=int((monotonic() - began) * 1000))

    response = StreamingHttpResponse(stream(), content_type='application/x-ndjson; charset=utf-8')
    response['X-Accel-Buffering'] = 'no'
    return response


@require_POST
@assistant_api
def send(request, chat_id):
    values = body(request)
    text = values.get('text', '')
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise ValueError(f'Write a message of up to {MAX_TEXT} characters.')
    context = positive_int(values.get('product')) if values.get('product') else None
    enforce_rate(request, 'message', 8)
    image = prepare_image(request.FILES.get('image'))
    if not text.strip() and not image:
        raise ValueError('Write a message or select a product image.')
    with transaction.atomic():
        chat = get_object_or_404(owned_sessions(request).select_for_update(), pk=chat_id)
        item = begin_turn(chat, text.strip(), image=bool(image))
        usage = ChatbotUsage.objects.create(session=chat)
    return render_turn(request, chat, item, usage, text.strip(), context, image=image)


@require_POST
@assistant_api
def regenerate(request, chat_id):
    values = body(request)
    message_id = positive_int(values.get('message'), 9_223_372_036_854_775_807)
    context = positive_int(values.get('product')) if values.get('product') else None
    enforce_rate(request, 'message', 8)
    with transaction.atomic():
        chat = get_object_or_404(owned_sessions(request).select_for_update(), pk=chat_id)
        replacement = chat.messages.order_by('-pk').first()
        if not replacement or replacement.pk != message_id or not replacement.data.get('regenerable'):
            raise ChatConflict('Only the latest eligible reply can be regenerated.')
        item = chat.messages.filter(role=ChatMessage.Role.USER, pk__lt=replacement.pk).order_by('-pk').first()
        if not item or item.data.get('photo') or not item.share_with_ai:
            raise ChatConflict('Send a new message to continue this conversation.')
        acquire_turn(chat)
        chat.save(update_fields=['active_turn', 'turn_expires_at', 'expires_at', 'updated_at'])
        usage = ChatbotUsage.objects.create(session=chat)
    return render_turn(request, chat, item, usage, item.text, context, replacement=replacement)


@require_POST
@assistant_api
def feedback(request, message_id):
    liked = body(request).get('liked')
    if type(liked) is not bool:
        raise ValueError('Choose either helpful or unhelpful.')
    enforce_rate(request, 'feedback', 20)
    message = load_message(request, message_id)
    ChatFeedback.objects.update_or_create(message=message, defaults={'liked': liked})
    return JsonResponse({'liked': liked})


@require_POST
@assistant_api
def propose(request, message_id):
    values = body(request)
    kind = values.get('kind')
    product_id = positive_int(values.get('product'))
    if kind not in (ChatAction.Kind.CART, ChatAction.Kind.WISHLIST):
        raise ValueError('Choose cart or wishlist.')
    enforce_rate(request, 'action', 15)
    item = load_message(request, message_id)
    if not any(row['id'] == product_id for row in item.data.get('cards', [])):
        raise Http404
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    if kind == ChatAction.Kind.CART and not product.in_stock:
        raise ChatConflict('This product is currently out of stock.')
    action = new_action(item, kind, product.pk, 1, browser_key(request))
    return JsonResponse({'action': action_data(action)}, status=201)


@require_POST
@assistant_api
def confirm(request, action_id):
    if body(request).get('confirm') is not True:
        raise ValueError('Confirm the action before continuing.')
    enforce_rate(request, 'confirm', 15)
    with transaction.atomic():
        action = get_object_or_404(ChatAction.objects.select_for_update().filter(
            message__session__in=owned_sessions(request), browser_key=browser_key(request)), pk=action_id)
        if action.confirmed_at:
            return JsonResponse(action.result)
        if action.expires_at <= timezone.now():
            raise ChatConflict('This confirmation has expired. Select the product again to continue.')
        product = action.product
        if not product.is_active and action.kind != ChatAction.Kind.REMOVE:
            raise ChatConflict('This product is no longer available.')
        # Use the current session contents if a different assistant action finished on another tab.
        session_row = Session.objects.select_for_update().filter(session_key=request.session.session_key).first()
        if session_row:
            request.session.clear()
            request.session.update(session_row.get_decoded())
        cart = Cart(request)
        if action.kind in (ChatAction.Kind.UPDATE, ChatAction.Kind.REMOVE) and str(product.pk) not in cart.cart:
            raise ChatConflict('This product is no longer in your cart.')
        if action.kind in (ChatAction.Kind.CART, ChatAction.Kind.UPDATE):
            try:
                cart.add_validated(product, quantity=action.quantity, override=action.kind == ChatAction.Kind.UPDATE)
            except CartError as exc:
                raise ChatConflict(str(exc)) from exc
        elif action.kind == ChatAction.Kind.REMOVE:
            cart.remove(product)
        else:
            add_to_wishlist(request, product.pk)
        url = reverse('wishlist' if action.kind == ChatAction.Kind.WISHLIST else 'cart')
        data = {'added': action.kind in (ChatAction.Kind.CART, ChatAction.Kind.WISHLIST),
                'operation': action.kind, 'cart_count': len(cart), 'wishlist_count': wishlist_count(request), 'url': url}
        request.session.save()
        request.session.modified = False
        action.confirmed_at, action.result = timezone.now(), data
        action.save(update_fields=['confirmed_at', 'result'])
        return JsonResponse(data)
