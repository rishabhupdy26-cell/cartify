"""Temporary: dump the rendered Order change-form structure for diagnosis."""
import django as _dj, os as _os, re as _re
_b = _os.path.join(_os.path.dirname(_dj.__file__), 'contrib', 'admin', 'static', 'admin', 'css')
_r = open(_os.path.join(_b, 'responsive.css'), encoding='utf-8').read()
_f = open(_os.path.join(_b, 'forms.css'), encoding='utf-8').read()
_bs = open(_os.path.join(_b, 'base.css'), encoding='utf-8').read()
print('=== responsive.css: #container / min-width ===')
for m in _re.finditer(r'#container\s*\{[^}]*\}', _r): print(m.group(0))
print('=== responsive.css: 767px block (forms part) ===')
_i = _r.find('max-width: 767px'); _j = _r.find('.aligned label', _i)
print(_r[_j-900:_j+1400])
print('=== forms.css: tabular / inline-group overflow ===')
for m in _re.finditer(r'[^}]*\.tabular[^{]*\{[^}]*\}', _f): print(m.group(0).strip()[:300]); print('--')
print('=== base.css: .readonly / .form-row related ===')
for m in _re.finditer(r'[^}]*\.readonly[^{]*\{[^}]*\}', _bs + _f): print(m.group(0).strip()[:200]); print('--')
print('=== forms.css: related-widget-wrapper ===')
_w = open(_os.path.join(_b, 'widgets.css'), encoding='utf-8').read()
for m in _re.finditer(r'[^}]*related-widget-wrapper[^{]*\{[^}]*\}', _w): print(m.group(0).strip()[:300]); print('--')
print('=== forms.css: fieldBox / flex-container ===')
for m in _re.finditer(r'[^}]*(fieldBox|flex-container)[^{]*\{[^}]*\}', _f + _r): print(m.group(0).strip()[:300]); print('--')
print('=== forms.css: checkbox-row ===')
for m in _re.finditer(r'[^}]*checkbox-row[^{]*\{[^}]*\}', _f + _r): print(m.group(0).strip()[:300]); print('--')
print('==========================================')
import os, re, sys
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client
from django.test.utils import setup_test_environment
from orders.models import Order

setup_test_environment()
settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ['testserver']
staff = get_user_model().objects.filter(is_staff=True, is_active=True).first()
order = Order.objects.first()
print('staff:', staff, '| order:', order)
c = Client(); c.force_login(staff)
r = c.get(f'/admin/orders/order/{order.id}/change/')
print('status', r.status_code)
html = r.content.decode()
# body class
m = re.search(r'<body[^>]*class="([^"]*)"', html); print('body class:', m.group(1) if m else None)
# stylesheet / style order in <head>
head = html[:html.find('</head>')]
for mm in re.finditer(r'<link[^>]+rel="stylesheet"[^>]*>|<style>', head):
    print('  HEAD:', mm.group(0)[:110])
# first fieldset structure (collapsed whitespace)
i = html.find('<fieldset'); j = html.find('</fieldset>', i)
frag = re.sub(r'\s+', ' ', html[i:j+11])
frag = re.sub(r'<option[^>]*>[^<]*</option>', '', frag)
print(frag[:2500])
# inline group start
k = html.find('inline-group'); print('...INLINE:', re.sub(r'\s+',' ', html[k-30:k+600]))
