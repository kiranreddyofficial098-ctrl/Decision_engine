import React,{useEffect,useState} from 'react'
import {ReviewCard} from './Reviews'
import Insights from './Insights'
import Results from './Results'
import {GitBranch, LoaderCircle, CheckCircle2, Circle, AlertCircle} from 'lucide-react'

const finished = ['completed','failed','waiting_for_approval','cancelled']
const text = value => value.replaceAll('_',' ')

export default function Workflow({workflow}){
  const [run,setRun]=useState(workflow)
  const [error,setError]=useState('')
  const [attempt,retry]=useState(0)
  const path='/api/workflows/'+workflow.workflow_id
  useEffect(()=>{
    let closed=false, socket, timer
    const receive=data=>{
      if(closed)return
      setRun(data)
      if(finished.includes(data.status)&&data.status!=='waiting_for_approval')closed=true
    }
    async function request(action){
      const r=await fetch(path+action,{method:action?'POST':'GET'})
      if(!r.ok) throw Error(r.status===404?'Workflow expired. Send a new request.':'Workflow service unavailable.')
      return r.json()
    }
    async function poll(){
      if(closed)return
      try{receive(await request('')); if(!closed)timer=setTimeout(poll,2500)}
      catch(e){if(!closed)setError(e.message)}
    }
    async function start(){
      setError('')
      try{
        receive(await request('/start'))
        if(closed)return
        socket=new WebSocket('ws://127.0.0.1:8000/workflows/'+workflow.workflow_id+'/events')
        socket.onmessage=e=>receive(JSON.parse(e.data))
        socket.onclose=poll
      }catch(e){if(!closed)setError(e.message)}
    }
    start()
    return ()=>{closed=true;clearTimeout(timer);socket?.close()}
  },[path,attempt])
  const done=finished.includes(run.status)
  async function cancel(){
    try{
      const r=await fetch(path+'/cancel',{method:'POST'})
      if(!r.ok)throw Error()
      setRun(await r.json())
    }catch{setError('Could not confirm cancellation.')}
  }
  return <div className="workflow" aria-live="polite">
    <div className="row"><GitBranch size={17}/><strong>Workflow</strong>
      <span className="phase">{text(run.status)}</span></div>
    {!done&&!run.plan&&!error&&<p>{run.requires_approval?'Checking proposed purchase…':run.events?.at(-1)?.event==='dependency_planning'?'Connecting research tasks…':
      run.events?.at(-1)?.event==='plan_retry'?'Correcting an invalid model response…':'Planning agent is preparing the task sequence…'}</p>}
    {run.plan&&<p className="route">{run.plan.template
      ? 'Predefined workflow · '+run.plan.description
      : 'Dynamic workflow · Planned for this request'}</p>}
    {run.final_response&&<p className="answer-summary">{run.final_response}</p>}
    {run.reviews?.map(item=><ReviewCard key={item.proposal.id} item={item}/>)}
    <Insights results={run.task_results}/>
    {run.plan?.tasks.map(t=>run.task_results?.[t.task_id]?.rows&&
      <Results key={t.task_id} table={run.task_results[t.task_id]} task={t}/>)}
    {run.plan?.tasks.map(t=>{
      const latest=run.events.filter(e=>e.task_id===t.task_id).at(-1)
      let state=latest?.event.slice(5)||'pending'
      if(done&&['started','pending','retry'].includes(state))state='stopped'
      const active=['started','mapped','retry'].includes(state)
      const Icon=active?LoaderCircle:state==='completed'?CheckCircle2:state==='failed'?AlertCircle:Circle
      return <div key={t.task_id} className={'task '+state}>
        <Icon size={17} className={active?'spin':''}/>
        <div><b>{t.task_id} · {text(t.agent)}</b><div>{t.instruction}</div>
        {t.parameters&&<div className="route">MongoDB · {run.plan.template ? text(t.capability) : t.selection+" tool selection"}</div>}
        {Object.entries(t.input_mapping||{}).map(([field,m])=>
          <div key={field} className="route">{m.source_task} · {text(m.source_field)} → {text(field)}</div>)}
        {!!t.depends_on.length&&<em>After {t.depends_on.join(' + ')}</em>}</div>
        <span>{active?'running':state==='empty'?'no matches':state}</span>
      </div>
    })}

    {run.errors?.map(e=><p role="alert" key={e}>{e}</p>)}
    {error?<p role="alert">{error}<button onClick={()=>retry(attempt+1)}>Reconnect</button></p>:
      !done&&<button onClick={cancel}>Cancel workflow</button>}
    {!!run.events?.length&&<details><summary>Event history · {run.events.length}</summary>
      {run.events.map((e,i)=><div key={i}>{new Date(e.timestamp).toLocaleTimeString()} · {e.task_id} {text(e.event)}</div>)}
    </details>}
  </div>
}
