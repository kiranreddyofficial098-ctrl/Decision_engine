import React, {useState} from 'react'
import {Database, ChevronLeft, ChevronRight} from 'lucide-react'

const rupees = new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:0})
const money = new Set(['revenue','cost','profit','price'])
function cell(key,value){
  if(value == null) return '—'
  if(money.has(key)) return rupees.format(value)
  return value
}

export default function Results({task,table}){
  const [page,setPage]=useState(0)
  const [filter,setFilter]=useState('')
  const fields=[...new Set(table.rows.flatMap(r=>Object.keys(r)))]
  const rows=table.rows.filter(row=>Object.values(row).some(v=>String(v).toLowerCase().includes(filter.trim().toLowerCase())))
  const size=8
  const pages=Math.ceil(rows.length/size)
  const q=task.parameters
  const departmentFilters=Object.entries(q.filters ?? {}).map(([name,values]) =>
    name.replaceAll('_',' ') + ' = ' + values.join(', '))
  const filters=[...q.products,...q.categories,q.region,q.customer,q.supplier,...departmentFilters].filter(Boolean)
  return <section className="results">
    <div className="row"><Database size={16}/><strong>{task.capability.replace(/^get_/,'').replaceAll('_',' ')}</strong>
      <span>{table.rows.length} rows</span></div>
    <p>{table.scope}</p>
    {!!filters.length&&<p>Filters · {filters.join(' · ')}</p>}
    {table.truncated&&<p role="alert">Showing the first 600 rows. Narrow your request for more detail.</p>}
    {table.rows.length>size&&<input aria-label="Filter returned rows" placeholder="Filter returned rows…" value={filter}
      onChange={e=>{setFilter(e.target.value);setPage(0)}}/>}
    {rows.length?<div className="tablebox" tabIndex={0}>
      <table><thead><tr>{fields.map(f=><th key={f}>{f==='profit'?'Gross profit':f.replaceAll('_',' ')}</th>)}</tr></thead>
      <tbody>{rows.slice(page*size,(page+1)*size).map((r,i)=><tr key={i}>
        {fields.map(f=><td key={f}>{cell(f,r[f])}</td>)}</tr>)}</tbody></table>
    </div>:<p>No matching records.</p>}
    {pages>1&&<div className="pages"><button aria-label="Previous page" disabled={!page} onClick={()=>setPage(page-1)}><ChevronLeft size={15}/></button>
      {page+1} / {pages}<button aria-label="Next page" disabled={page+1>=pages} onClick={()=>setPage(page+1)}><ChevronRight size={15}/></button></div>}
  </section>
}
