export const settled = status => ['completed','cancelled','failed'].includes(status)
export const paused = status => status === 'waiting_for_approval'
export const label = s => (s || '').replaceAll('_',' ')
const inactive = ['skipped','completed','failed','empty']
const running = ['started','mapped','retry']
export const statusLabel = s => ({
  pending:'Queued', started:'Running', mapped:'Running', retry:'Retrying',
  empty:'No matches', waiting_for_approval:'Admin review', stopped:'Stopped'
}[s] || label(s).replace(/^./, c => c.toUpperCase()))

// Process events in server order. Equal timestamps do not imply simultaneous starts.
export function summarize(run){
  const events = run.events || []
  const tasks = (run.plan?.tasks || []).map(t=>({...t,state:'pending'}))
  const byId = new Map(tasks.map(t=>[t.task_id,t]))
  const live = new Set()
  let peak = 0
  for(const event of events){
    const task = byId.get(event.task_id)
    if(!task || !event.event.startsWith('task_'))continue
    const state = event.event.slice(5)
    task.state = state
    if(running.includes(state)){
      task.start ??= Date.parse(event.timestamp)
      live.add(event.task_id)
      peak = Math.max(peak,live.size)
    }else if(inactive.includes(state)){
      task.end = Date.parse(event.timestamp)
      live.delete(event.task_id)
    }
  }
  const stopped = settled(run.status) || paused(run.status)
  const groups = new Map()
  for(const task of tasks){
    if(stopped && !inactive.includes(task.state)) task.state='stopped'
    task.active = running.includes(task.state)
    if(!groups.has(task.agent)) groups.set(task.agent,[])
    groups.get(task.agent).push(task)
  }
  const agents = [...groups].map(([name,items])=>{
    const state = ['failed','retry','started','mapped','pending','stopped','skipped','empty','completed']
      .find(s=>items.some(t=>t.state===s))
    return {name,items,state}
  })
  return {tasks,agents,peak,active:tasks.filter(t=>t.active).length,
    done:tasks.filter(t=>['completed','empty'].includes(t.state)).length}
}

export function elapsed(ms){
  if(!Number.isFinite(ms))return '—'
  if(ms < 1000)return Math.max(0,ms)+' ms'
  if(ms < 60000)return (ms/1000).toFixed(1)+' s'
  return Math.floor(ms/60000)+'m '+Math.floor(ms%60000/1000)+'s'
}
