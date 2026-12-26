from pathlib import Path
import json,sqlite3,hashlib
base=Path(__file__).resolve().parent
db=sqlite3.connect((base.parent/'daesan-kb-2026-12-16/knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
pool=[dict(id=i,sha256=h) for i,h in db.execute("select id,digest from sources where phase='추가' and not exists(select 1 from evidence where source=sources.id)")]
pool.sort(key=lambda r:hashlib.sha256(('discover1'+r['sha256']).encode()).hexdigest())
print(len(pool))
with (base/'sample.json').open('x') as f:json.dump(pool[:24],f,indent=2)
