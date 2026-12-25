import React,{useState} from 'react'
import {Activity,AlertCircle,CheckCircle2,CircleDashed,LoaderCircle,ShieldCheck,X,ArrowUpRight,GitFork} from 'lucide-react'
import {summarize,elapsed,label,statusLabel,paused,settled} from './monitor.mjs'

function Status({state}){
  const Icon=['started','retry','mapped','running','planning'].includes(state)?LoaderCircle:
    state==='completed'?CheckCircle2:state==='failed'?AlertCircle:paused(state)?ShieldCheck:CircleDashed
  return <span className={'status '+state}><Icon size={14} className={Icon===LoaderCircle?'spin':''}/>{statusLabel(state)}</span>
}

function Task({task:t,run}){
  const result=run.task_results?.[t.task_id]
  const count=result?.rows?.length
  return <details className={'trace '+t.state}>
    <summary><span className="tid">{t.task_id}</span>
      <span>{label(t.capability.replace(/^get_/,''))}</span><Status state={t.state}/></summary>
    <p>{t.instruction}</p>
    <p>{t.depends_on.length?'After '+t.depends_on.join(' + '):'Independent read'} · {t.selection}
      {t.end!=null && t.start!=null && ' · '+elapsed(t.end-t.start)}</p>
    {Object.entries(t.input_mapping||{}).map(([field,m])=>
      <p key={field}>{m.source_task} · {label(m.source_field)} → {label(field)}</p>)}
    {count!=null&&<p>{count} records returned{result.truncated?' (limited)':''}</p>}
  </details>
}

function Timeline({events}){
  const start=Date.parse(events[0]?.timestamp)
  return <div className="timeline">{events.map((e,i)=>
    <div key={i}><time title={new Date(e.timestamp).toLocaleString()}>+{elapsed(Date.parse(e.timestamp)-start)}</time>
      <span>{e.task_id&&<strong>{e.task_id} · </strong>}{label(e.event)}</span></div>)}</div>
}

export default function Monitor({snapshot,workflow,close,message}){
  const [tab,setTab]=useState('Agents')
  const {run=workflow,error,mode='Connecting'}=snapshot||{}
  const {agents,tasks,peak,active,done}=summarize(run)
  const events=run.events||[]
  const waiting=paused(run.status)
  const pending=run.reviews?.filter(item=>item.status==='pending')||[]
  const jump=()=>{
    close()
    document.getElementById('run-'+workflow.workflow_id)?.scrollIntoView({block:'start'})
  }
  const last=events.at(-1)?.event
  return <aside className="monitor" aria-label="Workflow monitor">
    <div className="row"><Activity size={19}/><strong>Workflow monitor</strong>
      <button className="mobile" aria-label="Close monitor" onClick={close}><X size={18}/></button></div>
    <button className="jump" onClick={jump} title={message}><span>{message}</span><ArrowUpRight size={15}/></button>
    <div className="overview">
      <div className="between" role="status"><Status state={run.status}/>
        <span>{error?'Disconnected':settled(run.status)?elapsed(Date.parse(events.at(-1)?.timestamp)-Date.parse(events[0]?.timestamp)):mode}</span></div>
      {tasks.length>0&&<>
        <div className="segments" aria-label={done+' of '+tasks.length+' tasks complete'}>
          {tasks.map(t=><div key={t.task_id} className={t.state} title={t.task_id+' · '+statusLabel(t.state)}/>)}
        </div>
        <div className="between"><span>{done} of {tasks.length} tasks complete</span>
          <span>{active} running</span></div>
        <div className="parallel"><GitFork size={14}/>{active>1?active+' tasks running in parallel':peak>1?'Peak overlap · '+peak+' tasks':agents.length+' agents'}</div>
      </>}
      {run.plan&&<p>{run.plan.template?'Template · '+label(run.plan.template):'Dynamic plan'}</p>}
      {!tasks.length&&!waiting&&!settled(run.status)&&<p>{run.requires_approval?'Checking purchase details…':
        last==='plan_retry'?'Correcting a model response…':last==='dependency_planning'?'Connecting tasks…':'Preparing the workflow…'}</p>}
    </div>
    {error&&<p role="alert">{error} <button onClick={jump}>Go to reconnect</button></p>}
    {run.errors?.map((e,i)=><p key={i} role="alert">{e}</p>)}
    {waiting&&<div className="pause"><strong>{pending.length} pending Admin {pending.length===1?'review':'reviews'}</strong>
      {pending.map(({proposal:p})=><p key={p.id}>{p.product} × {p.quantity} · {p.supplier}</p>)}
      <p>Open Reviews in the header to approve or reject.</p></div>}
    {run.status==='cancelled'&&<p>Workflow cancelled. No further tasks will start.</p>}
    {!!run.plan?.operations?.length&&<div className="agent"><strong>Calculation order</strong>
      {run.plan.operations.map((op,i)=>{
        const latest=events.filter(e=>e.task_id==='O'+(i+1)).at(-1)
        return <p key={i}>{i+1}. {label(op.kind)}{op.index?' #'+op.index:''} · {op.source?'from step '+op.source:'from source data'}
          {op.groups.length?' · by '+op.groups.join(' / '):''} · {latest?label(latest.event.replace('operation_','')):'queued'}</p>
      })}</div>}
    {run.final_response&&run.status!=='failed'&&<div className="outcome"><strong>{waiting?'Awaiting review':'Outcome'}</strong><p>{run.final_response}</p></div>}
    {!!events.length&&<>
      <div className="switcher">{['Agents','Activity'].map(name=>
        <button key={name} aria-pressed={tab===name} onClick={()=>setTab(name)}>{name} · {name==='Agents'?agents.length:events.length}</button>)}</div>
      {tab==='Agents'?agents.map(a=><div className="agent" key={a.name}>
        <div className="between"><strong>{label(a.name)}</strong><Status state={a.state}/></div>
        {a.items.map(t=><Task key={t.task_id} task={t} run={run}/>)}
      </div>):<Timeline events={events}/>}
      {tab==='Agents'&&!agents.length&&<p>No agent tasks in this plan. Open Activity for workflow events.</p>}
    </>}
    <button className="return" onClick={jump}>View in conversation <ArrowUpRight size={15}/></button>
  </aside>
}
