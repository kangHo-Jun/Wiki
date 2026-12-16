from common import *
costs=[]
for review in (False,True):
 for model in ('codex','claude'):
  for i in range(3):
   k=model+str(i)+('-review' if review else '')
   r=get(k)
   u=r['usage']
   if model=='claude':
    a,b,c,d=[u[j] for j in ('input_tokens','cache_read_input_tokens','cache_creation_input_tokens','output_tokens')]
    price=r['usd']
    assert abs(price-(4*a+.2*b+5*u['cache_creation']['ephemeral_5m_input_tokens']+8*u['cache_creation']['ephemeral_1h_input_tokens']+20*d)/1e6)<.001
   else:
    assert len(u)==1
    u=u[0]
    b,c,d=[u[j] for j in ('cached_input_tokens','cache_write_input_tokens','output_tokens')]
    a=u['input_tokens']-b-c
    assert a>=0
    price=(10*a+b+12.5*c+50*d)/1e6
   costs.append(dict(run=k,model=model,batch=i,stage='review' if review else 'mine',start=r['start'],end=r['end'],seconds=r['end']-r['start'],regular=a,cacheRead=b,cacheWrite=c,out=d,usd=price))
def total(rows):
 return dict(jobs=len(rows),seconds=round(sum(x['seconds'] for x in rows),2),span=round(max(x['end'] for x in rows)-min(x['start'] for x in rows),2),usd=round(sum(x['usd'] for x in rows),6),**{k:sum(x[k] for x in rows) for k in ['regular','cacheRead','cacheWrite','out']})
stats={}
for m in ['codex','claude']:
 for stage in ['mine','review']:
  stats[m+stage]=total([c for c in costs if c['model']==m and c['stage']==stage])
stats['both']=total(costs)
print(stats)
save('costs',dict(stats=stats,records=costs))
