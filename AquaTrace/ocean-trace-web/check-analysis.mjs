import {analyze} from './src/analysis.js'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const read=f=>JSON.parse(readFileSync(new URL(f,import.meta.url)))
const inputs=['features','weather','tracks'].map(k=>read('observations/'+k+'.json'))
for(const id of 'ABCDEFGHIJKL')for(const age of [1,2,3]){
  const actual=analyze(...inputs,id,age,15)
  const ref=read('../data/cases/'+actual.case_id+'.json')
  const summary=c=>c.candidates.map(r=>[r.id,r.score,r.time,r.flags])
  assert.deepEqual(summary(actual),summary(ref))
  assert.equal(actual.source.lat,ref.source.lat)
  assert.equal(actual.forward[24].lon,ref.forward[24].lon)
  assert.ok(analyze(...inputs,id,age,5).candidates.every(r=>r.km<=5))
  console.log(actual.case_id,'passed')
}
