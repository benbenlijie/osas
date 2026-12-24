'use strict';
// No browser persistence: the Owner chooses the dossier and authorizes each frozen preview.
const notebook=(()=>{
 const el=id=>document.getElementById(id), box=el('notebook'), book=el('book'), global=el('globalOpt');
 const scope=el('memScope'),kind=el('memKind'),keyField=el('memKey'),body=el('memText'),source=el('memSource');
 const types={preference:'工作偏好',fact:'项目事实',decision:'已决问题',open:'待办'};
 const use={apply:'本轮采用',context:'仅作背景',override:'本轮覆盖'};
 let preview=null, target=null, turn=0, editing=false, busy=false;
 const label=p=>`${p.name} · ${p.id.slice(0,8)}`;
 const details=r=>`${r.text}\n依据：${r.source} · v${r.version} · ${new Date(r.at*1000).toLocaleString('zh-CN')}`;
 function button(id,title,act){
  const b=document.createElement('button');b.type='button';b.textContent=title;b.onclick=act;
  const row=el(id).lastElementChild;
  if(!row.lastElementChild.classList.contains('bookActions')){
   const tools=document.createElement('div');tools.className='line bookActions';row.append(tools);
  }
  row.lastElementChild.append(b);return b;
 }
 function clear(){
  trail.reset();preview=null;el('memoryConsent').checked=inputs.consent.checked=false;
  text('bookLabel',book.value?'等待核对':'本次不使用');el('selectedBook').hidden=true;
  el('bookList').replaceChildren();text('memStatus','');edit();
 }
 function reset(){
  turn++;global.checked=false;book.replaceChildren(new Option('不使用记忆',''));clear();box.open=false;
 }
 function ready(blocked){
  const next=blocked||!inputs.strict.checked?null:inputs.target.value;
  if(next!==target){target=next;reset()}
  box.hidden=next===null;
  return trail.ready()&&!busy&&(!book.value||!!(preview&&preview.snapshot.id===book.value&&preview.snapshot.global===global.checked&&el('memoryConsent').checked));
 }
 function selection(){
  if(!book.value)return null;
  const s=preview.snapshot;return {id:s.id,global:s.global,stamp:s.stamp,share:el('memoryConsent').checked};
 }
 function edit(r){
  editing=!!r;scope.disabled=keyField.disabled=editing;scope.value=r?.scope==='global'?'global':'project';
  scope.options[1].disabled=!global.checked;kind.value=r?.kind||'preference';kind.disabled=scope.value==='global';
  keyField.value=r?.key||'';body.value=r?.text||'';source.value=r?.source||'';
  text('editLabel',editing?'纠正此条记忆':'添加记忆');el('editPanel').open=editing;
  if(editing)body.focus();
 }
 scope.onchange=()=>{kind.disabled=scope.value==='global';if(kind.disabled)kind.value='preference'};
 el('cancelNote').onclick=()=>edit();
 function draw(data){
  clear();preview=data;const s=data.snapshot;trail.select(data,target,()=>load());
  text('bookLabel',`${label(s)} · 本次 ${Object.keys(s.pool).length} 条`);el('selectedBook').hidden=false;
  for(const b of data.books){
   for(const [key,v] of Object.entries(b.items)){
    const id=(b.scope==='global'?'G:':'P:')+key, row={...v,key,scope:b.scope};
    entry('bookList',`${types[v.kind]} · ${id}${s.pool[id]?'':'（同键已覆盖，不发送）'}`,details(v));
    button('bookList','纠正',()=>edit(row));button('bookList','遗忘',()=>save('forget',b,key));
   }
  }
  if(!Object.keys(s.pool).length)text('memStatus','此档案暂无可用记忆。你可以先添加，或在任务结束时查看建议。');
 }
 async function load(refresh=false,createName=''){
  const n=++turn, prior=book.value;clear();summary();
  try{
   let chosen=prior;
   if(createName){
    const p=await api('memory',{action:'create',target,name:createName,confirm:true});if(n!==turn)return;
    chosen=p.id;global.checked=false;
   }
   if(refresh){
    const data=await api('memory',{action:'list',target});if(n!==turn)return;
    book.replaceChildren(new Option('不使用记忆',''));
    for(const p of data.projects)book.add(new Option(label(p),p.id));
    if(chosen)book.value=chosen;
   }
   if(!book.value)return;
   const data=await api('memory',{action:'preview',target,id:book.value,global:global.checked});
   if(n===turn)draw(data);
  }catch(e){if(n===turn)text('memStatus',e.message)}finally{summary()}
 }
 box.ontoggle=()=>{if(box.open&&!book.value)load(true)};
 book.onchange=()=>{global.checked=false;load()};global.onchange=()=>load();
 el('reloadBook').onclick=()=>load(true);
 el('newBook').onclick=()=>{const name=prompt('新档案名称（在当前操作对象下创建独立 ID）')?.trim();if(name)load(true,name)};
 async function save(op,b,key){
  if(busy||!preview)return;
  const c={op,key,rev:b.rev,confirm:true};
  if(op!=='forget')Object.assign(c,{text:body.value.trim(),kind:kind.value,source:source.value.trim()});
  const where=b.scope==='global'?'通用偏好（可供其他项目选择）':label(preview.snapshot);
  const action={add:'保存',replace:'替换',forget:'遗忘'}[op];
  if(!confirm(`${action} ${where} / ${key}？\n${c.text||b.items[key].text}\n不会清除历史记录。更正或遗忘会阻止引用旧值的任务继续派发。`))return;
  const n=++turn;busy=true;summary();
  try{
   const data=await api('memory',{action:'change',target,id:book.value,global:global.checked,scope:b.scope,change:c});
   if(n===turn){draw(data);text('memStatus',`已${action} · ${key}`)}
  }catch(e){if(n===turn)text('memStatus',e.message)}finally{busy=false;summary()}
 }
 el('saveNote').onclick=()=>{
  if(!preview)return;
  const b=preview.books[scope.value==='global'?1:0];
  if(b)save(editing?'replace':'add',b,keyField.value.trim());
 };
 async function promote(s,r,b){
  const a=s.config.memory;b.disabled=true;
  try{
   const data=await api('memory',{action:'preview',target:s.config.target?.fingerprint||'',id:a.id,global:false});
   if(current?.id!==s.id||!confirm(`仅保存到 ${label(a)} / ${r.key}？\n${r.text}\n原文：${r.quote}\n不批准交付，不授予任何权限。`)){b.disabled=false;return}
   await api('memory',{action:'promote',job:s.id,id:a.id,ticket:s.suggestionTicket,key:r.key,rev:data.books[0].rev,confirm:true});
   b.textContent='已保存';if(book.value===a.id)load();
  }catch(e){b.disabled=false;error(e.message)}
 }
 function report(s){
  const a=s.config.memory;el('recap').hidden=!a;el('recallList').replaceChildren();el('proposals').replaceChildren();if(!a)return;
  const count=Object.keys(a.pool).length;
  text('recapCount',`${Object.keys(s.memoryUse||{}).length} / ${count} 条已说明`);
  text('recapTitle',`${label(a)} · 冻结快照 ${a.stamp.slice(0,12)} · ${a.global?'含通用偏好':'仅此项目'} · 不继承旧权限`);
  el('recallDetails').hidden=!count;
  for(const [k,v] of Object.entries(a.pool)){
   const note=s.memoryUse?.[k];
   entry('recallList',`${types[v.kind]} · ${k} · ${note?use[note.use]:'待核对'}`,details(v)+(note?'\n理由：'+note.why:''));
  }
  el('suggestions').hidden=!s.suggestions?.length;
  for(const r of s.suggestions||[]){
   entry('proposals',`${types[r.kind]} · ${r.key}`,`${r.text}\n本次 ${r.ref} 原文：${r.quote}`);
   const b=button('proposals','核对并记住',()=>promote(s,r,b));
  }
 }
 return {ready,selection,report,reset};
})();
