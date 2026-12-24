import React,{useState} from 'react'

const label = s=>s.replaceAll('_',' ')
const money = new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'})
function measure(key,value){
  if(key.endsWith('_inr'))return money.format(value)
  if(key.endsWith('_pct'))return value+'%'
  return typeof value==='number'?value.toLocaleString('en-IN'):value
}

export default function Insights({results,reviews=[]}){
  const [filter,setFilter]=useState('')
  const values=Object.values(results||{})
  const analysis=values.find(v=>v.findings)
  const decision=values.find(v=>v.recommendations)
  if(!analysis)return null
  const findings=analysis.findings.filter(f=>
    [f.subject,f.product_id,f.finding_id,f.kind,f.severity].join(' ').toLowerCase().includes(filter.toLowerCase()))
  return <>
    {decision&&<section className="results insights">
      <strong>Recommendations · {decision.recommendations.length}</strong>
      <p>{decision.basis} · {reviews.length?"See review outcomes above":"Advisory only"}</p>
      {decision.recommendations.map(r=><article key={r.product_id}>
        <b>{r.product} · {label(r.action)} {r.quantity&&('· '+r.quantity+' units')}</b>
        <p>{r.reason}</p>
        <div className="route">{r.priority} priority · {r.supporting_findings.join(', ')}
          {r.requires_approval&&' · '+(reviews.find(item=>item.proposal.product_id===r.product_id)?.status||'Approval required before ordering')}</div>
      </article>)}
      {decision.limitations.map(s=><p role="alert" key={s}>{s}</p>)}
    </section>}
    <section className="results insights">
      <strong>Findings · {analysis.findings.length}</strong>
      <p>Sales window · {analysis.period} · {analysis.methods.map(label).join(' · ')}</p>
      {!!analysis.limitations.length&&<details open><summary>Limitations</summary>
        {analysis.limitations.map(s=><p key={s}>{s}</p>)}</details>}
      {analysis.interpretations.map(i=><p key={i.finding_id}><b>AI interpretation · {i.finding_id}</b> {i.explanation}</p>)}
      {analysis.findings.length>5&&<input aria-label="Search findings" placeholder="Find product, priority or finding ID…"
        value={filter} onChange={e=>setFilter(e.target.value)}/>}
      {findings.map(f=><article key={f.finding_id}>
        <b>{f.finding_id} · {f.subject}</b>
        <div className="route">{f.kind} · {f.severity} · {f.sources.join(' + ')}</div>
        {f.calculation&&<p>{f.calculation}</p>}
        {f.report?.rows.length===1&&<dl>{Object.entries(f.report.rows[0]).map(([k,v])=><div key={k}>
          <dt>{label(k)}</dt><dd>{['revenue','price','profit','cost'].includes(k)?money.format(v):v}</dd>
        </div>)}</dl>}
        <dl>{Object.entries(f.evidence).map(([k,v])=><div key={k}>
          <dt>{label(k.replace(/_(inr|pct)$/,''))}</dt><dd>{measure(k,v)}</dd>
        </div>)}</dl>
      </article>)}
    </section>
  </>
}
