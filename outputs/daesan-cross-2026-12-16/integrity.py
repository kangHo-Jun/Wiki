from run import *
for i in range(3):
 for m in ('codex','claude'):
  for rev in (False,True):
   row=get(m+str(i)+('-review' if rev else ''))
   assert row['hash']==sha(prompt(m,i,rev).encode())
   assert row['code']==0
   assert len(row['data'])==10
   if rev:assert row['start']>=get(('claude' if m=='codex' else 'codex')+str(i))['end']
for i,r in enumerate(get('sample')):
 assert sha((raw/('daesan3833_'+r['id']+'.txt')).read_bytes())==r['sha256']
 for n,t in r['rows'].items(): assert lines(r['id'])[int(n)-1].strip()==t
for (i,c),m in zip(enumerate(get('blind')),get('map')):
 n=c['id']-1
 assert get(m+str(n//10))['data'][n%10]==c
print('30 source files, 12 prompts, 60 anonymous slots checked')
