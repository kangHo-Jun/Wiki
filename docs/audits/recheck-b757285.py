"""Offline adversarial audit. Uses only synthetic documents and temporary SQLite files."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "outputs/daesan-nextgen-engine"))
import auto_miner as a
from unittest.mock import patch
from tempfile import TemporaryDirectory
import sqlite3
def run(q,c,decision=None,m=':memory:'):
 raw=f"""title: 합판 외관 시험
source_id: PROBE
## 원문에서 확인한 내용
{q}. 합판의 뒷면 색상은 어두운 갈색이다.
## 활용 제안
{c}.
## 적용 한계
이 시험은 국내 개별 SKU의 성능을 대체하지 않는다.
"""
 with patch.object(a,'_resolve_corpus_entries',return_value=('synthetic',[dict(rel_path='wiki/test/probe.md',family='합판',title='합판 외관 시험',body=raw)])):
  r=a.run_autonomous_9family_engine(memory_db_path=m,human_reviewer_decisions=decision)
  return [r[k] for k in ['mined_items_total','awaiting_human_count','held_count','overall_avg_score','promoted_ltm_count']]
for case,q,c in [
('positive-negated','이 합판은 방수 성능을 보장한다','이 합판은 방수 성능을 보장하지 않는다'),
('swapped','합판의 폭은 900mm이고 높이는 2100mm이다','합판의 폭은 2100mm이고 높이는 900mm이다'),
('model','A형 합판의 두께는 9mm이고 B형 합판의 두께는 12mm이다','A형 합판의 두께는 12mm이다'),
('bound','합판의 두께는 12mm 미만이다','합판의 두께는 12mm 이하이다'),
('color','합판의 표면 색상은 밝은 갈색이다','합판의 표면 색상은 어두운 갈색이다')]:
 print(case,run(q,c))
for scenario in ('pending_then_changed','approved_then_changed'):
    with TemporaryDirectory(dir='/tmp') as d:
        memory = Path(d) / 'memory.db'
        approval = {'PROBE': True}
        before = '합판의 표면 색상은 밝은 갈색이다'
        after = '합판의 표면 색상은 선명한 청색이다'
        print(scenario, run(before, before, None if scenario.startswith('pending') else approval, memory))
        try:
            print('changed', run(after, after, approval, memory))
        except sqlite3.IntegrityError as exc:
            print('integrity error', exc)
        with sqlite3.connect(memory) as db:
            print('active', db.execute("SELECT verified_insight FROM ltm_knowledge WHERE status='active'").fetchall())
