import test from 'node:test'
import assert from 'node:assert/strict'
import {answerData,periodLabel,rankingRows,show} from './answers.mjs'
import React from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'

const stock=(id,evidence)=>({kind:'inventory',product_id:id,subject:id,evidence})
const results=findings=>({T1:{findings,methods:['replenishment'],limitations:[]}})

test('product IDs connect sales, recommendations and inventory regardless of task order',()=>{
  const data=answerData({...results([
    stock('B',{stock:4,lead_demand:2,safety_stock:3,incoming_in_time:25,shortfall:0}),
    {kind:'sales',capability:'get_sales_history',product_id:'A',evidence:{units:36}},
    stock('A',{stock:2,shortfall:13,stockout_risk:'yes'}),
    stock('C',{stock:80,shortfall:0,excess_units:30}),
    stock('D',{stock:12,shortfall:0})
  ]),T2:{recommendations:[{product_id:'A',quantity:13,action:'reorder_product'}]}})
  assert.deepEqual(data.stockRows.map(r=>r.status),['Covered by delivery','Reorder 13 units','Above maximum by 30','No reorder needed'])
  assert.equal(data.stockRows.find(r=>r.product==='A').units_sold,36)
})

test('missing evidence, stockout risk and withheld recommendations never imply sufficient supply',()=>{
  const data=answerData(results([stock('A',{stock:4}),stock('B',{stockout_risk:'yes',shortfall:0}),stock('C',{shortfall:10})]))
  assert.deepEqual(data.stockRows.map(r=>r.status),['Check data','Review supply','Review supply'])
  assert.deepEqual(answerData({}).stockRows,[])
})

test('repeated regional products retain their own revenue and share the correct supplier',()=>{
  const rows=rankingRows({ranking:{entity:'product',metric:'revenue',per:'category'},group_fields:['region','category'],
    rows:['East','West'].map((region,i)=>({region,category:'Audio',product:'Headphones',product_id:'a',revenue:i*100}))},
    new Map([['a','Supplier A']]),new Map())
  assert.deepEqual(rows.map(r=>[r.region,r.category,r.revenue,r.supplier]),[['East','Audio',0,'Supplier A'],['West','Audio',100,'Supplier A']])
})

test('display uses Indian currency, readable snapshot dates and explicit percentages',()=>{
  assert.equal(show('revenue_inr',1299948),'₹12,99,948')
  assert.equal(show('units_change_pct',-50),'-50%')
  assert.equal(show('stock',0),'0')
  assert.equal(show('stock',null),'—')
  assert.equal(periodLabel('2026-10-17 to 2026-11-30'),'17 Oct 2026 to 30 Nov 2026')
})

test('answer renders calculations, approval outcomes, empty results and ordinary reports',async()=>{
  const server=await createServer({configFile:false,server:{middlewareMode:true,hmr:false,watch:null},optimizeDeps:{noDiscovery:true}})
  try{
    const Answer=(await server.ssrLoadModule('/Answer.jsx')).default
    const render=(task_results,status='completed',reviews=[])=>renderToStaticMarkup(
      React.createElement(Answer,{run:{task_results,status,reviews,final_response:'Original response'}}))
    const data=results([stock('A',{stock:2,shortfall:13,lead_days:14,lead_demand:12,
      safety_stock:3,incoming_in_time:0,coverage_days:2.5,stockout_risk:'yes'})])
    data.T2={recommendations:[{product_id:'A',product:'Phone',action:'reorder_product',quantity:13}]}
    const review=status=>[{proposal:{product_id:'A'},status}]
    const pending=render(data,'waiting_for_approval',review('pending'))
    assert.match(pending,/12 expected.*3 safety stock.*2 on hand.*13 units/)
    assert.match(pending,/2.5 days/)
    assert.match(pending,/Awaiting admin review/)
    assert.match(render(data,'completed',review('executed')),/Approved in simulation/)
    assert.match(render(data,'completed',review('rejected')),/No order was created/)
    assert.match(render(results([])),/No matching results/)
    const catalogue=(catalogue_view,rows)=>render(results([{report:{
      capability:'get_product_details',catalogue_view,rows
    }}]))
    assert.match(catalogue('categories',[{category:'Audio'}]),/Product categories.*Audio/)
    assert.match(catalogue('products',[{category:'Audio',product:'Speaker',brand:'JBL'},
      {category:'Laptops',product:'Notebook',brand:'Dell'}]),/Products by category.*Audio.*Speaker.*Laptops.*Notebook/)
    const explained=results([{...stock('Redmi',{stock:4}),finding_id:'F1',calculation:'The target is covered.'}])
    explained.T1.interpretation_status='partial'
    explained.T1.interpretations=[{finding_id:'F1',explanation:'Incoming stock may cover demand.'}]
    const brief=render(explained)
    assert.match(brief,/AI interpretation.*Redmi.*Incoming stock may cover demand/)
    assert.match(brief,/Calculated explanations.*The target is covered/)
    assert.match(brief,/Some AI comments were omitted/)
    assert.ok(brief.indexOf('AI interpretation')<brief.indexOf('Full response'))
    explained.T1.interpretations=[]
    explained.T1.interpretation_status='unavailable'
    assert.match(render(explained),/The target is covered.*Showing calculated results only.*Stock review/)
    assert.match(render(results([{report:{rows:[{category:'Audio',profit:23500}],capability:'get_category_sales'}}])),/₹23,500/)
    assert.match(render({},'failed'),/Original response/)
    const branches=render(results(['Revenue leaders','Lowest volume'].map((scope,i)=>({report:{
      scope,operation_step:i+1,group_fields:['region'],ranking:{entity:'product',metric:i?'units_sold':'revenue'},
      rows:[{product_id:'hidden-id',product:'Phone',region:'West',units:6,revenue:4000}]
    }}))))
    assert.match(branches,/Revenue leaders.*Region.*Product.*Revenue.*Lowest volume.*Region.*Product.*Units/)
    assert.doesNotMatch(branches,/hidden-id/)
  }finally{await server.close()}
})
