const currency = new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:0})
const date = new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'})
export const periodLabel = period => (period||'').replace(/\b\d{4}-\d\d-\d\d\b/g,s=>date.format(new Date(s)))
const names = {
  units:'Units', units_sold:'Units sold', stock:'On hand', safety:'Safety stock', maximum:'Maximum stock',
  profit:'Gross profit', profit_inr:'Gross profit', gross_profit_inr:'Gross profit', revenue_inr:'Revenue',
  gross_margin_pct:'Gross margin', units_change_pct:'Sales change', lead_days:'Lead time (days)',
  lead_demand:'Demand during lead time', incoming_in_time:'Due in time', coverage_days:'Days of stock',
  reorder:'Reorder level', below_reorder_by:'Below reorder level by', shortfall:'Shortfall',
  group:'Group', expected:'Expected delivery', received:'Received on', price:'Selling price',
  first_units:'Starting units', last_units:'Ending units', order_id:'Order ID', product_id:'Product ID',
  get_incoming_stock:'Outstanding deliveries',get_purchase_orders:'Purchase orders',get_revenue:'Sales totals',
  get_stock_levels:'Current inventory',get_sales_history:'Product sales',get_supplier_details:'Suppliers',
  get_low_stock_products:'Low stock',get_overstocked_products:'Excess inventory',get_customer_orders:'Customer orders',
  get_category_sales:'Sales by category',get_regional_sales:'Sales by region',get_brand_sales:'Sales by brand'
}
export function title(key){
  return names[key]||key.replace(/^get_/,'').replaceAll('_',' ').replace(/^./,s=>s.toUpperCase())
}
export function show(key,value){
  if(value==null)return '—'
  if(key.endsWith('_inr')||['profit','revenue','cost','price','selling_price'].includes(key))return currency.format(value)
  if(key.endsWith('_pct'))return (value>0&&key==='units_change_pct'?'+':'')+value+'%'
  if(typeof value==='number')return value.toLocaleString('en-IN')
  return String(value)
}

export function answerData(results){
  const tables=Object.values(results||{})
  const analysis=tables.find(t=>t?.findings)
  const decision=tables.find(t=>t?.recommendations)
  const reports=[], products=new Map(), suppliers=new Map()
  for(const f of analysis?.findings||[]){
    if(f.report){
      reports.push(f.report)
      if(f.report.capability==='get_supplier_details'&&!f.report.ranking)
        for(const r of f.report.rows)if(r.product_id&&r.supplier)suppliers.set(r.product_id,r.supplier)
    }else if(f.product_id){
      const item=products.get(f.product_id)||{id:f.product_id,product:f.subject||f.product_id}
      if(f.subject&&f.kind==='inventory')item.product=f.subject
      if(f.kind==='sales'&&f.capability==='get_sales_history')item.sales=f.evidence
      if(f.kind==='inventory')item.stock=f.evidence
      item.values={...item.values,...f.evidence}
      products.set(f.product_id,item)
    }
  }
  const actions=decision?.recommendations||[]
  const byId=new Map(actions.map(a=>[a.product_id,a]))
  const stockRows=[]
  if(analysis?.methods.includes('replenishment')){
    for(const item of products.values()){
      const s=item.stock
      if(!s)continue
      const action=byId.get(item.id)
      let status='Check data'
      if(action)status=actionLabel(action)
      else if(s.shortfall>0||s.stockout_risk==='yes')status='Review supply'
      else if(s.shortfall===0){
        if(s.excess_units>0)status='Above maximum by '+s.excess_units
        else if(s.incoming_in_time>0&&s.stock<s.lead_demand+s.safety_stock)status='Covered by delivery'
        else status='No reorder needed'
      }
      stockRows.push({product:item.product,status,units_sold:item.sales?.units,stock:s.stock,
        incoming_in_time:s.incoming_in_time,lead_days:s.lead_days,lead_demand:s.lead_demand,
        safety_stock:s.safety_stock,coverage_days:s.coverage_days})
    }
  }
  const notes=[...new Set([...(analysis?.limitations||[]),...(decision?.limitations||[])])]
  return {analysis,decision,actions,stockRows,products,reports,suppliers,notes}
}

export function actionLabel(a){
  return a.action==='reorder_product'?`Reorder ${a.quantity} ${a.quantity===1?'unit':'units'}`:
    ({review_clearance:'Consider clearance',review_demand:'Review demand',
      check_supply:'Check incoming supply',review_margin:'Review gross margin'}[a.action]||title(a.action))
}

export function rankingRows(report, suppliers, products){
  const spec=report.ranking
  const group=report.group_fields?.length?report.group_fields:spec.per?[spec.per]:[]
  const key=({units_sold:'units',selling_price:'price',lead_time_days:'lead_days'})[spec.metric]||spec.metric
  return report.rows.map(r=>{
    const row=Object.fromEntries([...group,spec.entity].map(k=>[k,r[k]]))
    row[key==='units'?'units_sold':key]=r[key]
    if(spec.entity==='product'){
      if(suppliers.size)row.supplier=suppliers.get(r.product_id)
      const stock=products.get(r.product_id)?.stock
      if(stock)Object.assign(row,{stock:stock.stock,reorder:stock.reorder_level})
    }
    return row
  })
}
