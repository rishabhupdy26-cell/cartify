from django import template
from orders.aftercare import policy
from orders.return_service import eligibility

register = template.Library()
register.simple_tag(policy, name="return_policy")
register.simple_tag(eligibility, name="return_options")


@register.simple_tag
def return_alerts(user):
    from orders.return_service import unread_events

    return unread_events(user).count()
