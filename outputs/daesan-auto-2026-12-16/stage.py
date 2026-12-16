from pathlib import Path
import json,hashlib
base=Path(__file__).resolve().parent
rows=json.loads((base.parent/'daesan-kb-2026-12-16/batch.json').read_text())
for row in rows:
 if row['id'] in ['222905594293','223326358988','222659827256','223011532954','223029138555','223305382327']:
  name='daesan3833_'+row['id']+'.txt'
  b=(Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'/name).read_bytes()
  assert hashlib.sha256(b).hexdigest()==row['sha256']
  with (base/'inbox'/name).open('xb') as f:f.write(b)
