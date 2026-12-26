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
with TemporaryDirectory(dir='/tmp') as tmp:
 m=Path(tmp)/'db.sqlite'
 x='합판의 표면 색상은 밝은 갈색이다'
 y='합판의 표면 색상은 선명한 청색이다'
 results = [run(x,x,None,m),run(y,y,{'PROBE': True},m),run(y,y,{'PROBE': True},m)]
 with sqlite3.connect(m) as db:
  count=db.execute("SELECT count(*) FROM ltm_knowledge WHERE status='active'").fetchone()[0]
 print('pending,held,score,active', [r[1:] for r in results])
 if count:
  raise SystemExit('FAIL: repeated stale approval activated changed content')
 print('PASS: changed content remained inactive')
