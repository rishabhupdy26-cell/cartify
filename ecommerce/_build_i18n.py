#!/usr/bin/env python
"""Build all translation .po/.mo files for 7 Indian languages.
Run: cd ecommerce && python _build_i18n.py
"""
import os, json, polib

BASE = os.path.dirname(os.path.abspath(__file__))
LOCALE = os.path.join(BASE, 'locale')
JSON_PATH = os.path.join(BASE, '_translations.json')
LANGS = ['hi','ta','te','kn','ml','bn','mr']

with open(JSON_PATH, 'r', encoding='utf-8') as f:
    DATA = json.load(f)

print(f"Loaded {len(DATA)} message IDs from _translations.json")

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
    for msgid, translations in DATA.items():
        tr = translations.get(lang, '')
        if tr:
            po.append(polib.POEntry(msgid=msgid, msgstr=tr))
            count += 1

    d = os.path.join(LOCALE, lang, 'LC_MESSAGES')
    os.makedirs(d, exist_ok=True)
    po_path = os.path.join(d, 'django.po')
    mo_path = os.path.join(d, 'django.mo')
    po.save(po_path)
    po.save_as_mofile(mo_path)
    print(f"  {lang}: {count} entries -> django.po + django.mo")

print("\nDone! All .po and .mo files generated successfully.")
