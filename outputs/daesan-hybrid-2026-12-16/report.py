from search import *
from collections import defaultdict
groups=defaultdict(list)
lines=['# 대산 새 글 후보별 반박 기록','', '보류된 내용은 검토 전 원안을 보존했다. 판정과 사유를 먼저 확인한다.']
cards,raw,r1,r2=map(get,['cards','audit','novelty','second'])
assert len(cards)==len(raw)==len(r1)==len(r2)==10
for i,(c,r,a,b) in enumerate(zip(cards,raw,r1,r2),1):
 assert all(x['label'] in ['신규','보강','중복','보류'] and x['near'] in items for x in [a,b])
 verdict='원문 보류' if not r['ok'] else '계획 충돌' if a['collision'] or b['collision'] else '새 글' if a['label']==b['label']=='신규' else '기존 글 검토'
 groups[verdict].append(i)
 print(i,verdict,a['label'],b['label'])
 refs=[]
 for code,ns in c['refs'].items():
  url=docs[code][3].split()[-1]
  refs.append(f"[{code} {docs[code][1][4:]}]({url}) "+','.join(map(str,ns))+'행')
 lines+=['',f"## {i}. {verdict} · {c['q']}",'','**원문 심사** '+r['reason']]
 for j,x in enumerate([a,b],1):
  t,body,ch,state=items[x['near']]
  lines+=['',f"**차별성 {j} · {x['label']}** {x['reason']} 대조 글은 《{t}》({ch}, {state}, {x['near']})"]
 lines+=['','**검토 대상 원안** '+c['fact'],'','**행동 제안** '+c['action'],'','**한계** '+c['limit'],'',' · '.join(refs)]
print(dict(groups))
(base/'review.md').write_text('\n'.join(lines)+'\n')
