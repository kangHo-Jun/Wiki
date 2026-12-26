from pathlib import Path
import json,sqlite3
base=Path(__file__).resolve().parent
db=sqlite3.connect((base/'auto.sqlite').as_uri()+'?mode=ro',uri=True)
for sid,p in db.execute('select id,result from documents order by id'):
 r=json.loads(p)
 print(sid,r['idea'],r['link'],r['judge'],r['reasons'])
print(db.execute('select * from failures').fetchall())
