from common import *
import sys
sys.path.append(str(base.parent/'daesan-auto-2026-12-16'))
from indexing import items
data=read('blind')
audit=read('audit')
nov=read('novelty')
key=read('key')
assert len(set(key))==len(data)==len(audit)==len(nov)==12
out=['# 블라인드 심사와 답변 원문','','근거 G · 반증 F · 실무 가치 V · 연결 L · 발행 차별성 N. 현장 검증 전 가설이며 탈락한 답변도 그대로 남겼다.']
for m in ['apple','codex','claude']:
 totals=[0]*8
 for k,i in sorted((k,i) for i,k in enumerate(key) if k.startswith(m)):
  a,b,c=data[i],audit[i],nov[i]
  r=a['answer']
  assert all(v==read(k)['response'].get(j) for j,v in r.items())
  assert b['L'] in ['연결','기권','오류'] and c['N'] in ['신규','중복','보강','계획충돌']
  assert c['near'] in items
  found=b['G']==b['F']==1 and b['V']==2
  passed=found and c['N']=='신규'
  totals=[x+y for x,y in zip(totals,[b['G'],b['F'],found,b['L']=='연결',b['L']=='기권',b['L']=='오류',c['N']=='신규',passed])]
  print(k,i+1,b['G'],b['F'],b['V'],b['L'],c['N'],passed)
  out+=['',f"## {k} · 심사 {i+1} · "+('실험 후보' if passed else '보류'),'',f"[원문 {r['row']}행](https://blog.naver.com/daesan3833/{a['source']}) · G{b['G']} F{b['F']} V{b['V']} · {b['L']} · {c['N']}",'']
  out +=[f"- {label} — {r[field]}" for label,field in zip(['질문','가설','반증','행동','연결 번호','연결 이유'],['question','hypothesis','falsifier','action','key','reason'])]
  out+=['','**반박** '+b['reason'],'','**대조** '+c['reason']+' 《'+items[c['near']][0]+'》']
 print(m,totals)
(base/'report.md').write_text('\n'.join(out)+'\n')
