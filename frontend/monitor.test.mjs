import test from 'node:test'
import assert from 'node:assert/strict'
import {summarize,elapsed,paused,settled} from './monitor.mjs'

function run(status,events){
  return {status,plan:{tasks:['sales','sales','inventory','analysis'].map((agent,i)=>({agent,task_id:'T'+(i+1)}))},
    events:events.map(([id,event],i)=>({task_id:'T'+id,event:'task_'+event,timestamp:new Date(i*100).toISOString()}))}
}

test('retries and mappings do not inflate active or peak counts',()=>{
  const m=summarize(run('running',[[1,'started'],[1,'retry'],[2,'started'],[2,'mapped'],[1,'completed'],[3,'started']]))
  assert.equal(m.active,2)
  assert.equal(m.peak,2)
  assert.equal(m.done,1)
  assert.equal(m.agents.length,3)
  assert.equal(m.agents[0].items.length,2)
  assert.equal(m.tasks[0].start,0)
  assert.equal(elapsed(m.tasks[0].end-m.tasks[0].start),'400 ms')
})
test('failure, no matches and skipped tasks have distinct outcomes',()=>{
  const m=summarize(run('failed',[[1,'started'],[1,'empty'],[2,'started'],[2,'failed'],[3,'skipped']]))
  assert.deepEqual(m.tasks.map(t=>t.state),['empty','failed','skipped','stopped'])
  assert.equal(m.agents[0].state,'failed')
  assert.equal(m.done,1)
  assert.equal(m.peak,1)
})
test('approval pause keeps monitoring until review, including direct order requests',()=>{
  const status='waiting_for_approval'
  assert.equal(paused(status),true)
  assert.equal(settled(status),false)
  assert.equal(summarize({status}).tasks.length,0)
  assert.equal(settled('completed'),true)
})
test('cancelled tasks stop without inventing completion',()=>{
  const m=summarize(run('cancelled',[[1,'started'],[2,'started']]))
  assert.equal(m.active,0)
  assert.equal(m.done,0)
  assert.equal(m.peak,2)
  assert.ok(m.tasks.every(t=>t.state==='stopped'))
})
