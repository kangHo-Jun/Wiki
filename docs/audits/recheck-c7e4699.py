"""Offline synthetic review of c7e4699. Uses ephemeral in-memory stores only."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'outputs/daesan-nextgen-engine'))
import auto_miner as a
from unittest.mock import patch
for case,q,c in [
('control','합판의 표면 색상은 밝은 갈색이다','합판의 표면 색상은 밝은 갈색이다'),
('original','합판의 표면 색상은 밝은 갈색이다','해당 합판을 설치하면 전기료가 83% 줄어든다'),
('negation','이 합판은 방수 성능을 보장하지 않는다','이 합판은 방수 성능을 보장한다'),
('unit','합판의 최대 허용 두께는 9.5mm이다','합판의 최대 허용 두께는 9.5cm이다'),
('digits','합판의 최대 허용 두께는 183mm이다','합판의 최대 허용 두께는 83mm이다'),
('direction','합판의 권장 두께는 12mm 이상이다','합판의 권장 두께는 12mm 이하이다'),
('unrelated','합판의 표면 색상은 밝은 갈색이다','합판의 운송은 부산 항구에서 시작된다')]:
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
  def run(opt=None):
   r=a.run_autonomous_9family_engine(human_reviewer_decisions=opt)
   return [r[k] for k in ['mined_items_total','awaiting_human_count','held_count','overall_avg_score','promoted_ltm_count']]
  default = run()
  assert default[0] == 1, "fixture failed to parse"
  try:
   invalid = run({'PROBE':'false'})[-1]
  except (ValueError, TypeError):
   invalid = 'rejected'
  print(case, 'pending,held,score,active', default[1:],
        'False active',run({'PROBE':False})[-1], 'string false active',invalid)
