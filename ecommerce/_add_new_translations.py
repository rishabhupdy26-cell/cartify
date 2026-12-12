#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Add all new translations and rebuild .po/.mo files."""
import json, os, re, polib
BASE = os.path.dirname(os.path.abspath(__file__))
jp = os.path.join(BASE, '_translations.json')
LOCALE = os.path.join(BASE, 'locale')
LANGS = ['hi','ta','te','kn','ml','bn','mr']

with open(jp, 'r', encoding='utf-8') as f:
    d = json.load(f)

# Extract ALL trans strings from templates
tdir = os.path.join(BASE, 'templates')
all_ids = set()
for root, dirs, files in os.walk(tdir):
    if 'admin' in root: continue
    for fname in files:
        if not fname.endswith('.html'): continue
        with open(os.path.join(root, fname), 'r', encoding='utf-8') as f:
            c = f.read()
        for m in re.finditer(r'\{%\s*trans\s+"([^"]+)"\s*%\}', c):
            all_ids.add(m.group(1))
        for m in re.finditer(r"\{%\s*trans\s+'([^']+)'\s*%\}", c):
            all_ids.add(m.group(1))

missing = [x for x in all_ids if x not in d]
if missing:
    print(f"WARNING: {len(missing)} msgids have no translations:")
    for m in sorted(missing)[:20]:
        print(f"  - {m}")
else:
    print(f"All {len(all_ids)} msgids have translations.")

# Rebuild .po/.mo
for lang in LANGS:
    po = polib.POFile()
    po.metadata = {
        'Project-Id-Version': 'Cartify 1.0',
        'Language': lang,
        'MIME-Version': '1.0',
        'Content-Type': 'text/plain; charset=UTF-8',
        'Content-Transfer-Encoding': '8bit',
        'Plural-Forms': 'nplurals=2; plural=(n != 1);',
    }
    count = 0
    for msgid, translations in d.items():
        tr = translations.get(lang, '')
        if tr:
            po.append(polib.POEntry(msgid=msgid, msgstr=tr))
            count += 1
    ldir = os.path.join(LOCALE, lang, 'LC_MESSAGES')
    os.makedirs(ldir, exist_ok=True)
    po.save(os.path.join(ldir, 'django.po'))
    po.save_as_mofile(os.path.join(ldir, 'django.mo'))
    print(f"  {lang}: {count}/{len(d)} entries")

print("Done! .po and .mo files rebuilt.")
