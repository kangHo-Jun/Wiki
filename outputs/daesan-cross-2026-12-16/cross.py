from common import *
cards=get('blind')
mask=get('map')
index={(m,r['id']):i for i,(m,r) in enumerate(zip(mask,cards))}
assert len(index)==60
keep={}
for m,peer in [('codex','claude'),('claude','codex')]:
 for b in range(3):
  assert get(m+str(b))['hash']==get(peer+str(b))['hash']
  for review in get(peer+str(b)+'-review')['data']:
   assert type(review['keep']) is bool and 0<=review['score']<=10
   keep[index[m,review['id']]]=review
def accepted(i):return keep[i]['keep'] and keep[i]['score']>=8 and not cards[i].get('skip')
arms={k:[] for k in ['codex','claude','both','fixed','filtered','codexReview','claudeReview']}
for n in range(1,31):
 a,b=index['codex',n],index['claude',n]
 for k,i in [('codex',a),('claude',b)]:
  if not cards[i].get('skip'):arms[k].append(i)
  if accepted(i):arms[k+'Review'].append(i)
 pair=[a,b] if n%2 else [b,a]
 if not cards[pair[0]].get('skip'):arms['fixed'].append(pair[0])
 if accepted(pair[0]):arms['filtered'].append(pair[0])
 valid=[i for i in pair if accepted(i)]
 if valid:arms['both'].append(max(valid,key=lambda i:keep[i]['score']))
save('arms',arms)
save('votes',[keep[i] for i in range(60)])
print({k:len(v) for k,v in arms.items()})
