from engine import *
from stage import pool
root=base/'incremental'
root.mkdir(exist_ok=True)
folder=root/'inbox'
folder.mkdir(exist_ok=True)
if not (root/'engine.sqlite').exists():
    for name in ['engine.sqlite','opinions.sqlite']:
        with sqlite3.connect(base/name) as origin,sqlite3.connect(root/name) as dest:origin.backup(dest)
r=pool[11]
assert r['id']=='223079005033'
name='daesan3833_'+r['id']+'.txt'
if not (folder/name).exists():
    data=(raw/name).read_bytes()
    assert sha(data)==r['sha256']
    (folder/name).write_bytes(data)
def routed(m,p):
    if m=='claude':raise RuntimeError('quota, deferred')
    return invoke(m,p)
cycle(folder,root,routed)
db=connect(root)
db.execute("attach database ? as earlier",(str(base/'engine.sqlite'),))
for t in ['card','scan','source','recheck']:
    assert not db.execute('select * from earlier.'+t+' except select * from main.'+t).fetchall()
assert db.execute("select count(*) from scan").fetchone()==(13,)
print('PASS original rows unchanged and 13 scanned')
