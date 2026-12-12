#!/usr/bin/env python
"""Build all translation .po/.mo for 7 Indian languages. Run: python _build_all.py"""
import os,json,polib
B=os.path.dirname(os.path.abspath(__file__))
L=os.path.join(B,'locale')
T={}
def a(m,hi,ta,te,kn,ml,bn,mr):
    T[m]={'hi':hi,'ta':ta,'te':te,'kn':kn,'ml':ml,'bn':bn,'mr':mr}
# Load parts
for p in sorted(f for f in os.listdir(B) if f.startswith('_td') and f.endswith('.py')):
    exec(open(os.path.join(B,p),'r',encoding='utf-8').read())
print(f"Loaded {len(T)} translations")
for lang in ['hi','ta','te','kn','ml','bn','mr']:
    po=polib.POFile()
    po.metadata={'Project-Id-Version':'Cartify','Language':lang,
        'MIME-Version':'1.0','Content-Type':'text/plain; charset=UTF-8',
        'Content-Transfer-Encoding':'8bit'}
    for mid,tr in T.items():
        v=tr.get(lang,'')
        if v: po.append(polib.POEntry(msgid=mid,msgstr=v))
    d=os.path.join(L,lang,'LC_MESSAGES')
    os.makedirs(d,exist_ok=True)
    po.save(os.path.join(d,'django.po'))
    po.save_as_mofile(os.path.join(d,'django.mo'))
    print(f"  {lang}: {len(po)} entries")
print("Done!")
