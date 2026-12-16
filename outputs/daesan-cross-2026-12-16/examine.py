from common import *
import sys
sys.path.append(str(base.parent/'daesan-auto-2026-12-16'))
from indexing import items
cards=get('blind')
docs=get('sample')
hits=get('hits')
def card(i):
 c=cards[i-1]
 d=docs[c['id']-1]
 print(i,c)
 for n in c.get('rows',[]):print(n,d['rows'].get(str(n),'없는 행'))
def near(i):
 c=cards[i-1]
 print(i,c.get('act'),c.get('hyp'))
 for group in ['p','b']:
  for key in hits[i-1][group][:3]:print(key[:9],items[key][0][:38])
