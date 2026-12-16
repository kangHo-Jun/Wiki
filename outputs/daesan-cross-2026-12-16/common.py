import json, re, hashlib, sys
from pathlib import Path
base=Path(__file__).resolve().parent
raw=Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'
def get(s):return json.loads((base/(s+'.json')).read_text())
def save(s,x): (base/(s+'.json')).write_text(json.dumps(x,ensure_ascii=False,indent=1)+'\n')
def blob(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def sha(b):return hashlib.sha256(b).hexdigest()
def lines(k):return (raw/('daesan3833_'+k+'.txt')).read_text().splitlines()
