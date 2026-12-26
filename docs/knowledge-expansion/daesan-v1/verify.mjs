import Ajv from 'ajv'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { strict as assert } from 'node:assert'

const read = name => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'))
const schema = new Ajv({strict: true}).compile(read('knowledge.schema.json'))
const root = join(homedir(), 'LLMWiki/daesan-wiki-sync/raw/sources')
const ledger = readFileSync(new URL('../../../outputs/field-edge-materials/full-pass/source-ledger.jsonl', import.meta.url), 'utf8')
const eligible = new Set(ledger.trim().split(/\r?\n/).map(line => JSON.parse(line))
  .filter(r => ['review_card_sections_read_and_routed','review_card_full_text_read_and_routed'].includes(r.status))
  .map(r => r.sha256))
const sha = data => createHash('sha256').update(data).digest('hex')
const input = read('examples.json')
const baseline = read('evidence-lock.json')

function verify(data) {
  if (!schema(data)) throw Error(JSON.stringify(schema.errors))
  const evidence = new Map()
  const ids = new Set()
  for (const item of [...data.evidence, ...data.insights]) {
    assert(!ids.has(item.id), 'duplicate id')
    ids.add(item.id)
  }
  for (const item of data.evidence) {
    const [kind,id] = item.source.split(':')
    const path = kind === 'call' ? 'calls/' + id + '-review.md' : 'daesan3833-blog/daesan3833_' + id + '.txt'
    const bytes = readFileSync(join(root,path))
    assert.equal(sha(bytes),item.sha256,'source changed')
    if (kind === 'call') assert(eligible.has(item.sha256),'ineligible')
    assert.equal(kind === 'blog',item.stage === '과거기록','stage type')
    const lines = bytes.toString('utf8').split(/\r?\n/)
    assert(item.lines.every((n,i) => n<=lines.length && (!i || n>item.lines[i-1])), 'line order')
    assert.equal(item.lines.map(n => lines[n-1]).join('\n'),item.excerpt,'excerpt changed')
    assert.equal(baseline[item.id],sha(JSON.stringify(item)),'evidence classification changed')
    evidence.set(item.id,item)
  }
  return data.insights.map(card => {
    const refs = card.links.map(link => evidence.get(link.evidence))
    assert(refs.every(Boolean),'missing reference')
    assert.equal(new Set(refs).size,refs.length,'duplicate link')
    const sources = new Set(refs.map(r => r.source))
    const {review,status,...body} = card
    const digest = sha(JSON.stringify([body,refs]))
    if (review) assert.equal(review.digest,digest,'review invalidated')
    if (card.links.some(link => link.role==='상충')) assert.equal(status,'보류','conflict')
    return {id:card.id, sources:sources.size, cards:[...sources].filter(x=>x.startsWith('call:')).length,
      status, digest, question:card.question}
  })
}

const result = verify(input)
if (process.argv.includes('--test')) {
  const attacks = [
    [d=>d.evidence[0].sha256='0'.repeat(64),/source changed/],
    [d=>d.evidence[0].excerpt+=' 납품 완료',/excerpt changed/],
    [d=>d.evidence[0].lines.reverse(),/line order/],
    [d=>d.evidence.find(e=>e.id==='stock').stage='납품완료',/enum/],
    [d=>d.evidence.find(e=>e.id==='resend').stage='관찰보고',/classification changed/],
    [d=>d.insights[0].links[0].evidence='missing',/missing reference/],
    [d=>d.insights[0].links.push(d.insights[0].links[0]),/duplicate link/],
    [d=>d.insights[0].id=d.insights[1].id,/duplicate id/],
    [d=>d.insights[0].links[0].role='조건보완',/contains/],
    [d=>d.insights[1].links[1].role='상충',/conflict/],
    [d=>d.insights[0].status='근거검토완료',/required/],
    [d=>{d.insights[0].review={digest:result[0].digest,counterclaim:'반론',verdict:'검토',comparison:'비교'}
      d.insights[0].decision+=' 재시공 발생'},/review invalidated/],
    [d=>delete d.insights[0].boundary,/required/]
  ]
  for (const [mutate,reason] of attacks) {
    const data = structuredClone(input)
    mutate(data)
    assert.throws(()=>verify(data),reason)
  }
  assert.equal(result.find(r=>r.id==='timber').sources,1)
  assert.equal(result.find(r=>r.id==='timber').cards,0)
  assert.equal(result.find(r=>r.id==='leaf').cards,2)
  console.log('blocked',attacks.length,'count checks',3)
}
console.log('evidence',input.evidence.length,'sources',new Set(input.evidence.map(e=>e.source)).size,'insights',result.length)
for (const row of result) console.log(row.id,row.status,row.sources,row.cards,row.question)
