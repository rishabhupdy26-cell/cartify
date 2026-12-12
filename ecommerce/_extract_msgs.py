import re, os

msgs = set()
base = r'c:\Users\rishabh\Downloads\ecommerce shopdjango\ecommerce'

for root, dirs, files in os.walk(base):
    if '.venv' in root or 'staticfiles' in root or '__pycache__' in root:
        continue
    for f in files:
        if not (f.endswith('.html') or f.endswith('.py')):
            continue
        path = os.path.join(root, f)
        try:
            content = open(path, 'r', encoding='utf-8').read()
        except:
            continue
        # {% trans "..." %} or {% trans '...' %}
        for m in re.findall(r"""{%\s*trans\s+["']([^"']+)["']""", content):
            msgs.add(m)
        # {% blocktranslate ... %}...{% endblocktranslate %}
        for m in re.findall(r'{%\s*blocktranslate[^%]*%}(.*?){%\s*endblocktranslate', content, re.DOTALL):
            msgs.add(m.strip())
        # _('...')
        for m in re.findall(r"_\(\s*'([^']+)'\s*\)", content):
            msgs.add(m)

for m in sorted(msgs):
    print(repr(m))
print(f'\nTotal: {len(msgs)}')
