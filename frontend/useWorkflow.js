import {useEffect,useState} from 'react'
import {settled,paused} from './monitor.mjs'

export default function useWorkflow(workflow,update){
  const [run,setRun]=useState(workflow)
  const [error,setError]=useState('')
  const [mode,setMode]=useState('Connecting')
  const [attempt,setAttempt]=useState(0)
  const path='/api/workflows/'+workflow.workflow_id

  useEffect(()=>{update({run,error,mode})},[run,error,mode,update])
  useEffect(()=>{
    let closed=false,socket,timer,watchdog
    const stop=()=>{
      closed=true
      clearTimeout(timer)
      clearTimeout(watchdog)
      socket?.close()
    }
    function receive(data){
      if(closed)return
      setError('')
      setRun(previous=>(previous.events?.length||0)>(data.events?.length||0)?previous:data)
      if(settled(data.status)){
        setMode('Finished')
        stop()
      }
    }
    async function fetchSnapshot(start=false){
      const res=await fetch(path+(start?'/start':''),{
        method:start?'POST':'GET',signal:AbortSignal.timeout(12000),cache:'no-store'
      })
      if(!res.ok) throw Error(res.status===404?'Workflow expired. Send a new request.':'Workflow service unavailable.')
      return res.json()
    }
    async function poll(){
      if(closed)return
      setMode('Polling')
      try{
        const data=await fetchSnapshot()
        receive(data)
        if(!closed)timer=setTimeout(poll,paused(data.status)?2500:1000)
      }catch(e){if(!closed)setError(e.message)}
    }
    function watch(){
      clearTimeout(watchdog)
      watchdog=setTimeout(()=>socket?.close(),35000)
    }
    async function start(){
      setError('')
      setMode('Connecting')
      try{
        const data=await fetchSnapshot(true)
        receive(data)
        if(closed)return
        if(paused(data.status))return poll()
      }catch(e){if(!closed)setError(e.message);return}
      const url=new URL(path+'/events',window.location.href)
      url.protocol=url.protocol==='https:'?'wss:':'ws:'
      try{socket=new WebSocket(url)}catch{return poll()}
      socket.onopen=()=>{if(!closed){setMode('Live');watch()}}
      socket.onmessage=e=>{
        if(closed)return
        watch()
        try{receive(JSON.parse(e.data))}catch{socket.close()}
      }
      socket.onclose=()=>{clearTimeout(watchdog);poll()}
      watchdog=setTimeout(()=>socket.close(),6000)
    }
    start()
    return stop
  },[path,attempt])

  async function cancel(){
    try{
      const r=await fetch(path+'/cancel',{method:'POST',signal:AbortSignal.timeout(12000)})
      if(!r.ok)throw Error()
      const data=await r.json()
      setRun(previous=>(previous.events?.length||0)>(data.events?.length||0)?previous:data)
    }catch{setError('Could not confirm cancellation. Reconnect to check its status.')}
  }
  return {run,error,cancel,retry:()=>setAttempt(n=>n+1)}
}
