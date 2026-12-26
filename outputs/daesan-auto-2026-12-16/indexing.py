from pathlib import Path
import json,hashlib,re

import sqlite3, html, unicodedata
db=Path.home()/'Documents/Codex/2026-09-11/new-chat-2/outputs/blog-pipeline/posts.sqlite'
def clean(s):
 return ' '.join(unicodedata.normalize('NFC',html.unescape(re.sub('<[^>]+>',' ',s))).split())
items={}
con=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
for i,title,body,channel,state in con.execute("select id,title,body,channel,state from articles where state in ('published','reserved','draft') order by id"):
 items[('p' if state=='published' else 'w')+str(i)]=(clean(title),clean(body),channel,state)
con.close()
for f in sorted((Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog').glob('daesan3833_*.txt')):
 lines=f.read_text().splitlines()
 items['b'+f.stem.split('_')[-1]]=(lines[0][4:],clean(' '.join(lines[3:])),'naver','archive')
assert all(x[1] for x in items.values())

from collections import Counter
from math import log,sqrt
def grams(text):
 s=re.sub('[^가-힣a-z0-9]','',text.lower())
 return Counter(s[i:i+2] for i in range(len(s)-1))
bags={k:grams((v[0]+' ')*3+v[1]) for k,v in items.items()}
df=Counter(g for d in bags.values() for g in d)
def unit(d):
 w={g:(1+log(n))*log((len(items)+1)/(df[g]+1)) for g,n in d.items() if g in df}
 norm=sqrt(sum(x*x for x in w.values())) or 1
 return {g:x/norm for g,x in w.items()}
vec={k:unit(d) for k,d in bags.items()}
