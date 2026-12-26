from engine import *
with (base/'notes.lock').open('w') as guard:
    fcntl.flock(guard,fcntl.LOCK_EX)
    db=connect(base)
    for g in batches(documents()):
        cards=[json.loads(db.execute('select candidate from card where id=?',(d['id'],)).fetchone()[0]) for d in g]
        rec=invoke('claude',critique_prompt(g,cards))
        with sqlite3.connect(base/'opinions.sqlite') as side:
            if not side.execute('select count(*) from notes where id=?',(g[0]['id'],)).fetchone()[0]:
                trace(db,'notes',annotate(base,g,cards,invoke))
        print('notes',len(g),flush=True)
