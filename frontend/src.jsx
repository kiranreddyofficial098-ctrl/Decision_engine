import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {ArrowUp, ArrowUpRight, ChartNoAxesCombined, Boxes, PackageSearch, ShoppingCart, Activity, Plus, Check, CircleDashed, LoaderCircle, MessageSquareText, Database, AlertCircle, X, ShieldCheck} from 'lucide-react'
import '@fontsource-variable/inter/index.css'
import './style.css'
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
    {req&&!busy&&!error?<><dl>{[
      ['Intent', req.intent],['Departments',req.departments.join(', ')],['Metrics',req.metrics.map(x=>x.replaceAll('_',' ')).join(', ')],
      ['Products',req.products.join(', ')],['Categories',req.categories.join(', ')],['Reporting period',req.start_date&&req.start_date+' – '+req.end_date]
    ].map(([key,value])=>value?<div key={key}><dt>{key}</dt><dd>{value}</dd></div>:null)}</dl>
    {result.requires_approval&&<p className="row"><ShieldCheck/> Purchase orders require Admin review</p>}</>:<p>Departments, metrics and dates will appear here once your request is interpreted.</p>}
    <div className="note"><Database size={17}/> <div><strong>Business snapshot</strong><p>Dec 2025 – Nov 2026 · INR</p></div></div>
  </aside>
}
function App(){
  const [messages,setMessages]=useState([]), [draft,setDraft]=useState(''), [busy,setBusy]=useState(false)
  const [error,setError]=useState(''), [online,setOnline]=useState(null), [panel,setPanel]=useState(false)
  const end=useRef(), input=useRef()
  const result=messages.at(-1)?.result
  useEffect(()=>{
    const ping=()=>fetch('/api/health').then(r=>r.json()).then(d=>setOnline(d.status==='healthy')).catch(()=>setOnline(false))
    ping(); const timer=setInterval(ping,30000); return ()=>clearInterval(timer)
  },[])
  useEffect(()=>{end.current?.scrollIntoView({block:'nearest'});if(!busy&&messages.length)input.current.focus()},[messages,busy,error])
  function reset(){setMessages([]);setDraft('');setError('');input.current.focus()}
  async function send(e){
    e.preventDefault()
    const message=draft.trim()
    if(!message||busy)return
    setBusy(true); setError('');setDraft('')
    setMessages([...messages,{message}])
    try{
      const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({message,conversation_id:result?.conversation_id}),signal:AbortSignal.timeout(45000)})
      const data=await r.json()
      if(!r.ok){
        setError(typeof data.detail==='string'?data.detail:'Could not interpret the request. Try again.')
        setDraft(message);setMessages(messages);return
      }
      setMessages([...messages,{message,result:data}])
    }catch{setMessages(messages);setDraft(message);setError('No response. Check the backend on port 8000 and try again.')}
    finally{setBusy(false)}
  }
  return <>
    <header><Mark/><b>Nexora</b><span className="divider"/> <span className="subtitle">Business assistant</span>
      <span className="online"><i className={online?'ok':''}/>{online===null?'Checking':online?'API online':'API offline'}</span>
      <button className="mobile" onClick={()=>setPanel(true)} aria-label="Request progress"><Activity size={19}/></button>
      <Reviews/>
      <button disabled={busy} onClick={reset}><Plus size={17}/>New chat</button>
    </header>
    <main><section>
      <div className="scroll" aria-live="polite">
      {!messages.length?<div className="welcome"><Orb/><h1>What would you like to explore?</h1>
      <p>Describe a sales or inventory question. I’ll help define the request.</p>
      <div className="grid">{examples.map(([Icon,title,text])=><button key={title} onClick={()=>{setDraft(text);input.current.focus()}}>
        <span className="row"><Icon size={18}/>{title}<ArrowUpRight size={16}/></span>{text}</button>)}</div></div>:
      <article>{messages.map(({message,result:r},index)=><div key={index}><div className="bubble">{message}</div>
        <div className="answer"><Mark/><div><strong>Nexora</strong>
        <p>{r?.message||'Interpreting your request…'}</p>
        {r?.requires_clarification&&<small><MessageSquareText size={14}/> Reply below to continue</small>}</div></div>
        {r?.workflow&&<Workflow key={r.workflow.workflow_id} workflow={r.workflow}/>}
      </div>)}<div ref={end}/></article>}
      </div>
      <footer>{error&&<p role="alert"><AlertCircle size={16}/> {error} Start a new chat to reset context.</p>}
      <form onSubmit={send}><textarea aria-label="Message Nexora" ref={input} value={draft} maxLength={2000} disabled={busy}
        placeholder={result?.requires_clarification?'Reply to Nexora…':'Ask about sales or inventory…'}
        onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing)send(e)}}/>
        <button disabled={!draft.trim()||busy} aria-label="Send message">{busy?<LoaderCircle className="spin"/>:<ArrowUp/>}</button></form>
      <small>Simulation · Admin approval required for purchase orders</small></footer>
    </section>
    <div className={'side '+(panel?'open':'')}><Panel busy={busy} result={result} error={error} close={()=>setPanel(false)}/></div>
    </main></>
}
createRoot(document.getElementById('root')).render(<App/>)

