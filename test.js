const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os');
const assess=require('./policy'),{execFileSync:run}=require('node:child_process');
const sid='11111111-1111-1111-1111-111111111111',mid=sid.replaceAll('1','2');
const pin={sid,mid,seal:'a'.repeat(64)},events=[],log={...pin,events};
const add=(type,data={})=>events.push({id:`E${events.length}`,at:Date.now(),ref:`fixture/${events.length}`,type,...data});
const wake=turn=>{add('tick');add('wake',{turn,source:'timer',actor:sid})};
const end=(turn,data={})=>add('end',{actor:sid,turn,authorized:true,paused:false,supervisorIdle:true,conflict:false,state:'idle',work:'L1',disposition:'EXECUTE',...data});
const status=()=>assess(pin,log);
const decide=n=>{const d={d:`D-${n}`,sha:String(n).repeat(64)};add('decision',{...d,actor:sid,target:mid,ac:'AC1'});add('sent',{...d,actor:sid});return d};
assert(fs.readFileSync('start.html','utf8').includes(fs.readFileSync('policy.js','utf8')));
const dir=fs.mkdtempSync(os.tmpdir()+'/osas-'),adapter=dir+'/fake';
try{
 fs.writeFileSync(adapter,`#!/usr/bin/env node\nconst f=require('fs'),m=JSON.parse(f.readFileSync(0));f.appendFileSync(__dirname+'/calls',m.action+'\\n');console.log(JSON.stringify({...m,queueId:'mock'}))`,{mode:0o700});
 function execute(){fs.writeFileSync(dir+'/pin',JSON.stringify({...pin,allowGuard:true}));fs.writeFileSync(dir+'/log',JSON.stringify(log));return run(process.execPath,['guard.js',dir+'/pin',dir+'/log',dir,adapter]).toString()}
 wake('a');end('a');assert.equal(status().action,'CORRECT');execute();assert.match(execute(),/不重发/);
 wake('b');end('b');execute();assert.equal(fs.readFileSync(dir+'/calls','utf8'),'CORRECT\nESCALATE\n');
 for(const data of [{state:'busy'},{conflict:true},{authorized:false},{paused:true},{work:'done'},{supervisorIdle:false}]){let t=String(events.length);wake(t);end(t,data);assert.equal(status().action,'HOLD')}
 add('pause');add('wake',{actor:sid,turn:'x',source:'result'});assert.throws(status);events.pop();add('resume');
 wake('c');const d=decide(1);end('c');assert.equal(status().action,'RECONCILE');add('ack',{...d,actor:mid,sha:'f'.repeat(64)});assert.throws(status);events.pop();
 add('ack',{...d,actor:mid});const resultSha='b'.repeat(64);add('result',{...d,actor:mid,resultSha});wake('d');add('verified',{...d,actor:sid,resultSha,method:'independent read'});
 const next=decide(2);add('ack',{...next,actor:mid});assert.equal(status().level,5);assert(!status().historyPass);
 end('d');add('result',{...next,actor:mid,resultSha});wake('e');add('verified',{...next,actor:sid,resultSha,method:'read'});end('e',{work:'L2',disposition:'ESCALATE_OWNER',escalationReason:'AUTHORIZATION_REQUIRED',blocker:'permission',reopen:'owner approval'});
 for(const test of status().missing)add('test',{test,pass:true});assert(status().historyPass);
 if(process.argv.includes('--example'))fs.writeFileSync('example.json',JSON.stringify(log,null,2));
 add('manual');assert.equal(status().level,0);assert(!status().historyPass);assert.throws(()=>assess({...pin,sid:mid},log));
 const ownershipEvents=[
  {id:'O0',at:Date.now(),ref:'fixture/ownership/0',type:'tick'},
  {id:'O1',at:Date.now(),ref:'fixture/ownership/1',type:'wake',turn:'ownership',source:'timer',actor:sid},
  {id:'O2',at:Date.now(),ref:'fixture/ownership/2',type:'end',turn:'ownership',actor:sid,
   authorized:true,paused:false,supervisorIdle:true,conflict:false,state:'idle',work:'L1',
   disposition:'ESCALATE_OWNER',escalationReason:'LOCAL_DECISION_AVAILABLE'}
 ];
 const ownership=assess(pin,{...pin,events:ownershipEvents});
 assert.equal(ownership.action,'OWNERSHIP_FAILURE');
 ownershipEvents[2].escalationReason='AUTHORIZATION_REQUIRED';assert.equal(assess(pin,{...pin,events:ownershipEvents}).action,'OWNERSHIP_FAILURE');
 console.log('policy + simulated queue OK');
}finally{fs.rmSync(dir,{recursive:true})}
