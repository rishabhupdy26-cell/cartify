"""Extract all translatable strings from templates and Python files."""
import re, glob

strings = set()
for pattern in [
    'templates/**/*.html',
    'cart/**/*.py', 'catalog/**/*.py', 'orders/**/*.py',
    'payments/**/*.py', 'users/**/*.py', 'wishlist/**/*.py',
    'order_tracking/**/*.py', 'promotions/**/*.py', 'gamification/**/*.py',
    'core/**/*.py',
]:
    for f in glob.glob(pattern, recursive=True):
        if any(skip in f for skip in ['staticfiles', '.venv', '__pycache__', 'migrations']):
            continue
        try:
            content = open(f, 'r', encoding='utf-8').read()
        except Exception:
            continue
        # Django template: {% trans "..." %} and {% trans '...' %}
        for m in re.finditer(r'{%\s*trans\s+"([^"]+)"', content):
            strings.add(m.group(1))
        for m in re.finditer(r"{%\s*trans\s+'([^']+)'", content):
            strings.add(m.group(1))
        # Django template: {% blocktranslate %} (msgid is usually inline)
        for m in re.finditer(r'{%\s*blocktrans(?:late)?[^%]*%}(.*?){%\s*endblocktrans', content, re.DOTALL):
            text = m.group(1).strip()
            if text and len(text) < 200:
                strings.add(text)
        # Python _('...') and _("...")
        for m in re.finditer(r"_\(\s*'([^']+)'\s*\)", content):
            strings.add(m.group(1))
        for m in re.finditer(r'_\(\s*"([^"]+)"\s*\)', content):
            strings.add(m.group(1))

for s in sorted(strings):
    print(s)
