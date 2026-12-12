#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Generate translations for missing msgids using deep-translator."""
import json, os, re, time
BASE = os.path.dirname(os.path.abspath(__file__))
jp = os.path.join(BASE, '_translations.json')
with open(jp, 'r', encoding='utf-8') as f:
    d = json.load(f)

tdir = os.path.join(BASE, 'templates')
all_ids = set()
for root, dirs, files in os.walk(tdir):
    if 'admin' in root: continue
    for fname in files:
        if not fname.endswith('.html'): continue
        fp = os.path.join(root, fname)
        with open(fp, 'r', encoding='utf-8') as f:
            c = f.read()
        for m in re.finditer(r'\{%\s*trans\s+"([^"]+)"\s*%\}', c):
            all_ids.add(m.group(1))
        for m in re.finditer(r"\{%\s*trans\s+'([^']+)'\s*%\}", c):
            all_ids.add(m.group(1))

missing = sorted([x for x in all_ids if x not in d])
print(f"Total: {len(all_ids)}, missing: {len(missing)}")

try:
    from deep_translator import GoogleTranslator
    HAS_TRANSLATOR = True
except ImportError:
    HAS_TRANSLATOR = False
    print("deep-translator not installed. pip install deep-translator")

LANGS = ['hi','ta','te','kn','ml','bn','mr']

if HAS_TRANSLATOR and missing:
    for lang in LANGS:
        translator = GoogleTranslator(source='en', target=lang)
        for idx, msgid in enumerate(missing):
            if msgid not in d:
                d[msgid] = {}
            if d[msgid].get(lang):
                continue
            try:
                tr = translator.translate(msgid)
                d[msgid][lang] = tr or msgid
            except:
                d[msgid][lang] = msgid
            time.sleep(0.3)
            if (idx + 1) % 50 == 0:
                print(f"  {lang}: {idx+1}/{len(missing)}")
                with open(jp, 'w', encoding='utf-8') as f:
                    json.dump(d, f, ensure_ascii=False, indent=2)
                time.sleep(2)
        print(f"  {lang}: done ({len(missing)} strings)")
        with open(jp, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        time.sleep(3)
    print(f"Saved {len(d)} entries to _translations.json")
else:
    print("No translations added.")
