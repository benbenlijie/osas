'use strict';
const trail=(()=>{
 const get=id=>document.getElementById(id), opt=get('traceOpt'), share=get('traceShare'), prior=get('priorJob');
 let selected=null, snapshot=null, parent='', epoch=0, reload=null;
 const labels={known:'已知什么',resolved:'哪些已解决',missing:'还缺什么',shortest:'最短执行路径'};
 const contract=['name','goal','criteria','historyPack'];
 function release(){
  if(!parent)return;
  for(const k of contract){inputs[k].readOnly=false;inputs[k].value=''}
  parent='';text('continueJob','继续这个项目');prior.disabled=false;$('sample').disabled=false;
  inputs.consent.checked=share.checked=false;
 }
 function reset(){
  epoch++;release();selected=snapshot=null;opt.checked=share.checked=false;
  get('trailPreview').hidden=true;prior.replaceChildren();get('trailList').replaceChildren();get('habitList').replaceChildren();
 }
 function select(data,target,refresh){selected={id:data.snapshot.id,target,global:false,rev:data.books[0].rev,name:data.snapshot.name};reload=refresh}
 function ready(){return !opt.checked||!!(snapshot&&share.checked)}
 function selection(){return opt.checked?{stamp:snapshot.stamp,share:share.checked,parent}:null}
 function describe(id,r,link,title){
  const summary=[r.goal,...Object.entries(r.acs).map(([k,ac])=>{
   const state=r.missing.includes(k)?'未过复核':'该稿已复核';
   const deps=r.depends[k]?.length?'，依赖 '+r.depends[k].join('、'):'';
   return `${k} ${r.mapping[k]||''} · ${state}${deps}：${ac}`;
  })];
  if(r.route85)summary.push(`交接记录 ${r.route85.handoffs} 次 · 当时关注项 ${r.route85.nextAC||'无'} · 不继承通过结论`);
  if(r.head)summary.push('基线 '+r.head.slice(0,12));
  if(r.paths.length)summary.push('涉及文件：'+r.paths.join('、'));
  if(Object.keys(r.used).length)summary.push('当时采用的决定：'+Object.entries(r.used).map(([k,v])=>`${k} v${v}`).join('、'));
  if(link?.sameDecisions?.length)summary.push('仍为当时版本：'+link.sameDecisions.join('、'));
  if(r.parent)summary.push('接续 '+r.parent.slice(0,8));
  if(link?.decisions.length)summary.push('当前同键决定：'+link.decisions.join('、'));
  for(const rel of link?.related||[])summary.push(`与 ${rel.id.slice(0,8)} 关联：${[...rel.issues,...rel.paths].join('、')}`);
  const g=r.architecture;
  if(g.files.length)summary.push('静态依赖：'+(g.edges.map(([a,b])=>a+' → '+b).join('；')||'未发现本地导入'));
  if(g.invalid.length||g.omitted)summary.push(`未解析：${g.invalid.join('、')||'无'}；另有 ${g.omitted} 条未展示`);
  entry(id,`${title} · ${r.id.slice(0,8)} · ${states[r.status]||'待核查'} · ${new Date(r.at*1000).toLocaleDateString('zh-CN')}`,summary.join('\n'));
 }
 async function decide(item,action){
  if(!snapshot||!confirm((action==='habit'?'仅将此偏好保存到当前项目，不批准任何操作：':'不再建议此片段：')+'\n'+item.text))return;
  const n=epoch;
  try{await api('memory',{...selected,action,stamp:snapshot.stamp,key:item.key,confirm:true});if(n===epoch)reload()}
  catch(e){if(n===epoch)error(e.message+' 请刷新档案核查。')}
 }
 async function load(){
  const n=++epoch;release();snapshot=null;share.checked=inputs.consent.checked=false;
  $('trailPreview').hidden=!opt.checked;$('trailList').replaceChildren();$('habitList').replaceChildren();prior.replaceChildren();
  $('habitBox').hidden=$('continueBox').hidden=true;text('continueNote','');summary();
  if(!opt.checked||!selected)return;
  text('trailCount','正在读取项目脉络…');
  try{
   const data=await api('memory',{...selected,action:'timeline'});if(n!==epoch)return;
   const {runs,older,links,patterns}=data;
   const accepted=runs.filter(r=>r.status==='DONE').length;
   const unknown=runs.filter(r=>r.status==='UNKNOWN').length;
   text('trailCount',`已收录 ${runs.length} 次任务 · 已交付 ${accepted} · 待核查 ${unknown}`+(older?` · 另 ${older} 次未展开`:''));
   for(let i=runs.length-1;i>=0;i--){
    const r=runs[i];describe('trailList',r,links[r.id],'H'+String(i+1).padStart(2,'0'));
    if(r.resumable&&!runs.some(x=>x.parent===r.id))prior.add(new Option(r.id.slice(0,8)+' · '+r.goal,r.id));
   }
   $('trailDetail').hidden=!runs.length;$('continueBox').hidden=!prior.length;
   if(!prior.length)text('continueNote',runs.length?'暂无可直接接续的安全停止任务；可参考历史另立目标。':'从本次开始记录，启动前请填写根目标和验收条件。');
   $('habitBox').hidden=!patterns.length;
   for(const item of patterns){
    entry('habitList',`来自 ${item.jobs.length} 次反馈 · ${item.jobs.map(j=>j.slice(0,8)).join('、')}`,item.text);
    const line=document.createElement('div');line.className='line';$('habitList').lastChild.append(line);
    for(const [action,title] of [['habit','确认项目偏好'],['dismiss','不再建议']]){
     const b=document.createElement('button');b.type='button';b.textContent=title;b.onclick=()=>decide(item,action);line.append(b);
    }
   }
   snapshot=data;
  }catch(e){text('trailCount',e.message)}finally{summary()}
 }
 opt.onchange=load;get('refreshTrail').onclick=load;
 get('goal').addEventListener('change',()=>{
  if(parent||get('goal').value.trim()!=='继续这个项目')return;
  if(snapshot&&prior.length===1){get('continueJob').click();return}
  get('notebook').open=true;
  error('请在项目记忆中选择档案，启用项目脉络，再明确选择一项安全停止的任务。');
 });
 get('continueJob').onclick=()=>{
  if(parent){release();text('continueNote','已取消接续，请填写新任务。');summary();return}
  const r=snapshot?.runs.find(v=>v.id===prior.value);if(!r)return;
  if([...contract,'source','limits'].some(k=>inputs[k].value&&!(k==='goal'&&inputs[k].value.trim()==='继续这个项目'))&&!confirm('用已选任务的目标和全部条件替换表单，清空旧材料和限制，重新核对授权？'))return;
  parent=r.id;prior.disabled=true;$('sample').disabled=true;
  inputs.name.value=selected.name;inputs.goal.value=r.goal;inputs.criteria.value=Object.values(r.acs).join('\n');
  inputs.historyPack.value=Object.keys(r.mapping).length?JSON.stringify({issues:r.mapping}):'';
  for(const k of contract)inputs[k].readOnly=true;
  inputs.source.value=inputs.limits.value='';inputs.authority.value='confirm';
  for(const k of ['share','treeWrite','consent','paced','isolatedTests','autoRecover','continuous','autoRework','desktop'])inputs[k].checked=false;
  share.checked=$('memoryConsent').checked=false;
  text('continueJob','取消接续');text('continueNote','已带入原目标和全部验收项，将从头核验。请重新核对本轮预算和授权。'+(r.needSource?' 请补充材料。':'')+(r.needLimits?' 请补充约束。':''));summary();
 };
 function report(s){
  const j=s.config.journey;$('journey').hidden=!j;if(!j)return;
  $('briefGrid').replaceChildren();$('journeyList').replaceChildren();
  text('journeyCount',`历史 ${j.runs.length} 次 · 本轮 ${s.brief?'首步 '+s.brief.first:'取证中'}`);
  text('journeyHint',s.indexError?'脉络更新失败，请核查记忆目录。历史快照可能已过期。':s.brief?'基于本轮证据的判断，不沿用历史验收或审批。':'四问和来源核验完成后才能安排执行。');
  if(s.brief)for(const [k,title] of Object.entries(labels)){
   const row=s.brief[k];entry('briefGrid',title,row.text);
   const refs=document.createElement('small');refs.textContent='依据：'+row.refs.join('、');$('briefGrid').lastChild.append(refs);
  }
  describe('journeyList',s.progress83,j.currentLinks,'本轮');
  j.runs.forEach((r,i)=>describe('journeyList',r,j.links[r.id],j.historical[i]));
 }
 return {reset,select,ready,selection,report};
})();
