import React from 'react'
import {ReviewCard} from './Reviews'
import Insights from './Insights'
import Answer from './Answer'
import Results from './Results'
import {Activity, GitBranch} from 'lucide-react'
import useWorkflow from './useWorkflow'
import {label as text,paused,settled,statusLabel} from './monitor.mjs'

export default function Workflow({workflow,traceId,update,inspect,selected}){
  const {run,error,cancel,retry}=useWorkflow(workflow,update)
  const done=settled(run.status)||paused(run.status)
  return <div id={'run-'+workflow.workflow_id} className={'workflow '+(selected?'selected':'')}>
    <div className="row"><GitBranch size={17}/><strong>Workflow</strong>
      <span className={'phase '+run.status}>{statusLabel(run.status)}</span>
      <button className="inspect" onClick={inspect}><Activity size={14}/>Monitor</button></div>
    {!done&&!run.plan&&!error&&<p>{run.requires_approval?'Checking proposed purchase…':run.events?.at(-1)?.event==='dependency_planning'?'Connecting research tasks…':
      run.events?.at(-1)?.event==='plan_retry'?'Correcting an invalid model response…':'Planning agent is preparing the task sequence…'}</p>}
    {run.plan&&!done&&<p className="route">{run.plan.template
      ? 'Predefined workflow · '+run.plan.description
      : 'Dynamic workflow · Planned for this request'}</p>}
    {done&&<Answer run={run}/>}
    {run.reviews?.map(item=><ReviewCard key={item.proposal.id} item={item}/>)}
    {run.errors?.map(e=><p role="alert" key={e}>{e}</p>)}
    {run.status==='failed'&&traceId&&<p>Diagnostic reference <code>{traceId.slice(0,12)}</code></p>}
    {error?<p role="alert">{error}<button onClick={retry}>Reconnect</button></p>:
      !done&&<button onClick={cancel}>Cancel workflow</button>}
    {!!run.plan&&<details className="evidence" open={!done}>
    <summary>{done?'Evidence and source tables':'Live research results'}</summary>
    <Insights results={run.task_results} reviews={run.reviews}/>
    {run.plan?.tasks.map(t=>run.task_results?.[t.task_id]?.rows&&
      <details key={t.task_id} className="data-table"><summary>{t.task_id} · {text(t.capability.replace(/^get_/,''))} · {run.task_results[t.task_id].rows.length} rows</summary>
        <Results table={run.task_results[t.task_id]} task={t}/>
      </details>)}
    </details>}
  </div>
}
