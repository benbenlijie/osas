'use strict';
// One catalog per engine; an old response may populate its own cache, never another role's value.
const picker812=(()=>{
 const cache=new Map(),controls=[];
 function insert(name,select,model,wrap){
  const row=document.createElement('div'),list=document.createElement('select'),refresh=document.createElement('button'),help=document.createElement('small');
  row.className='modelPick';list.id=name+'Choices';list.setAttribute('aria-label',name+' 模型列表');
  refresh.type='button';refresh.className='link';refresh.textContent='刷新';refresh.id=name+'Refresh';
  refresh.setAttribute('aria-label','刷新 '+name+' 模型列表');
  help.id=name+'ModelsNote';help.setAttribute('role','status');model.autocomplete='off';model.spellcheck=false;
  row.append(list,refresh);wrap.append(row,help);
  let engine='',loaded=null;
  function filter(){
   const pattern=model.value.toLowerCase().trim(),rows=loaded?.models||[];
   const matches=rows.filter(v=>v.toLowerCase().includes(pattern));
   const fallback=!loaded?'查询中…':!rows.length?'手动填写模型':!matches.length?'未匹配 · 可手填':`从 ${matches.length} 个候选中选择`;
   list.replaceChildren(new Option(fallback,''),...matches.map(v=>new Option(v,v)));
   list.disabled=!matches.length;list.value=matches.includes(model.value)?model.value:'';
   help.textContent=loaded?loaded.source+(pattern&&rows.length?' · 清空输入看全部':''):'正在获取模型目录…';
  }
  function update(){
   const key=select.value;
   if(key===engine)return;
   engine=key;loaded=null;refresh.disabled=true;filter();
   if(!engine){loaded={source:'请先选择可用引擎',models:[]};filter();return}
   if(!cache.has(key))request(key,false);else use(key,cache.get(key));
  }
  async function use(key,job){
   if(key!==engine)return;
   loaded=null;refresh.disabled=true;filter();
   const result=await job;
   if(engine!==key||cache.get(key)!==job)return;
   loaded=result;refresh.disabled=false;filter();
  }
  function request(key,force){
   const job=api('models',{engine:key,refresh:force}).catch(()=>({models:[],source:'模型查询失败，可手填或刷新'}));
   cache.set(key,job);for(const c of controls)c.use(key,job);
  }
  refresh.onclick=()=>request(engine,true);
  list.onchange=()=>{if(list.value){model.value=list.value;model.dispatchEvent(new Event('input',{bubbles:true}))}};
  select.addEventListener('input',()=>{if(select.value!==engine){model.value='';update()}});
  model.addEventListener('input',filter);
  controls.push({use,update,filter});
 }
 function sync(reset=false){for(const c of controls){c.update();if(reset)c.filter()}}
 return {insert,sync};
})();

const board812=(()=>{
 const $=id=>document.getElementById(id);
 let job='',attempt=null,posting=false,shown='',inspection=0;
 const question=$('owner812'),send=$('send812');
 function enabled(){send.disabled=!current||!ready||saving||posting||!!current.messageBlock||current.id!==active||!question.value.trim()}
 question.oninput=enabled;
 function renderBoard(s,locked){
  if(job!==s.id){job=s.id;question.value='';attempt=null;shown='';$('findings812').replaceChildren();inspection++}
  const rows=s.inbox||[];
  const blocked=locked?'仅当前活动项目可发消息。':s.messageBlock;
  question.disabled=!!blocked||posting;
  text('inboxStatus',blocked||(s.status==='PAUSED'?'已暂停。可先排队，点击「继续」后才可能发送，计 1 次请求。':s.waitingForCheck?'分项等待中，复核后发送，计 1 次请求。':'下一安全步骤发送，每次计 1 次角色请求，可能计费。'));
  enabled();
  const signature=JSON.stringify([rows,s.status,s.ticket?.kind,s.messageBlock]);
  if(signature!==shown){
   shown=signature;$('messages812').replaceChildren();
   for(const row of [...rows].reverse()){
    const stopped=['DONE','STOPPED','PATCH_READY','RECONCILE'].includes(s.status)||['budget','diagnosis','execute','final'].includes(s.ticket?.kind)||(!row.tag&&s.messageBlock?.includes('优先为项目'));
    const status=row.answer?'已回复':row.tag?(stopped?'未确认 · 不重发':'发送中'):stopped?'未发送':s.status==='RUNNING'?'已排队':'等待继续';
    entry('messages812',`你 · ${clock(row.at)} · ${status}`,row.text);
    if(row.answer)entry('messages812',`Supervisor · ${clock(row.end)}`,row.answer);
   }
  }
  const need=s.status==='RECONCILE'||s.ticket?.kind==='diagnosis';
  $('investigate812').hidden=!need||locked;
  if(!need||locked){$('findings812').replaceChildren();inspection++}
 }
 send.onclick=async()=>{
  if(send.disabled)return;
  const id=job,body=question.value.trim();
  if(!confirm('向本项目 Supervisor 发送这条消息？占用 1 次请求，可能计费。不会批准或修改任务。'))return;
  if(!attempt||attempt.id!==id||attempt.text!==body)attempt={id,text:body,nonce:crypto.randomUUID().replaceAll('-','')};
  const payload=attempt;
  posting=true;question.disabled=true;enabled();error('');
  try{
   const data=await api('message',payload);
   if(job===id){question.value='';attempt=null;if(data.project?.id===id&&data.project.rev>=current.rev){revision++;render(data)}}
  }catch(e){error(e.message+' · 请先核对消息记录，勿重复提交。')}
  finally{posting=false;if(current)renderBoard(current,current.id!==active);enabled()}
 };
 function show(container,data){
  $(container).replaceChildren();
  entry(container,(data.name?data.name+' · ':'')+'核查时间',new Date(data.at*1000).toLocaleString('zh-CN'));
  for(const row of data.rows)entry(container,row.title,row.value);
  for(const [i,step] of data.steps.entries())entry(container,`第 ${i+1} 步`,step);
 }
 $('inspect812').onclick=async()=>{
  const id=job,n=++inspection;text('findings812','只读核对中…');$('inspect812').disabled=true;
  try{
   const report=await api('inspect',{id});
   if(n===inspection&&id===job)show('findings812',report);
  }catch(e){if(n===inspection)text('findings812',e.message+' 请保留现场，不要重复操作。')}
  finally{$('inspect812').disabled=false}
 };
 $('previous812').onclick=async()=>{
  const version=$('previousVersion').value;
  $('previous812').disabled=$('previousVersion').disabled=true;text('oldReport','正在核查旧版自动工作树…');
  try{show('oldReport',await api('inspect-previous',{version}))}
  catch(e){text('oldReport',e.message)}
  finally{$('previous812').disabled=$('previousVersion').disabled=false}
 };
 $('previousVersion').onchange=()=>text('oldReport','');
 return {renderBoard};
})();
