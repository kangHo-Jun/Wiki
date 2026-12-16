from sources import *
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
lock={k:hashlib.sha256(json.dumps(v,ensure_ascii=False).encode()).hexdigest() for k,v in items.items()}
path=base/'corpus-lock.json'
if path.exists(): assert lock==json.loads(path.read_text()),'corpus changed'
elif __name__=='__main__':path.write_text(json.dumps(lock,indent=2))
if __name__=='__main__':
 for key in 'pwb':print(key,sum(k.startswith(key) for k in items))
 for k,v in items.items():
  if k[0]=='p': print(k[:12],v[0][:35])
