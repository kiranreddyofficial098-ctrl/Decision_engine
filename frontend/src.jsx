import React, {useCallback, useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {ArrowUp, ArrowUpRight, ChartNoAxesCombined, Boxes, PackageSearch, ShoppingCart, Activity, Plus, Check, CircleDashed, LoaderCircle, MessageSquareText, Database, AlertCircle, X, ShieldCheck} from 'lucide-react'
import '@fontsource-variable/inter/index.css'
import './style.css'
import Monitor from './Monitor.jsx'
import './monitor.css'
import Workflow from './Workflow'
import Reviews from './Reviews'

const examples = [
  [ChartNoAxesCombined,'Sales trends','Which products saw declining sales over the last three months?'],
  [Boxes,'Stock levels','Which products are running low on stock?'],
  [PackageSearch,'Inventory risk','Find products with rising sales and low stock over the last 90 days.'],
  [ShoppingCart,'Replenishment','Recommend which products to reorder based on November sales.']
]
const labels = {needs_clarification:'Needs your input',understood:'Understood',unsupported:'Unsupported',unrelated:'Out of scope'}
function Mark(){
  return <svg width="34" height="34" viewBox="0 0 36 36" aria-hidden="true">
    <path fill="#4e4ae8" d="M2 31V5h8l16 17V5h8v26h-8L10 14v17z"/>
    <path fill="#9c92ff" d="M2 5h8v9l-8 8zM34 31h-8v-9l8-8z"/>
  </svg>
}
function Orb(){
  return <svg className="orb" viewBox="0 0 240 112" aria-hidden="true">
    <defs><linearGradient id="ink"><stop stopColor="#9995ff"/><stop offset=".47" stopColor="#4945ed"/><stop offset="1" stopColor="#a477ff"/></linearGradient></defs>
    {Array.from({length:32},(_,i)=><ellipse key={i} cx="120" cy="56" rx="51" ry="23" transform={'rotate('+i*5.625+' 120 56)'} stroke="url(#ink)" fill="none" opacity=".74"/>)}
  </svg>
}
function RequestDetails({req}){
  return <dl>{[
      ['Intent', req.intent],['Departments',req.departments.join(', ')],['Metrics',req.metrics.map(x=>x.replaceAll('_',' ')).join(', ')],
      ['Products',req.products.join(', ')],['Categories',req.categories.join(', ')],['Region',req.region],['Customer',req.customer],['Supplier',req.supplier],
      ...(req.filters||[]).map(f=>[f.name.replaceAll('_',' '),f.values.join(', ')]),
      ...(req.conditions||[]).map(c=>[c.metric.replaceAll('_',' '),
        ({gt:'>',gte:'>=',lt:'<',lte:'<=',eq:'='})[c.operator]+' '+
        (c.reference_metric?.replaceAll('_',' ')??(String(c.value)+(['sales_growth','gross_margin'].includes(c.metric)?'%':'')))]),
      ...(req.rankings||[]).map(r=>[r.entity+' ranking',(r.direction==='ascending'?'Lowest ':'Highest ')+r.limit+
        ' by '+r.metric.replaceAll('_',' ')+(r.within&&r.per?' in each selected '+r.per:r.within?' within '+r.within:r.per?' per '+r.per:'')]),
      ['Reporting period',req.start_date&&req.start_date+' – '+req.end_date]
    ].map(([key,value])=>value?<div key={key}><dt>{key}</dt><dd>{value}</dd></div>:null)}</dl>
}
function Panel({busy,error,result,close}){
  const req=result?.request
  const title=busy?'In progress':error?'Interrupted':labels[result?.status]||'Ready'
  const steps=['Receive request','Interpret objective','Check for clarification']
  return <aside>
    <div className="row"><Activity size={19}/> <strong>Request progress</strong><button className="mobile" aria-label="Close progress" onClick={close}><X/></button></div>
    <span className={'badge '+(error?'bad':'')}>{title}</span>
    <ol>{steps.map((name,i)=>{
      const done=!!result&&!busy&&!error || i===0&&(busy||error)
      const active=i===1&&busy
      const Icon=done?Check:active?LoaderCircle:CircleDashed
      return <li key={name} className={done||active?'lit':''}><Icon size={18} className={active?'spin':''}/>{name}</li>
    })}</ol>
    <hr/><h3>Request details</h3>
    {req&&!busy&&!error?<><RequestDetails req={req}/>
    {result.requires_approval&&<p className="row"><ShieldCheck/> Purchase orders require Admin review</p>}</>:<p>Departments, metrics and dates will appear here once your request is interpreted.</p>}
    <div className="note"><Database size={17}/> <div><strong>Business snapshot</strong><p>Dec 2025 – Nov 2026 · INR</p></div></div>
  </aside>
}
function App(){
  const [provider,setProvider]=useState(()=>{
    const saved=localStorage.getItem('nexora.provider')
    return ['groq','hybrid','ollama'].includes(saved)?saved:'ollama'
  })
  function switchProvider(event){
    const next=event.target.value
    localStorage.setItem('nexora.provider',next)
    setProvider(next)
    setError('')
  }
  const [messages,setMessages]=useState([]), [draft,setDraft]=useState(''), [busy,setBusy]=useState(false)
  const [error,setError]=useState(''), [online,setOnline]=useState(null), [panel,setPanel]=useState(false)
  const end=useRef(), input=useRef()
  const [runs,setRuns]=useState({}), [selected,setSelected]=useState(null)
  const aside=useRef()
  const [limit,setLimit]=useState(null)
  const [now,setNow]=useState(Date.now)
  const pause=useCallback((seconds,reason)=>{
    if(!(seconds>0))return
    const time=Date.now(), until=time+seconds*1000
    setNow(time)
    setLimit(old=>old && old.until>=until-1000?old:{until,reason})
  },[])
  useEffect(()=>{
    if(!limit)return
    const timer=setInterval(()=>{
      const time=Date.now()
      setNow(time)
      if(time>=limit.until)setLimit(null)
    },1000)
    return ()=>clearInterval(timer)
  },[limit])
  const remaining=provider!=='ollama'&&limit?Math.max(0,Math.ceil((limit.until-now)/1000)):0
  const result=messages.at(-1)?.result
  const sameChat=result?.provider===provider
  const target=messages.find(m=>m.result?.workflow?.workflow_id===selected)
  const update=useCallback(snapshot=>{
    const cooldown=snapshot.run.cooldown
    if(cooldown)pause(cooldown.seconds,cooldown.reason)
    setRuns(old=>({...old,[snapshot.run.workflow_id]:snapshot}))
  },[pause])
  useEffect(()=>{
    if(panel)aside.current.scrollTop=0
  },[panel,selected])
  function inspect(id){
    setSelected(id)
    if(window.matchMedia('(max-width:800px)').matches)setPanel(true)
    aside.current.scrollTop=0
  }
  useEffect(()=>{
    const close=e=>{if(e.key==='Escape')setPanel(false)}
    window.addEventListener('keydown',close)
    return ()=>window.removeEventListener('keydown',close)
  },[])
  useEffect(()=>{
    const ping=()=>fetch('/api/health').then(r=>r.json()).then(d=>setOnline(d.status==='healthy')).catch(()=>setOnline(false))
    ping(); const timer=setInterval(ping,30000); return ()=>clearInterval(timer)
  },[])
  useEffect(()=>{end.current?.scrollIntoView({block:'nearest'});if(!busy&&messages.length)input.current.focus()},[messages,busy,error])
  function reset(){setRuns({});setSelected(null);setPanel(false);setMessages([]);setDraft('');setError('');input.current.focus()}
  async function send(e){
    e.preventDefault()
    const message=draft.trim()
    if(!message||busy||remaining)return
    setSelected(null);aside.current.scrollTop=0
    setBusy(true); setError('');setDraft('')
    setMessages([...messages,{message}])
    try{
      const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({message,provider,conversation_id:sameChat?result.conversation_id:undefined}),signal:AbortSignal.timeout(provider==='ollama'?380000:60000)})
      const data=await r.json()
      const traceId=r.headers.get('X-Trace-ID')
      if(!r.ok){
        const detail=typeof data.detail==='string'?data.detail:'Could not interpret the request. Try again.'
        const reason=detail+(traceId?' Reference '+traceId.slice(0,12)+'.':'')
        if(r.status===429)pause(Number(r.headers.get('Retry-After'))||30,reason)
        else setError(reason)
        setDraft(message);setMessages(messages);return
      }
      setMessages([...messages,{message,result:{...data,traceId}}])
      setSelected(data.workflow?.workflow_id||null)
    }catch{setMessages(messages);setDraft(message);setError('No response. Check the backend on port 8000 and try again.')}
    finally{setBusy(false)}
  }
  return <>
    <header><Mark/><b>Nexora</b><span className="divider"/> <span className="subtitle">Business assistant</span>
      <span className="online"><i className={online?'ok':''}/>{online===null?'Checking':online?'API online':'API offline'}</span>
      <button className="mobile" onClick={()=>setPanel(true)} aria-label="Workflow monitor"><Activity size={19}/></button>
      <Reviews/>
      <button disabled={busy} onClick={reset}><Plus size={17}/>New chat</button>
    </header>
    <main><section>
      <div className="scroll" aria-live="polite">
      {!messages.length?<div className="welcome"><Orb/><h1>What would you like to explore?</h1>
      <p>Ask about sales or inventory and follow your agents as they work.</p>
      <div className="grid">{examples.map(([Icon,title,text])=><button key={title} onClick={()=>{setDraft(text);input.current.focus()}}>
        <span className="row"><Icon size={18}/>{title}<ArrowUpRight size={16}/></span>{text}</button>)}</div></div>:
      <article>{messages.map(({message,result:r},index)=><div key={index}><div className="bubble">{message}</div>
        <div className="answer"><Mark/><div><strong>Nexora</strong> <span className="source-name">{{ollama:'Qwen3 4B (local)',groq:'Groq',hybrid:'Hybrid · Groq + Ollama'}[r?.provider||provider]}</span>
        {!r?.workflow&&<p>{r?.message||'Interpreting your request…'}</p>}
        {r?.workflow&&r.request&&<details className="request-info"><summary>How I understood your request</summary>
          <p>{r.message}</p>
          <RequestDetails req={r.request}/>
          {r.traceId&&<p>Diagnostic reference <code>{r.traceId.slice(0,12)}</code></p>}</details>}
        {r?.requires_clarification&&<small><MessageSquareText size={14}/> Reply below to continue</small>}</div></div>
        {r?.workflow&&<Workflow key={r.workflow.workflow_id} workflow={r.workflow} traceId={r.traceId} update={update}
          selected={selected===r.workflow.workflow_id} inspect={()=>inspect(r.workflow.workflow_id)}/>}
      </div>)}<div ref={end}/></article>}
      </div>
      <footer>{error&&<p role="alert"><AlertCircle size={16}/> {error}</p>}
      {remaining>0&&<p className="cooldown" role="status">{limit.reason} Send again in {Math.floor(remaining/60)}m {remaining%60}s. You can keep editing.</p>}
      <div className="provider-picker">
        <label>Model
          <select aria-label="Model provider" value={provider} onChange={switchProvider} disabled={busy}>
            <option value="ollama">Ollama · Qwen3 4B</option>
            <option value="groq">Groq · Cloud</option>
            <option value="hybrid">Hybrid · Groq + Ollama</option>
          </select>
        </label>
        <span>{result&&!sameChat?'Next message starts a separate chat':provider==='ollama'?'Runs on this PC':provider==='hybrid'?'Groq interprets and plans · Ollama analyzes and recommends':'Sends messages to Groq'}</span>
      </div>
      <form onSubmit={send}><textarea aria-label="Message Nexora" ref={input} value={draft} maxLength={2000} disabled={busy}
        placeholder={sameChat&&result?.requires_clarification?'Reply to Nexora…':'Ask about sales or inventory…'}
        onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing)send(e)}}/>
        <button disabled={!draft.trim()||busy||remaining>0} aria-label="Send message">{busy?<LoaderCircle className="spin"/>:<ArrowUp/>}</button></form>
      <small>Simulation · Admin approval required for purchase orders</small></footer>
    </section>
    <div ref={aside} className={'side '+(panel?'open':'')}>
      {target?<Monitor key={selected} snapshot={runs[selected]} message={target.message}
        workflow={target.result.workflow} close={()=>setPanel(false)}/>:
        <Panel busy={busy} result={result} error={error} close={()=>setPanel(false)}/>}
    </div>
    </main></>
}
createRoot(document.getElementById('root')).render(<App/>)

