import re,json
from pathlib import Path
root=Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'
for r in json.load(open('batch.json')):
 l=(root/('daesan3833_'+r['id']+'.txt')).read_text().splitlines()
 s=' '.join(l).lower().replace(' ','')
 for group,patterns in enumerate([['합성','데크','132'],['osb','재단|절단'],['석고','상차|출고','부속|부자재|m바|m-bar'],['uv','고무나무','착색|색상|샘플'],['방부목','21.?x.?120|21x120'],['스크랩아트'],['멀바우','910','1220']]):
  if all(re.search(p,s) for p in patterns):
   print(group,r['id'],l[0][:33])
   if group==0:print(' '.join(l[i]+':'+l[i+1] for i in range(len(l)-1) if '132' in l[i])[:170])
