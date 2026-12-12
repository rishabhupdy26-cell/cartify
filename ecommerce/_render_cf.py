"""Temporary helper: render admin pages via the Django test client and save
standalone HTML (static URLs made absolute) so headless Chrome can screenshot
them without a login session. Appends a hidden measurement <pre> for --dump-dom.
Usage: python _render_cf.py <out_prefix>
"""
import os, re, sys
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client
from django.test.utils import setup_test_environment
from orders.models import Order
from catalog.models import Product

setup_test_environment()
settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ['testserver']
staff = get_user_model().objects.filter(is_staff=True, is_active=True).first()
order = Order.objects.first()
product = Product.objects.first()
c = Client()
c.force_login(staff)

MEASURE = """
<pre id="__m" style="display:none"></pre>
<script>
window.addEventListener('load', function () {
  function r(el){ if(!el) return null; var b=el.getBoundingClientRect(); return [Math.round(b.left),Math.round(b.top),Math.round(b.width),Math.round(b.height)]; }
  var out = {};
  out.viewport = [window.innerWidth, window.innerHeight];
  out.docScrollWidth = document.documentElement.scrollWidth;
  out.bodyScrollWidth = document.body.scrollWidth;
  out.overflowX = document.documentElement.scrollWidth > window.innerWidth;
  out.content = r(document.getElementById('content'));
  out.contentMain = r(document.getElementById('content-main'));
  out.labels = [];
  document.querySelectorAll('fieldset.aligned .form-row label').forEach(function(l){
    var cs = getComputedStyle(l);
    out.labels.push({t:l.textContent.trim(), rect:r(l), display:cs.display, color:cs.color, visibility:cs.visibility, opacity:cs.opacity});
  });
  out.fields = [];
  document.querySelectorAll('fieldset.aligned .form-row input, fieldset.aligned .form-row select, fieldset.aligned .form-row textarea, fieldset.aligned .form-row .readonly').forEach(function(f){
    var cs = getComputedStyle(f);
    out.fields.push({id:f.id||f.className, tag:f.tagName, rect:r(f), h:cs.height, lh:cs.lineHeight, pad:cs.padding, fs:cs.fontSize, box:cs.boxSizing, w:cs.width, maxw:cs.maxWidth});
  });
  out.wide = [];
  document.querySelectorAll('body *').forEach(function(el){
    var b = el.getBoundingClientRect();
    if (b.right > window.innerWidth + 1 && b.width > 0) out.wide.push({sel:(el.tagName+'#'+(el.id||'')+'.'+(el.className && el.className.baseVal===undefined ? String(el.className).split(' ').join('.') : '')).slice(0,80), right:Math.round(b.right), w:Math.round(b.width)});
  });
  out.wide = out.wide.slice(0, 25);
  document.getElementById('__m').textContent = JSON.stringify(out, null, 1);
});
</script>
"""


def save(url, out_path):
    r = c.get(url)
    html = r.content.decode()
    html = html.replace('href="/static/', 'href="http://127.0.0.1:8000/static/')
    html = html.replace('src="/static/', 'src="http://127.0.0.1:8000/static/')
    html = html.replace('src="/media/', 'src="http://127.0.0.1:8000/media/')
    html = html.replace('</body>', MEASURE + '</body>')
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)
    print(out_path, 'status', r.status_code, 'len', len(html))


prefix = sys.argv[1] if len(sys.argv) > 1 else '_cf'
save(f'/admin/orders/order/{order.id}/change/', f'{prefix}_order.html')
save(f'/admin/catalog/product/{product.id}/change/', f'{prefix}_product.html')
save('/admin/orders/order/', f'{prefix}_orderlist.html')
save('/admin/', f'{prefix}_index.html')
save(f'/admin/auth/group/add/', f'{prefix}_group_add.html')
