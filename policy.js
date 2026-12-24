// Shared pure policy, embedded verbatim in start.html. No I/O or authorization.
const OWNER_ESCALATION_REASONS=new Set(['GOAL_CHANGE','AUTHORIZATION_REQUIRED','IRREVERSIBLE_RISK','MISSING_EXTERNAL_FACT','BUDGET_OR_RESOURCE_CHANGE','SAFETY_CONFLICT']);
function supervisorDisposition(e){
 if(e.disposition===undefined)return null; // legacy evidence: ownership not observed
 if(!['EXECUTE','ESCALATE_OWNER','HOLD','DONE'].includes(e.disposition))throw Error('监督处置类型无效');
 if(e.disposition==='ESCALATE_OWNER')
  return OWNER_ESCALATION_REASONS.has(e.escalationReason)?'ESCALATE_OWNER':'OWNERSHIP_FAILURE';
 return e.disposition;
}
function assess(binding, log, now=Date.now()) {
 const {seal,sid,mid}=binding;
 const check=(v,msg)=>{if(!v)throw Error(msg)};
 const text=v=>typeof v==='string'&&v.trim().length>0;
 const uuid=v=>/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(v);
 const hash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
 check(hash(seal)&&uuid(sid)&&uuid(mid)&&sid.toLowerCase()!==mid.toLowerCase(),'请冻结并绑定两个不同的原会话');
 check(log.seal===seal&&log.sid===sid&&log.mid===mid&&Array.isArray(log.events),'证据与项目或角色不符');
 const ids=new Set(), turns=new Set(), decisions=new Set();
 let sentInTurn=false,executed=false,blocked=false;
 let paused=false,scheduled=false,pending=null,turn='',verified='',level=0,miss=0,last=0,action='UNKNOWN',key='',guard=new Set();
 for(const e of log.events){
  check(text(e.id)&&!ids.has(e.id)&&text(e.ref)&&Number.isSafeInteger(e.at)&&e.at>=last&&e.at<=now,'事件重复、时间无效或缺证据引用');
  ids.add(e.id);last=e.at; action='OBSERVE';key='';
  switch(e.type){
   case 'manual':case 'pause':case 'resume':
    if(e.type!=='manual')paused=e.type==='pause';scheduled=false;if(pending){pending.turn='';pending.second=false}
    executed=blocked=false;level=miss=0;turn=verified='';guard.clear();action='HOLD';break;
   case 'tick':scheduled=true;level=Math.max(level,1);break;
   case 'wake':
    check(!turn&&!paused&&level>=1&&(e.source!=='timer'||scheduled)&&e.actor===sid&&text(e.turn)&&!turns.has(e.turn)&&['timer','result'].includes(e.source),'须有调度证据和原监督自然轮次');
    sentInTurn=false;scheduled=false;turns.add(e.turn);turn=e.turn;level=Math.max(level,2);break;
   case 'decision':
    check(!paused&&!pending&&text(e.d)&&!decisions.has(e.d)&&hash(e.sha)&&e.actor===sid&&e.target===mid&&text(e.ac),'决定重复、在途、错投或缺摘要/AC');
    decisions.add(e.d);pending={d:e.d,sha:e.sha,stage:'decision',turn,second:!!verified&&!!turn&&turn!==verified};
    if(turn)level=Math.max(level,3);miss=0;break;
   case 'sent':case 'ack':case 'result':case 'verified':{
    const prev={sent:'decision',ack:'sent',result:'ack',verified:'result'};
    check(!(paused&&e.type==='sent')&&pending&&pending.stage===prev[e.type]&&e.d===pending.d&&e.sha===pending.sha&&e.actor===(['sent','verified'].includes(e.type)?sid:mid),'回执顺序、身份或决定摘要错误');
    if(e.type==='sent'&&pending.turn===turn&&turn)sentInTurn=true;
    pending.stage=e.type;
    if(e.type==='ack'&&pending.turn){level=Math.max(level,pending.second?5:4)}
    if(e.type==='verified'){
     check(hash(e.resultSha)&&e.resultSha===pending.resultSha&&text(e.method),'须独立复核同一结果');
     verified=turn&&pending.turn&&level>=4?pending.turn:'';
     pending=null;
    }
    if(e.type==='result'){check(hash(e.resultSha),'缺结果摘要');pending.resultSha=e.resultSha;action='REVIEW'}
    break;
   }
   case 'test':check(['replay','pause','conflict','owner','correction','escalation'].includes(e.test)&&e.pass===true,'安全测试未通过');guard.add(e.test);break;
   case 'end':{
    check(turn&&turn===e.turn&&e.actor===sid,'轮次结束证据不符');turn='';
    const safe=e.authorized===true&&e.paused===false&&e.conflict===false&&e.supervisorIdle===true;
    if(!safe){miss=0;action='HOLD';break}
    const disposition=supervisorDisposition(e);
    if(disposition==='EXECUTE'&&sentInTurn)executed=true;
    if(pending&&pending.stage!=='result'){miss=0;action='RECONCILE';break}
    if(disposition==='ESCALATE_OWNER'||disposition==='OWNERSHIP_FAILURE'){
     if(e.work==='L1'&&e.state==='idle'){action='OWNERSHIP_FAILURE';break}
     if(e.work==='L2'&&disposition==='ESCALATE_OWNER'&&text(e.blocker)&&text(e.reopen)){
      blocked=true;action='ESCALATE_OWNER';break;
     }
     action='HOLD';break;
    }
    if(disposition==='HOLD'&&e.work==='L2'&&text(e.blocker)&&text(e.reopen))blocked=true;
    if(disposition==='DONE'&&e.work==='done'){miss=0;action='DONE';break}
    if(e.state!=='idle'||e.work!=='L1'||(pending&&pending.stage!=='result')){
     miss=0;action=e.work==='L2'?'ESCALATE':pending?'RECONCILE':'HOLD';break;
    }
    key=e.id;action=++miss>=2?'ESCALATE':'CORRECT';break;
   }
   default:throw Error('未知事件类型');
  }
 }
 const missing=['replay','pause','conflict','owner','correction','escalation'].filter(x=>!guard.has(x));
 if(!executed)missing.push('executeEvidence');
 if(!blocked)missing.push('boundaryEvidence');
 return {level,missing,last,action,key,miss,pending:pending?.d||null,historyPass:level===5&&!missing.length};
}
if(typeof module!=='undefined')module.exports=assess;
