"""One post-commit confirmation per confirmed checkout, independent of page reloads."""
import logging

from django.db import transaction
from django.urls import reverse

from order_tracking.views import receipt_signer
from users import account_mail

logger = logging.getLogger(__name__)


def schedule_receipt(request, order):
    path = reverse('track_order', args=[order.pk])
    if order.user_id is None:
        path += '?receipt=' + receipt_signer(order).sign(str(order.pk))
    url = request.build_absolute_uri(path)
    payment = 'Cash on delivery' if order.payment_method == 'cod' else 'Paid'
    text = (f'Cartify confirmed order {order.order_number}. {payment}: INR {order.total_amount:.2f}.'
            f'\n\nCheck order status: {url}')
    if order.user_id is None:
        text += '\nThis private guest status link expires in 30 days. Keep it private.'

    def deliver():
        try:
            if account_mail.send(order.email, 'Cartify order confirmation', text):
                return
        except Exception:
            # Never pass provider exceptions, the private link or customer details to logs.
            pass
        logger.warning('Order confirmation email unavailable')

    transaction.on_commit(deliver)
