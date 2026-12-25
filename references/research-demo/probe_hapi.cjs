/* Offline Hapi function probes. Node.js 24. An exact checkout is required.
   node probe_hapi.cjs <path-to-hapi> */
'use strict'
const crypto = require('node:crypto')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const {stripTypeScriptTypes} = require('node:module')
const meta = require('./probe_components.json')
const root = process.argv[2]
if (!root) throw new Error('Pass the Hapi checkout as the first argument.')
function piece(k, ...ranges) {
  const m = meta[k]
  const raw = fs.readFileSync(path.resolve(root, m.path))
  if (crypto.createHash('sha256').update(raw).digest('hex') !== m.sha256) throw new Error('Need the exact bytes of ' + m.path)
  const lines = raw.toString('utf8').split(/\r?\n/)
  return ranges.map(([a,b])=>lines.slice(a-1,b).join('\n')).join('\n')
}
const reviewed=[
  piece('agyVersion',[4,4],[52,90]),
  piece('systemPrompt',[13,45]),
  piece('messageService',[44,44],[92,105]),
  piece('sessionReceipts',[28,28],[62,64]),
  piece('sessionJobWake',[31,31]),
  'class Probe {',
  piece('messageService',[312,327],[1172,1198]),
  '}',
  piece('appServerPermissionAdapter',[58,92]),
].join('\n').replace(/^export /gm,'')
const js=stripTypeScriptTypes(reviewed,{mode:'strip'})
const api=vm.runInNewContext(js+'\n;({needsStreamJson,agyHapiMcpToolsFor,mapDecision,mapPermissionGrant,Probe,toDecryptedMessage})',Object.create(null),{timeout:1000})
const obs=[]
function probe(source, label, got, want) {
  if(JSON.stringify(got)!==JSON.stringify(want)) throw new Error(JSON.stringify({label,got,want}))
  obs.push({id:'H'+String(obs.length+1).padStart(2,'0'),source,case:label,observed:got})
}
async function main() {
 for(const [version,legacy] of [['unknown',true],['1.5.0-rc1',true],['1.5.0',false],['1.5.26',false]]) {
    const selection=await api.needsStreamJson(async()=>version)
    probe('agyVersion','模拟 CLI 版本 '+version+'，是否走流式回退',selection.streamJson,legacy)
 }
 for(const [version,want] of [[null,3],['1.5.26',3],['1.5.27-beta',3],['1.5.27',7],['1.5.27+build',7]]) {
    const tools=api.agyHapiMcpToolsFor(version)
    probe('systemPrompt','模拟 agentInfo '+version+'，工具数量和是否提供跨会话派工',[tools.length,tools.includes('spawn_peer')],[want,want===7])
 }
 probe('appServerPermissionAdapter','拒绝命令和终止回合的响应不同',['denied','abort'].map(v=>api.mapDecision(v).decision),['decline','cancel'])
 probe('appServerPermissionAdapter','单轮授权和会话授权的生效范围',['approved','approved_for_session'].map(v=>api.mapPermissionGrant({},v).scope),['turn','session'])
 probe('appServerPermissionAdapter','拒绝权限后返回空授权',api.mapPermissionGrant({network:true},'denied').permissions,{network:null,fileSystem:null})
 // Only the selection, state mapping and emission logic are original here.
 // The database and publisher are deterministic stand-ins. No session is opened.
 const rows=[
   {localId:'ordinary',invokedAt:null,deliveryState:'queued'},
   {localId:'ping-peer-001',invokedAt:null,deliveryState:'queued'},
   {localId:'hapi-job-wake:1',invokedAt:null,deliveryState:'queued'},
   {localId:'hapi-receipt:1',invokedAt:null,deliveryState:'queued'}
 ]
 const entries=[]
 const store={
   getImmediateQueuedLocalMessages:()=>rows.filter(r=>r.invokedAt===null),
   markMessagesInvoked:(_,ids,t,opt)=>rows.filter(r=>ids.includes(r.localId)).forEach(r=>Object.assign(r,{invokedAt:t,agentDelivered:opt.agentDelivered})),
   markMessagesSwept:(_,ids,t)=>rows.filter(r=>ids.includes(r.localId)).forEach(r=>r.sweptAt=t),
   getLocalMessageStates:(_,ids)=>rows.filter(r=>ids.includes(r.localId)),
 }
 const svc = new api.Probe()
 svc.store={messages:store}
 svc.publisher={emit:e=>entries.push(e)}
 svc.forgetScheduledMatureNotified=()=>{}
 const swept=svc.sweepImmediateQueuedOnSessionEnd('test',25)
 probe('messageService','会话关闭时普通即时消息会被补记，三种特殊消息除外',swept.localIds,['ordinary'])
 probe('messageService','执行端未收到的消息也可能发出 consumed 事件',[rows[0].agentDelivered,rows[0].sweptAt,entries[0].type],[false,25,'messages-consumed'])
 const q=svc.getQueuedState('test',['ordinary'])
 probe('messageService','补记时间的消息在队列查询中也显示 invoked',q.invokedLocalMessages,[{localId:'ordinary',invokedAt:25}])
 const view=api.toDecryptedMessage(rows[0])
 probe('messageService','普通消息投影不含独立送达标记',[view.invokedAt,'agentDelivered' in view],[25,false])
 rows.push({localId:'case',invokedAt:null,deliveryState:'dispatching'})
 const inflight=svc.getQueuedState('test',['case'])
 probe('messageService','派发中同时列入待确认集合',[inflight.dispatchingLocalIds,inflight.indeterminateLocalIds],[['case'],['case']])


 process.stdout.write(JSON.stringify(obs,null,2)+'\n')
}
main().catch(e=>{console.error(e);process.exitCode=1})

