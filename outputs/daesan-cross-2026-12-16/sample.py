from common import *
excluded=set(get('../daesan-trio-2026-12-16/cases'))
excluded.update(i for i,*_ in get('../daesan-auto-2026-12-16/holdout'))
excluded.update(f.stem.split('_')[1] for f in (base.parent/'daesan-auto-2026-12-16/inbox').glob('*.txt'))
excluded.update(r['id'] for r in get('../daesan-discovery-2026-12-16/sample'))
pool=sorted((r for r in get('../daesan-kb-2026-12-16/batch') if r['id'] not in excluded),key=lambda v:sha(('cross30-v1'+v['sha256']).encode()))
sample=[]
for r in pool:
 k=r['id']
 assert sha((raw/('daesan3833_'+k+'.txt')).read_bytes())==r['sha256']
 l=lines(k)
 rows={i:t.strip() for i,t in enumerate(l,1) if (i==1 or i>=5) and t.strip(' \u200b') and not re.search(r'문의|전화|휴대|연락|톡톡|위치:|주소|사이트|http|www\.|@|\d{2,4}[- .]\d{3,4}[- .]\d{4}|\d{4}-\d{4}|대표번호|카카오|담당자|고객님|사장님|[A-Za-z0-9_=-]{25}',t)}
 if sum(map(len,rows.values()))<400: continue
 sample.append(dict(**r,rows=rows))
 if len(sample)==30:break
print(len(pool),len(sample),sum(len(blob(r)) for r in sample))
for n,r in enumerate(sample,1): print(n,r['id'],r['rows'][1][:28])
save('sample',sample)
