from engine import *
from sweep import sweep
db=connect(base)
for g in batches(documents()):
    sweep(db,g,invoke,trace)
    with db:db.executemany("delete from retry where id=? and step='scan'",[(d['id'],) for d in g])
    print('scan ok',flush=True)
