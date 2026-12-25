import React,{useState} from 'react'
import {actionLabel,answerData,periodLabel,rankingRows,show,title} from './answers.mjs'
import './answer.css'

function operationRows(report){
  const rank=report.ranking
  const metric={units_sold:'units',selling_price:'price',lead_time_days:'lead_days'}[rank?.metric]||rank?.metric
  return report.rows.map(row=>{
    const keys=new Set([...(report.group_fields||[]),rank?.entity,metric,'product','units','revenue','profit',...Object.keys(row)])
    return Object.fromEntries([...keys].filter(k=>k&&row[k]!=null&&!(k==='product_id'&&row.product)).map(k=>[k,row[k]]))
  })
}

function Grid({caption,rows,limit=10,scope}){
  const [expanded,setExpanded]=useState(false)
  const [search,setSearch]=useState('')
  const keys=[...new Set(rows.flatMap(r=>Object.keys(r).filter(k=>r[k]!=null)))]
  const visible=rows.filter(r=>Object.values(r).join(' ').toLowerCase().includes(search.trim().toLowerCase()))
  if(!rows.length)return <p>{caption} · No matching records</p>
  return <section className="answer-grid">
    <h4>{caption}</h4>
    {scope&&<p>{scope}</p>}
    {rows.length>limit&&<input type="search" aria-label={'Search '+caption} placeholder="Search results" value={search}
      onChange={e=>{setSearch(e.target.value);setExpanded(false)}}/>}
    {visible.length?<div className="tablebox" tabIndex={0} role="region" aria-label={caption}>
      <table><thead><tr>{keys.map(k=><th scope="col" key={k}>{title(k)}</th>)}</tr></thead>
        <tbody>{visible.slice(0,expanded?visible.length:limit).map((r,i)=><tr key={i}>
          {keys.map(k=><td key={k}>{show(k,r[k])}</td>)}</tr>)}</tbody></table>
    </div>:<p>No rows match your search.</p>}
    {visible.length>limit&&<button type="button" onClick={()=>setExpanded(!expanded)} aria-expanded={expanded}>
      {expanded?'Show fewer':`Show all ${visible.length} rows`}</button>}
  </section>
}

function Action({action,item,review}){
  const s=item?.stock
  const order=action.action==='reorder_product'
  const explain=order&&s&&[s.lead_demand,s.safety_stock,s.stock,s.incoming_in_time].every(Number.isFinite)
    &&s.lead_demand+s.safety_stock-s.stock-s.incoming_in_time===action.quantity
  return <div className="answer-action">
    <h4>{action.product} · {actionLabel(action)}</h4>
    {order&&<p><strong>{({
      pending:'Awaiting admin review. No order has been placed.',
      rejected:'Rejected. No order was created.',
      stale:'The proposal has changed. Request a new calculation.',
      executed:'Approved in simulation. No live purchase was made.'
    })[review?.status]||'Recommendation only. No order has been placed.'}</strong></p>}
    {explain?<details open>
      <summary>How we calculated the quantity</summary>
      <p>{item.sales?.units!=null&&s.sample_days!=null&&<>Sold {item.sales.units} units in {s.sample_days} days. </>}
        Expected demand over the supplier’s {s.lead_days}-day lead time is {s.lead_demand} units.</p>
      <p className="formula">{s.lead_demand} expected + {s.safety_stock} safety stock − {s.stock} on hand − {s.incoming_in_time} due in time = <strong>{action.quantity} units</strong></p>
      {s.stockout_risk==='yes'&&<p className="answer-warning">{s.coverage_days!=null?`Current stock covers about ${s.coverage_days} days. `:''}Stock may run out before delivery. Check expedited supply.</p>}
    </details>:<p>{action.reason}</p>}
  </div>
}

const columns=['product','category','region','supplier','customer','order_id','status','date','expected','month',
  'units','revenue','profit','gross_margin_pct','units_change_pct','stock','safety_stock','reorder_level','maximum','excess_units']
function prioritize(row){
  return Object.fromEntries([...new Set([...columns,...Object.keys(row)])].filter(k=>row[k]!=null).map(k=>[k,row[k]]))
}

function StockContext({rows}){
  const covered=rows.filter(r=>r.status==='Covered by delivery')
  const excess=rows.filter(r=>r.status.startsWith('Above maximum'))
  const stable=rows.filter(r=>r.status==='No reorder needed').length
  return <div className="stock-context">
    {covered.slice(0,2).map(r=><p key={r.product}><strong>{r.product}</strong> has {r.stock} on hand and {r.incoming_in_time} due in time. The incoming delivery covers the gap.</p>)}
    {excess.slice(0,2).map(r=><p key={r.product}><strong>{r.product}</strong> is {r.status.toLowerCase().replace('maximum','the stock limit')} units. Hold off on further purchases.</p>)}
    {stable>0&&<p>{stable} {stable===1?'product needs':'products need'} no new order based on stock already on hand.</p>}
  </div>
}

