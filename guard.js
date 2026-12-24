// One invocation per completed turn. Only a trusted local adapter may deliver.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const {spawnSync}=require('node:child_process');
const assess=require('./policy');
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const [config,events,dir,adapter]=process.argv.slice(2);
const pin=read(config),log=read(events),r=assess(pin,log);
console.log(JSON.stringify(r));
if(!adapter||!['CORRECT','ESCALATE','OWNERSHIP_FAILURE'].includes(r.action))process.exit(0);
if(pin.allowGuard!==true||!path.isAbsolute(adapter)||!path.isAbsolute(dir))throw Error('需要独立本地许可和绝对路径');
if(Date.now()-r.last>120000)throw Error('快照过期，重新取证');
const key=crypto.createHash('sha256').update(JSON.stringify([pin.seal,pin.sid,pin.mid,r.key||log.events.at(-1).id])).digest('hex');
const file=path.join(dir,key);
const msg={seal:pin.seal,sid:pin.sid,mid:pin.mid,key,event:log.events.at(-1).id,action:r.action,
 target:r.action==='CORRECT'?pin.sid:r.action==='OWNERSHIP_FAILURE'?pin.sid:'owner',
 body:r.action==='CORRECT'
  ?'这是监督执行轮次，不是状态查询。重新核验身份、授权、暂停、预算、在途与原主控状态。先独立复核未验结果；仍满足 L1 续派条件则本轮独占登记并实际续派一次，核 ACK；否则报告具体阻塞。禁止重发、扩权或新建会话。'
  :r.action==='OWNERSHIP_FAILURE'
  ?'发现 Supervisor ownership failure：当前是授权内、可逆、可验收的 L1 步骤，不得把决策原样抛回 Owner。请在本轮选择最小步骤，实际派发并核 ACK；如确实不能执行，必须填写合法升级原因和具体阻塞。'
  :'监督无法安全继续或连续空转。请核查最新事件与授权；未自动扩大权限。'};
try{fs.writeFileSync(file,JSON.stringify(msg),{flag:'wx',mode:0o600})}catch(e){if(e.code==='EEXIST'){console.log('已登记，查回执，不重发');process.exit(0)}throw e}
const a=spawnSync(adapter,[],{input:JSON.stringify(msg),encoding:'utf8',timeout:15000});
if(a.status!==0)throw Error('通道失败或未知；保留登记，禁止盲重发');
const receipt=JSON.parse(a.stdout);
if(receipt.key!==key||receipt.target!==msg.target||!receipt.queueId||typeof receipt.queueId!=='string')throw Error('入队回执不符');
fs.writeFileSync(file+'.queued',JSON.stringify(receipt),{flag:'wx',mode:0o600});console.log('仅已入队，待核实实际轮次');
