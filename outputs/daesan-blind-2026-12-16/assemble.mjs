import { readFileSync, writeFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { homedir } from 'node:os'
import { join } from 'node:path'
import assert from 'node:assert/strict'
import Ajv from 'ajv'

const file = name => new URL(name, import.meta.url)
const read = name => JSON.parse(readFileSync(file(name),'utf8'))
const save = (name, data) => writeFileSync(file(name),JSON.stringify(data,null,2)+'\n')
for (const row of readFileSync(file('review.sha256'),'utf8').trim().split('\n')) {
  const [digest,name] = row.split('  ')
  assert.equal(createHash('sha256').update(readFileSync(file(name))).digest('hex'),digest,name+' changed: repeat review')
}
const validate = new Ajv({strict:true}).compile(read('../../docs/knowledge-expansion/daesan-v1/knowledge.schema.json'))
const raw = new Map()
for (const {id,sha256} of read('sample.json')) {
  assert.match(id,/^\d{12}$/)
  const source = join(homedir(),'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog','daesan3833_'+id+'.txt')
  const bytes = readFileSync(source)
  assert.equal(createHash('sha256').update(bytes).digest('hex'),sha256)
  raw.set(id,{sha256,lines:bytes.toString('utf8').split(/\r?\n/)})
}
assert.equal(raw.size,16)
const verdict = read('verdict.json')
const mined = read('mined.json')
assert.equal(verdict.reviews.length,mined.length)
const decisions = new Map(verdict.reviews.map(r=>[r.id,r]))
assert.equal(decisions.size,mined.length)
assert.equal(new Set(mined.map(r=>r.id)).size,mined.length)
const evidence = []
const insights = mined.map(card=>{
  const review = decisions.get(card.id)
  assert(['유지','수정','보류'].includes(review.decision))
  const links = card.links.map((link,i)=>{
    const source = raw.get(link.source)
    assert(source,'sample boundary')
    const id = card.id+'-'+(i+1)
    const lines = link.lines
    assert(lines.every((n,j)=>Number.isInteger(n)&&n>0&&n<=source.lines.length&&(!j||n>lines[j-1])))
    const excerpt=lines.map(n=>source.lines[n-1]).join('\n')
    assert(!/0\d{1,2}[- ]\d{3,4}[- ]\d{4}/.test(excerpt))
    evidence.push({id,source:'blog:'+link.source,sha256:source.sha256,lines,excerpt,
      stage:'과거기록',subject:link.subject,scope:source.lines[1].trim()+' 당시 글의 설명',unknown:card.boundary})
    return {evidence:id,role:link.role,reason:link.reason}
  })
  return {...card,links,novelty:'기존 발행 글과 의미 중복 검토 전',status:review.decision==='유지'?'후보':'보류'}
})
const data={version:1,evidence,insights}
assert(validate(data),JSON.stringify(validate.errors))
const truth=[true,false,false,true,false,true,true,false]
assert.equal(verdict.controls.length,truth.length)
assert(verdict.controls.every(b=>typeof b==='boolean'))
const pairs=mined.map(c=>new Set(c.links.map(l=>l.source)))
const stats={documents:raw.size,used:new Set(mined.flatMap(c=>c.links.map(l=>l.source))).size,
  cards:mined.length,linked:pairs.filter(s=>s.size>1).length,
  retained:insights.filter(c=>c.status==='후보').length,
  linkedRetained:insights.filter((c,i)=>c.status==='후보'&&pairs[i].size>1).length,
  controls:truth.map((answer,i)=>answer===verdict.controls[i])}
save('validated.json',data)
console.log(stats)
