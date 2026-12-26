from common import *
from collections import Counter
import sys
sys.path.append(str(base.parent/'daesan-auto-2026-12-16'))
from indexing import items
a,b,n,keys,blind=map(read,('audit','second','novelty','key','blind'))
assert len(a)==len(b)==len(n)==len(keys)==len(blind)==12
totals={}
out=['# 두 근거 심사와 차별성 심사를 합친 결과','','G는 근거, F는 반증, V는 실무 가치다. 앞뒤 세 숫자는 두 심사자의 G·F·V 순서다. 두 심사가 모두 112이고 차별성이 신규여야 실험 후보로 분류했다. 연결은 별도 판정이다.','','|모델·글|심사 번호|G F V|연결 ① / ②|차별성|결정|','|---|---:|---|---|---|---|']
notes=[]
for m in ['apple','codex','claude']:
 cnt=Counter()
 for k,i in sorted((k,i) for i,k in enumerate(keys) if k.startswith(m)):
  u,v,e,x=a[i],b[i],n[i],blind[i]
  c=x['answer']
  assert c==read(k)['response'] and x['case']==int(k[-1])
  assert e['near'] in items and e['N'] in ['신규','중복','보강','계획충돌']
  for j in (u,v):
   assert j['L'] in ['연결','기권','오류'] and j['V'] in [0,1,2]
  hit=c['row'] in read('cases')[x['source']]
  fmt=lambda j:''.join(str(j[f]) for f in 'GFV')
  found=hit and fmt(u)==fmt(v)=='112'
  passed=found and e['N']=='신규'
  link=u['L'] if u['L']==v['L'] else '불일치'
  cnt.update({'row':hit,'G':min(u['G'],v['G']),'F':min(u['F'],v['F']),'V2':min(u['V'],v['V'])==2,'found':found,'novel':e['N']=='신규','passed':passed,link:1})
  out.append(f"|{k}|{i+1}|{fmt(u)} / {fmt(v)}|{u['L']} / {v['L']}|{e['N']}|{'실험 후보' if passed else '보류'}|")
  notes+=['',f"## {k} · {c['question']}",'',f"[글 {x['source']}](https://blog.naver.com/daesan3833/{x['source']}) · 인용 {c['row']}행 · 기존 지식 {c['key']}번 (0은 미연결)",'',c['hypothesis'],'','**반증** '+c['falsifier'],'','**행동** '+c['action'],'','**연결 근거** '+c['reason'],'','**심사 ①** '+u['reason'],'','**심사 ②** '+v['reason'],'','**기존 글 대조** '+e['reason']+' 《'+items[e['near']][0]+'》']
 totals[m]=dict(cnt)
 print(m,totals[m])
save('totals',totals)
(base/'results.md').write_text('\n'.join(out+notes)+'\n')
