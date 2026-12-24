import React,{useState} from 'react'

const money=new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'})

async function request(key,path='',decision){
  const res=await fetch('/api/reviews'+path,{
    headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},
    method:decision?'POST':'GET',body:decision?JSON.stringify({decision}):undefined
  })
  if(!res.ok)throw Error((await res.json()).detail||'Unable to retrieve reviews.')
  return res.json()
}

export function ReviewCard({item,onReview,busy}){
  const p=item.proposal
  return <section className="review">
    <strong>{p.product} · {p.product_id}</strong>
    <p>Proposed purchase from {p.supplier} · {p.lead_days} days lead time</p>
    <b>{p.quantity} units × {money.format(p.unit_cost)} = {money.format(p.total)}</b>
    <p>On hand {p.stock} · Incoming {p.incoming} · Maximum {p.maximum}</p>
    <p>Source · {p.source} · {item.status}</p>
    {item.order_id&&<p>Simulated order {item.order_id}</p>}
    {item.status==='stale'&&<p>Terms changed. Request a fresh proposal.</p>}
    {item.status==='pending'&&(onReview?<div className="row">
      <button disabled={busy} onClick={()=>onReview(p,'approve')}>Approve simulated order</button>
      <button disabled={busy} onClick={()=>onReview(p,'reject')}>Reject</button>
    </div>:<p>An Admin can approve or reject this in Reviews.</p>)}
    <details><summary>Audit history</summary>
      {item.audit.map(a=><p key={a.at+a.event}>{new Date(a.at).toLocaleString()} · {a.role} · {a.event}</p>)}
      <p>Proposal ID · {p.id}</p>
    </details>
  </section>
}

export default function Reviews(){
  const [open,setOpen]=useState(false), [key,setKey]=useState('')
  const [items,setItems]=useState(null), [busy,setBusy]=useState(false), [error,setError]=useState('')
  async function run(p,decision,history=false){
    setBusy(true);setError('')
    try{
      if(p){
        const result=await request(key,'/'+p.workflow_id+'/'+p.id,decision)
        setItems(old=>old.map(i=>i.proposal.id===p.id?result:i))
      }else setItems(await request(key,history?'?history=true':''))
    }catch(e){setError(e.message||'Check review status before retrying.')}
    finally{setBusy(false)}
  }
  function close(){setOpen(false);setKey('');setItems(null);setError('')}
  return <>
    <button onClick={()=>setOpen(true)}>Reviews</button>
    {open&&<div className="review-overlay"><section className="review-panel" role="dialog" aria-modal="true" aria-label="Admin reviews">
      <div className="row"><strong>Admin reviews</strong><button disabled={busy} onClick={close}>Close</button></div>
      <p>Only simulated purchase orders are created. No supplier is contacted and stock stays unchanged.</p>
      {items===null?<div className="row">
        <input type="password" aria-label="Admin key" placeholder="Admin key" autoComplete="off" value={key}
          onChange={e=>setKey(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!busy)run()}}/>
        <button disabled={!key||busy} onClick={()=>run()}>View pending</button>
      </div>:<div className="row"><button disabled={busy} onClick={()=>run()}>Refresh pending</button><button disabled={busy} onClick={()=>run(null,null,true)}>Recent history</button></div>}
      {busy&&<p>Checking review status…</p>}
      {error&&<p role="alert">{error}</p>}
      {items?.length===0&&<p>No pending proposals.</p>}
      {items?.map(i=><ReviewCard key={i.proposal.id} item={i} busy={busy} onReview={run}/>)}
    </section></div>}
  </>
}