export default function Answer({run}){
  const {analysis,decision,actions,stockRows,products,reports,suppliers,notes}=answerData(run.task_results)
  if(!analysis||!['completed','waiting_for_approval'].includes(run.status))
    return run.final_response?<p className="answer-summary">{run.final_response}</p>:null
  const ranked=reports.filter(t=>t.ranking)
  const period=periodLabel(analysis.period)
  const hasSales=analysis.findings.some(f=>f.kind==='sales'||f.kind==='comparison'||f.report?.rows.some(r=>r.revenue!=null))
  const productRows=[...products.values()].map(p=>prioritize({product:p.product,...p.values}))
  const heading=decision?(actions.length===1?'Recommended action':actions.length?`${actions.length} recommended actions`:'No action proposed'):
    reports.length===1&&reports[0].catalogue_view?(reports[0].catalogue_view==='categories'?'Product categories':'Products by category'):
    ranked.length?'Ranked results':productRows.length?`${productRows.length} ${productRows.length===1?'product':'products'} found`:
      reports.length===1?title(reports[0].capability):reports.length?'Report results':analysis.findings.length?'Analysis':'No matching results'
  const needsSummary=!decision&&(!reports.length&&!productRows.length||reports.some(t=>t.extremes?.length)||
    (reports.length>0&&!ranked.length&&run.final_response?.length<360)||
    analysis.findings.some(f=>!f.product_id&&!f.report))
  const subjects=new Map(analysis.findings.map(f=>[f.finding_id,f.subject]))
  const explanations=(analysis.interpretations||[]).filter(i=>subjects.has(i.finding_id)
    &&(!needsSummary||!run.final_response?.includes(i.explanation)))
  const calculated=analysis.findings.filter(f=>f.calculation)
    .sort((a,b)=>Number(b.severity==='high')-Number(a.severity==='high'))
  const status=analysis.interpretation_status
  return <section className="brief" aria-label="Business answer">
    <div className="brief-head"><h3>{heading}</h3>
      {hasSales&&period&&<span>Sales · {period}</span>}</div>
    {actions.map(a=><Action key={a.product_id} action={a} item={products.get(a.product_id)}
      review={run.reviews?.find(r=>r.proposal.product_id===a.product_id)}/>)}
    {decision&&!actions.length&&!notes.length&&<p>No products met the criteria for a recommendation.</p>}
    {notes.map(n=><p className="answer-warning" key={n}>{n}</p>)}
    {needsSummary&&<p className="answer-summary">{run.final_response}</p>}
    {calculated.length>0&&<details className="calculations" open={calculated.length<=2&&!actions.length}>
      <summary>Calculated explanations · {calculated.length}</summary>
      {calculated.map(f=><p key={f.finding_id}><strong>{f.subject}</strong> — {f.calculation}</p>)}
    </details>}
    {explanations.length>0&&<div className="interpretation">
      <h4>AI interpretation</h4>
      {explanations.map(i=><p key={i.finding_id}><strong>{subjects.get(i.finding_id)}</strong> — {i.explanation}</p>)}
    </div>}
    {status==='partial'&&<p>Some AI comments were omitted because they did not pass the evidence checks.</p>}
    {status==='unavailable'&&<p>Showing calculated results only. No verified AI commentary was available.</p>}
    {stockRows.length>0&&<>
      {decision&&<StockContext rows={stockRows}/>}
      <Grid caption={`Stock review · ${stockRows.length} ${stockRows.length===1?'product':'products'}`} rows={stockRows}/>
      <p>Stock is company-wide. Only confirmed deliveries due within each supplier’s lead time count towards replenishment.</p>
    </>}
    {reports.map((t,i)=>{
      const rank=t.ranking
      if(!rank&&t.capability==='get_supplier_details'&&ranked.some(r=>r.ranking.entity==='product'))return null
      const caption=rank?`${rank.direction==='ascending'?'Lowest':'Top'} ${rank.limit} · ${title(rank.entity)} by ${title(rank.metric).toLowerCase()}${rank.per?' per '+rank.per:''}`:
        reports.length===1?`${t.rows.length} ${t.rows.length===1?'record':'records'}`:title(t.capability)
      if(t.catalogue_view==='products'){
        const groups=new Map()
        for(const row of t.rows){
          if(!groups.has(row.category))groups.set(row.category,[])
          groups.get(row.category).push({product:row.product,brand:row.brand})
        }
        return [...groups].map(([category,items])=><Grid key={category} caption={category+' · '+items.length} rows={items}/>)
      }
      if(t.operation_step)return <Grid key={i} caption={t.scope} rows={operationRows(t)}/>
      const rows=rank?rankingRows(t,suppliers,products):t.rows.map(({product_id,...r})=>prioritize(r.product?r:{...r,product_id}))
      return <Grid key={i} caption={caption} rows={rows} scope={!rank?t.scope:null} limit={rank?.per?20:10}/>
    })}
    {!stockRows.length&&productRows.length>0&&<Grid caption="Product details" rows={productRows}/>}
    {!needsSummary&&run.final_response&&<details><summary>Full response</summary><p>{run.final_response}</p></details>}
  </section>
}
