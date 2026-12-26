from engine import *
from collections import Counter
db=sqlite3.connect('incremental/engine.sqlite')
assert db.execute('pragma integrity_check').fetchone()==('ok',)
assert not db.execute('pragma foreign_key_check').fetchall()
out=['# 대산 가설 검증 기록','', '첫 12편과 추가 1편의 실험 스냅샷. 아래 내용은 Codex의 예측과 시험 제안으로, 시공 지시나 검증 완료 사실로 인용할 수 없다. 행 번호는 원본 기준이다.','']
for sql in ['select novelty,count(*) from queue group by 1','select result,count(*) from recheck group by 1','select json_extract(answer,"$.evidence"),count(*) from scan group by 1','select step,count(*),round(sum(seconds),2) from trace group by 1','select step,count(*) from retry group by 1']:
    print(db.execute(sql).fetchall())
old=catalog()
for i,c,a,h,s,v in db.execute('select id,candidate,decision,hits,state,answer from card join scan using(id) order by id="223079005033",id'):
    c,a,h,v=map(json.loads,[c,a,h,v])
    link=a['link']
    text=old.get(link,h.get(link,{}).get('title',''))
    out.extend([f"## {i} · {a['novel']} · {s}",'',f"- 관찰 ({','.join(map(str,c['rows']))}행) — {c['fact']}",f"- 가설 — {c['hyp']}",f"- 시험안 — {c['test']}",f"- 시험 뒤 행동 제안 — {c['act']}",f"- 연결 {link} — {text}",f"- 연결 이유 — {a['relation']}",f"- 중복 심사 {a['near']} — {a['reason']}",f"- 후보 간 중복 {v['pair']} — {v['dup']}",f"- 다른 가설과 대조 {v['target']} {v['rows']} — {v['evidence']} · {v['why']}",''])
Path('cards.md').write_text('\n'.join(out))
