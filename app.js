'use strict';
const $=id=>document.getElementById(id), form=$('setup'), inputs=form.elements;
const key=location.hash.slice(1)||sessionStorage.getItem('osas');
if(location.hash){sessionStorage.setItem('osas',key);history.replaceState(null,'','/')}
const labels={codex:'Codex',opencode:'OpenCode',claude:'Claude Code'};
const states={PATCH_READY:'补丁就绪',RUNNING:'推进中',PAUSED:'已暂停',STOPPED:'已结束',DONE:'已交付',RECONCILE:'待核查',OWNER:'等你决定'};
const phases={MESSAGE:'Supervisor 答疑',ADOPT:"原会话交接",MERGE:'本地合并',DISCOVER:"监督调查与选定范围",PREPARE:"准备工作树",DIAGNOSE:'复现测试失败',SURVEY:'监督取证与任务拆解',ACK:"主控接单",EXECUTE:"已批准操作",TEST:'隔离测试',GOAL:'目标三问',READY:'主控就绪',PLAN:'监督派单',WORK:'主控交稿',REVIEW:'监督复核'};
let current=null,selected=null,active=null,ready=false,saving=false,closed=false,revision=0,prevTicket='',lastRender='',historyKey='';
const text=(id,s)=>$(id).textContent=s;
function error(msg){$('error').hidden=!msg;text('error',msg)}
function entry(id,title,data){const node=document.createElement('div'),b=document.createElement('b');node.className='entry';b.textContent=title;node.append(b,document.createTextNode(data));$(id).append(node)}
const clock=at=>new Date(at*1000).toLocaleTimeString('zh-CN',{hour12:false});
async function api(name,body={}){
 const response=await fetch('/api/'+name,{method:'POST',headers:{'Content-Type':'application/json','X-OSAS':key||''},body:JSON.stringify(body),cache:'no-store'});
 const result=await response.json();if(!response.ok)throw Object.assign(Error(result.error||'无法完成操作'),{code:result.code});return result;
}
const kinds={patch:'多文件补丁 · 仅导出',repo:'已有 Git 仓库',local:'本机固定作业',ssh:'远端固定作业'};
let preset=null,repo=null,scanRound=0;
const automatic=()=>inputs.target.value==='automatic';
let original89=null,round89=0,waitTimer=null,busy89=false,autoModel='',repoIssue='',threadIssue='';
const snapshotMode=()=>automatic()&&$('snapshot810').checked;
function stopWaiting(){
 clearTimeout(waitTimer);waitTimer=null;$('wait810').textContent='等候写入端释放';
}
function clear89(){
 stopWaiting();++round89;original89=null;busy89=false;threadIssue='';$('confirm89').checked=$('privateHandoff').checked=inputs.consent.checked=false;
 $('wait810').hidden=true;
 if(autoModel&&inputs.mainModel.value===autoModel){inputs.mainModel.value='';picker812.sync(true)}autoModel='';
 text('info89','只读检查不发送消息。需会话空闲、无排队或自动化。子项目模式会单独确认私有只读交接。');
}
async function inspect89(until=0){
 if(!until)clear89();
 const n=round89,thread=$('thread89').value,snap=snapshotMode();
 if(snap&&!repo){threadIssue='先检查子项目目录，再核对会话。';text('info89',threadIssue);summary();return}
 error('');summary();text('info89','正在本机核对会话…');
 try{
  const row=await api('supervisor',snap?{thread,snapshotToken:repo.token}:{thread});if(n!==round89||thread!==$('thread89').value)return;
  if(inputs.supervisor.querySelector('[value=codex]').disabled)throw Error('本机 Codex 不可用');
  inputs.supervisor.value='codex';inputs.supervisorModel.value=row.model;original89={...row,expires:Date.now()+600000};
  if(inputs.main.value==='codex'&&!inputs.mainModel.value){inputs.mainModel.value=row.model;autoModel=row.model}
  picker812.sync(true);stopWaiting();busy89=false;threadIssue='';$('wait810').hidden=true;inputs.consent.checked=false;
  text('info89',`已找到 ${row.uid} · ${row.count} 个历史轮次 · ${row.model} · ${row.cwd}。${row.legacy810?'原会话权限不是只读，需确认切换。':''}${autoModel?'Main 已预填同款模型，可修改。':''}检查有效期 10 分钟。`);
 }catch(e){
  if(n!==round89)return;
  busy89=e.code==='WRITER_BUSY';$('wait810').hidden=!busy89;threadIssue=e.message;
  if(busy89&&until>Date.now()){
   threadIssue+=' 本页每 15 秒只读复查，最多等 10 分钟；不会自动启动。';
   waitTimer=setTimeout(()=>waitStep(n,until),15000);
  }else stopWaiting();
  text('info89',threadIssue);
 }finally{summary()}
}
function waitStep(n,until){
 if(n!==round89)return;
 if(Date.now()>until||saving||closed||!ready||$('setup').hidden){
  stopWaiting();threadIssue='已停止等候，请重新检查原会话。';text('info89',threadIssue);summary();return
 }
 inspect89(until);
}
$('inspect89').onclick=()=>inspect89();
$('wait810').onclick=()=>{
 if(waitTimer){clear89();text('info89','已停止等候。可手动重新检查。');summary();return}
 if(!busy89)return;
 $('wait810').textContent='停止等候';
 const n=round89,until=Date.now()+600000;waitTimer=setTimeout(()=>waitStep(n,until),15000);
 threadIssue='正在等候写入端释放。每 15 秒只读复查，最多 10 分钟，不自动启动。';text('info89',threadIssue);summary();
};
const commandFields=['commandSeconds','commandCalls','commandOutput','commandNetwork'];
function invalidateRepo(){
 clear89();
 inputs.allowCommands.checked=$('commandNetwork').checked=false;
 $('commandSeconds').value='30';$('commandCalls').value='5';$('commandOutput').value='8192';
 $('commandPolicyFields').hidden=true;
 ++scanRound;repo=null;repoIssue='';$('confirmSnapshot').checked=false;$('scope810').hidden=true;for(const k of ['allowCreate','allowDocs','allowMove','allowDelete','allowMerge'])inputs[k].checked=false;inputs.share.checked=inputs.treeWrite.checked=inputs.consent.checked=false;
 $('repoInfo').hidden=true;$('repoFiles').textContent='';
 text('repoNote','先在本机检查目录，不向模型发送数据。');
}
function repositoryMode(){
 if(!preset&&inputs.main){inputs.target.value='automatic';invalidateRepo();summary()}
}
async function scanRepo(picker){
 repositoryMode();const round=scanRound;error('');
 text('repoNote',picker?'请在本机选择仓库根目录…':'正在本机检查 Git 基线和测试框架…');
 try{
  if(picker){const chosen=await api('choose');if(round!==scanRound)return;$('repoPath').value=chosen.path}
  const path=$('repoPath').value;
  const data=await api('repository',{path,snapshot:snapshotMode()});if(round!==scanRound||$('repoPath').value!==path)return;
  $('repoInfo').hidden=false;text('repoFiles',data.files.map(n=>n+(data.profiles[n]?' · '+data.profiles[n]:data.disabled[n]?' · '+data.disabled[n]+' 环境未就绪':data.unsupported.includes(n)?' · 仅识别，不执行 node:test':'')).join('\n'));
  const r=data.report;
  text('repoNote',`${data.name} · ${data.branch} @ ${data.head.slice(0,10)} · ${data.files.length} 个文件 · ${r.stacks.join(' / ')||'未知栈'} · ${r.frameworks.join(' / ')||'未识别框架'} · ${data.tests.length} 个候选测试`+(r.invalid.length?` · ${r.invalid.length} 个解析异常`:'')+(data.blocked?'。'+data.blocked:Object.keys(data.disabled).length?' · 部分测试依赖不可用，详见清单':''));
  if(data.snapshot){
   const v=data.snapshot,h=data.importHints;$('scope810').hidden=false;
   text('scope810',`真实目录：${v.path} · 父仓：${v.parent}。纳入 ${data.files.length} 份，排除 ${v.excluded.length} 项。请展开清单核对，未检测文件内的秘密。`+(h.omitted||h.external?` 静态提示：${h.omitted} 个导入名对应排除项，${h.external} 个可能需额外依赖。候选测试尚未运行。`:''));
   text('repoFiles','纳入（顶层 .py / .js）\n'+$('repoFiles').textContent+'\n\n排除（目录不展开、文件不读取）\n'+v.excluded.join('\n'));
  }
  repoIssue=data.blocked;if(!data.blocked)repo={...data,path};
 }catch(e){if(round===scanRound){repoIssue=e.message;text('repoNote',repoIssue)}}finally{summary()}
}
$('browseRepo').onclick=()=>scanRepo(true);$('scanRepo').onclick=()=>scanRepo(false);
$('repoPath').oninput=repositoryMode;
$('snapshot810').oninput=repositoryMode;
$('repoPath').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();scanRepo(false)}};
function projectReport(s){
 const r=s.config.repository,t=s.config.target,plan=s.scope86?.plan;
 $('repoPanel').hidden=!r;if(!r)return;
 text('repoState',s.status==='RECONCILE'?'现场待核查':s.merged?'本地已合并':t?'独立工作树已绑定':plan?'已选定范围':'尚未创建工作树');
 text('repoSummary',`${r.name} · ${r.branch} @ ${r.head.slice(0,12)} · ${r.report.stacks.join(' / ')} · 最多编辑 ${r.limit} 份文件`);
 $('repoPlan').replaceChildren();
 if(r.snapshot)entry('repoPlan','私有源码快照 · 仅导出',`${r.snapshot.path} · ${r.files.length} 份 · ${r.sourceSha.slice(0,12)}。原目录后续变化不会同步。`);
 if(plan){
  entry('repoPlan','Supervisor 选定的范围',plan.reason);
  if(plan.edits.length)entry('repoPlan','允许编辑',plan.edits.join('、'));
  if(plan.create?.length)entry('repoPlan','允许新建',plan.create.join('、'));
  if(plan.moves?.length)entry('repoPlan','允许移动',plan.moves.map(m=>m.from+' → '+m.to).join('\n'));
  if(plan.deletes?.length)entry('repoPlan','允许删除',plan.deletes.join('\n'));
  entry('repoPlan','固定隔离测试',plan.tests.map(n=>r.profiles[n]+' · '+n).join('\n'));
 }
 if(t)entry('repoPlan','codex/'+t.tree,s.treeLocation+(s.merged?'\n已完成本地合并。':s.config.allowMerge?'\n导出后可单独批准本地快进合并。':'\n仅导出补丁，不合并。'));
 else if(!plan)entry('repoPlan','只读取证',`已查阅 ${s.reads86||0} 批源码，主仓库不写入。`);
}
function describe(t){
 if(t.tree)return `Git Worktree · codex/${t.tree}\n${t.scope}\n基线 ${t.branch} @ ${t.head.slice(0,12)}\n允许编辑：${Object.keys(t.files).join('、')}${t.moves?.length?'\n允许移动：'+t.moves.map(m=>m.from+' → '+m.to).join('、'):''}${t.deletes?.length?'\n允许删除：'+t.deletes.join('、'):''}\n测试：${t.suite}\n预设指纹：${t.fingerprint}`;
 if(t.kind==='patch')return `${kinds.patch} · ${t.label}\n${t.scope}\n${t.branch} @ ${t.head.slice(0,12)}\n${Object.keys(t.files).sort().map(n=>n+'  '+t.files[n].slice(0,12)).join('\n')}\n预设指纹：${t.fingerprint}`;
 return `${kinds[t.kind]} · ${t.label}\n${t.scope}\n${t.kind==='repo'?t.branch+' / '+t.file+' @ '+t.head.slice(0,12)+'\n原文件 SHA-256：'+t.fileSha:'一次性槽位：'+t.slot+'\n配方 SHA-256：'+t.recipeSha}\n预设指纹：${t.fingerprint}`;
}
// Only change untouched defaults on a mode transition. A rescan or status poll is not a reset.
let budgets=null,lastAuto=false,lastProfile='',preferContinuous=true,manualDispatch=false;
const customBudget=new Set();
function resetBudget(){
 lastAuto=false;lastProfile='';preferContinuous=true;manualDispatch=false;customBudget.clear();
}
function applyBudget(auto,tree){
 if(!budgets)return;
 if(auto!==lastAuto){
  inputs.authority.value=auto&&!manualDispatch?'auto':'confirm';
  lastAuto=auto;
 }
 const allowed=tree&&inputs.authority.value==='auto';
 inputs.continuous.disabled=!allowed;
 inputs.continuous.checked=allowed&&preferContinuous;
 const profile=inputs.continuous.checked?'continuous':'standard';
 const config=budgets[profile];
 if(profile!==lastProfile){
  inputs.maxCalls.max=config.callCeiling;inputs.minutes.max=config.minutes;
  for(const name of ['maxCalls','minutes','interval']){
   if(!customBudget.has(name))inputs[name].value=config[name];
  }
  inputs.consent.checked=false;
  lastProfile=profile;
 }
 $('nightHint').hidden=!inputs.continuous.checked;
 if(inputs.continuous.checked){
  const minutes=Number(inputs.minutes.value),calls=Number(inputs.maxCalls.value);
  const rate=minutes>0&&calls>0?`当前预算折合每小时约 ${Math.round(calls*60/minutes*10)/10} 次，调用更快会提前用完。`:'';
  text('nightHint',`可设上限：${config.minutes/60} 小时、${config.callCeiling} 次请求。${rate}时限或请求数先到即停，不会自动加预算。`);
 }
}
function setupTarget(data){
 budgets=data.budgets;
 preset=data.target;
 if(!preset){
  text('repoDefaults',`选择仓库后默认自动派单，最长 ${budgets.continuous.minutes/60} 小时。启动前可调整，工作树、源码与计费须单独授权。`);
  $('adoption').hidden=false;$('pickRepo').hidden=false;inputs.target.add(new Option('已有仓库 · 自动准备工作区','automatic'));
  text('shareText','我确认这个仓库可信、没有敏感内容，允许所选的两个 Agent 读取其源码、相对路径及需求。');
  return
 }
 inputs.target.add(new Option((preset.tree?'独立开发':kinds[preset.kind])+' · '+preset.label,preset.fingerprint));
 text('scope',describe(preset));
 text('shareText',preset.tree?'我已核对仓库无敏感数据，允许双 Codex 只读核查该仓库全部受支持源码、测试与历史资料，只有 Main 可修改授权的工作树文件。':preset.kind==='patch'?'我已核对全部路径和预设，允许向两个引擎发送这些文件的完整原文及相对路径。批准只导出补丁，不会写入仓库。':preset.kind==='repo'?'我已核对预设，允许读取并向两个引擎发送上述文件全文、相对路径与范围说明。':'我已核对预设，允许把作业名称和范围说明发送给两个引擎；此处不批准执行。');
 $('trial').hidden=!data.trial;
 $('trial').onclick=()=>{
  if(inputs.goal.value&&!confirm('用隔离验收样例替换当前表单内容和预算？'))return;
  for(const [k,v] of Object.entries(data.trial)){if(typeof v==='boolean')inputs[k].checked=v;else inputs[k].value=v}
  inputs.share.checked=inputs.consent.checked=false;summary();
 };
}
function summary(){
 const scoped=!!inputs.target.value;
 const auto=automatic();
 const adopt=$('adoptMode').checked&&!preset,snap=snapshotMode();
 if(original89&&Date.now()>=original89.expires){clear89();threadIssue='会话检查已过期，请重新检查。';text('info89',threadIssue)}
 $('snapshotGrant').hidden=!snap||!repo;$('handoffGrant').hidden=!snap||!adopt;
 $('privateHandoff').disabled=!original89||!snap||!adopt;
 if(snap)inputs.allowMerge.checked=false;
 if(!preset)text('shareText',snap?'我已确认纳入的源码和测试可信、可分享且无敏感内容，允许所选 Agent 读取这些文件、相对路径和需求。':'我确认这个仓库可信、没有敏感内容，允许所选的两个 Agent 读取其源码、相对路径及需求。');
 if($('start').dataset.adopt!==String(adopt)){$('start').dataset.adopt=String(adopt);$('start').textContent=adopt?'接管并启动项目 →':'启动项目 →'}
 $('adoptPick').hidden=!adopt;$('thread89').disabled=!adopt;$('thread89').required=adopt;
 $('confirm89').disabled=!adopt||!original89;
 text('authorize89',adopt?'我允许在原 Supervisor 对话追加消息并创建新的 Main 会话，':'我允许创建两条真实会话，');
 const multi=auto||(scoped&&preset?.kind==='patch');
 const tree=auto||!!(multi&&preset.tree);
 $('createPermit').hidden=!auto;inputs.allowCreate.disabled=!auto;if(!auto)inputs.allowCreate.checked=false;
 for(const [id,name] of [['docsPermit','allowDocs'],['movePermit','allowMove'],['deletePermit','allowDelete']]){
  $(id).hidden=!auto;inputs[name].disabled=!auto;if(!auto)inputs[name].checked=false;
 }
 $('mergePermit').hidden=!auto||snap;inputs.allowMerge.disabled=!auto||snap;if(!auto)inputs.allowMerge.checked=false;
 $('limit86').hidden=$('autoName').hidden=!auto;$('fileLimit').disabled=!auto;
 inputs.name.required=inputs.criteria.required=!auto;
 if(auto){inputs.criteria.placeholder='例如：保留现有接口，并为新增行为补回归测试。留空可自动拆解。'}
 else inputs.criteria.placeholder='每行一个可验证的要求';
 text('criteriaHint',auto?'可留空，由 Supervisor 拆解；也可每行自定一项':'每行一项，最多 10 项');
 if(!preset){
  text('scope',auto?(repo?`${repo.name} · Supervisor 查阅源码后选择文件和测试，启动后创建 codex/ 独立分支。`:'请先检查项目目录。'):'');
  text('targetHint',auto?'默认连续推进，不等下次三问。故障恢复和偏离纠正可另行开启。':'未选择目录时只处理文本。');
  $('treePermit').querySelector('span').textContent='允许创建专属 Git Worktree，由 Supervisor 在文件上限内选择已有 Python / JavaScript、按需授权文档和固定测试（unittest、pytest 或同步 QuickJS），Main 仅可在冻结权限内编辑、移动或删除并在断网沙箱测试。开发阶段不提交、合并或推送。';
 }
 if(inputs.main){for(const role of ['main','supervisor']){
   const option=inputs[role].querySelector('[value=claude]');option.disabled=auto||option.dataset.missing==='yes';
   if(auto&&inputs[role].value==='claude'){inputs[role].value='';inputs[role+'Model'].value=''}
 }}
 if(!$('setup').hidden&&!$('create').disabled)picker812.sync();
 $('treePermit').hidden=!tree;inputs.treeWrite.required=tree;
 if(!tree)inputs.treeWrite.checked=false;
 inputs.isolatedTests.closest('label').hidden=tree;
 const legacy=!!(scoped&&!$('trial').hidden&&inputs.paced.checked);
 if(tree||adopt)inputs.strict.checked=true;
 if(legacy)inputs.strict.checked=false;
 inputs.strict.disabled=tree||legacy||adopt;
 $('historyDetails').hidden=auto||!inputs.strict.checked;
 const canTest=multi&&preset?.testMode==='unittest71';
 $('patchOptions').hidden=!multi;
 $('permit85').hidden=!tree;
 applyBudget(auto,tree);
 $('permit84').hidden=$('help84').hidden=!tree;
 inputs.autoRecover.disabled=!tree||inputs.authority.value!=='auto';
 if(inputs.autoRecover.disabled)inputs.autoRecover.checked=false;
 inputs.autoRework.disabled=!multi||inputs.authority.value!=='auto';
 inputs.isolatedTests.disabled=!canTest;
 if(inputs.autoRework.disabled)inputs.autoRework.checked=false;
 if(!canTest)inputs.isolatedTests.checked=false;
 text('testHint',auto?'Codex 或 OpenCode · 两个角色均需填写模型名。单项至少 13 次，额外调查和返工另计。':tree?'双 Codex · 请填写模型名。固定测试必跑，源码只读，临时目录独立，不接入宿主网络。':canTest?'将执行生成的代码。仅限可信项目，需 bubblewrap 和系统 Python 3.10。只读、断网、无 /tmp，限 10 秒。启动前先自检。':'测试未开放。根目录 Python 模块及 test_*.py 可用 --allow-isolated-tests 生成新预设。');
 $('targetSetup').hidden=!scoped;inputs.share.required=scoped;$('sample').hidden=scoped;
 const scoring=scoped&&!$('trial').hidden&&inputs.paced.checked;
 if(inputs.supervisor)inputs.supervisorModel.required=inputs.mainModel.required=scoring||tree||adopt;
 for(const role of ['supervisor','main'])if(inputs[role+'Model'])inputs[role+'Model'].placeholder=inputs[role+'Model'].required?'必填 · OpenCode 用 provider/model':'默认 · OpenCode 用 provider/model';
 if(adopt&&auto)text('testHint','原 Supervisor 交接另计 1 次，单项总计至少 14 次；另行核对长期推进、故障恢复和纠偏授权。');
 if(preset)text('targetHint',tree?'独立工作树：每个项目绑定一个新分支。严格监督基础 4 次请求，每项至少 6 次，复查和返工另计。':scoring?'隔离验收需要明确填写两个模型名称。点击启动会使用真实 CLI，可能计费。':scoped?'严格监督基础 4 次，每项至少 4 次请求；定时复查与返工另计。仅限一次批准，不自动提交或发布。':'选择预设才会接入，默认不读取仓库。');
 $('commandPermit').hidden=inputs.allowCommands.disabled=!auto;
 if(!auto)inputs.allowCommands.checked=false;
 const commands=auto&&inputs.allowCommands.checked;
 $('commandPolicyFields').hidden=!commands;
 for(const id of commandFields)$(id).disabled=!commands;
 if(!commands)$('commandNetwork').checked=false;
 text('summary',`${adopt?'接管原 Supervisor · ':''}${commands?'动态命令(逐次批准) · ':''}${auto&&inputs.allowCreate.checked?'允许新建 · ':''}${auto&&inputs.allowDocs.checked?'允许文档 · ':''}${auto&&inputs.allowMove.checked?'允许移动 · ':''}${auto&&inputs.allowDelete.checked?'允许删除 · ':''}${auto&&inputs.allowMerge.checked?'可另批本地合并 · ':''}${auto?(repo?.name||'请检查仓库')+' · ':scoped?preset.label+' · ':''}${inputs.continuous.checked?'自动派单 · 长期自主推进 · ':inputs.authority.value==='auto'?'自动派单 · ':'逐单确认 · '}${labels[inputs.supervisor.value]||'未选择'} → ${labels[inputs.main.value]||'未选择'} · 至多 ${inputs.maxCalls.value} 次请求 / ${inputs.minutes.value} 分钟${Number(inputs.minutes.value)>=60&&Number(inputs.minutes.value)%60===0?`（${Number(inputs.minutes.value)/60} 小时）`:''} · 单次请求 ≤ ${inputs.requestMinutes.value} 分钟 · 每 ${inputs.interval.value} 分钟复核`);
 const memoryReady=notebook.ready(adopt||auto||scoped&& !['repo','patch'].includes(preset.kind));
 const gaps=[];
 if(!ready||saving)gaps.push(saving?'操作处理中':'等待本机服务连接');
 if(auto&&!repo)gaps.push(repoIssue||'检查项目目录并通过源码与测试预检');
 if(snap&&repo&&!$('confirmSnapshot').checked)gaps.push('核对并确认子项目源码快照');
 if(adopt){
  if(!original89)gaps.push(threadIssue||'只读检查原 Supervisor 会话');
  else if(inputs.supervisor.value!=='codex'||inputs.supervisorModel.value!==original89.model)gaps.push('重新核对原 Supervisor 模型');
  else if(!$('confirm89').checked)gaps.push('确认接管原 Supervisor 会话');
  if(snap&&original89&&!$('privateHandoff').checked)gaps.push('确认同一会话切换到私有只读目录');
 }
 if(!inputs.supervisor.value||!inputs.main.value||auto&&[inputs.main.value,inputs.supervisor.value].includes('claude'))gaps.push('选择受支持的两个引擎');
 for(const role of ['supervisor','main']){
  const el=inputs[role+'Model'];if(!el)continue;
  if((el.required&&!el.value.trim()&&!(adopt&&!original89&&role==='supervisor'))||(el.value.trim()&&!/^[a-zA-Z0-9][a-zA-Z0-9._:/#-]{0,119}$/.test(el.value.trim())))gaps.push(`填写有效的 ${role==='main'?'Main':'Supervisor'} 模型名称`);
 }
 if(!inputs.goal.value.trim())gaps.push('填写根本目标');
 if(!auto&&(!inputs.name.value.trim()||!inputs.criteria.value.trim()))gaps.push('填写项目名称和验收条件');
 if(auto&&!$('fileLimit').validity.valid)gaps.push('文件上限须为 1–100 的整数');
 const items=inputs.criteria.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),count=items.length||1;
 if(auto&&inputs.paced.checked&&Number(inputs.minutes.value)<=(count-1)*Number(inputs.interval.value))gaps.push('跨周期时限不足，请增加时限或关闭分项等待');
 if(count>10||items.some(v=>[...v].length>300)||new Set(items).size!==items.length)gaps.push('验收条件最多 10 项，每项 ≤300 字且不重复');
 const minimum=(auto?7+6*count+(inputs.paced.checked?count-1:0):adopt?4+4*count:4)+Number(adopt);
 if(!inputs.maxCalls.validity.valid||Number(inputs.maxCalls.value)<minimum)gaps.push(`请求预算须为 ${Math.max(5,minimum)}–${inputs.maxCalls.max} 次`);
 if(!inputs.requestMinutes.validity.valid)gaps.push('单次请求时限须为 1–1440 分钟的整数');
 if(!inputs.minutes.validity.valid||!inputs.interval.validity.valid)gaps.push(`项目时限 1–${inputs.minutes.max} 分钟，复核间隔 1–60 分钟`);
 if(tree&&!inputs.treeWrite.checked)gaps.push('授权独立 Worktree 和隔离测试');
 if(scoped&&!inputs.share.checked)gaps.push('核对并授权源码分享');
 if(!memoryReady)gaps.push('核对项目记忆授权');
 if(!inputs.consent.checked)gaps.push('最后确认引擎和费用授权');
 const signature=JSON.stringify(gaps);if($('gaps810').dataset.signature!==signature){
  $('gaps810').dataset.signature=signature;
  $('gaps810').replaceChildren(...gaps.map(v=>{const li=document.createElement('li');li.textContent=v;return li}));
 }
 $('preflight810').hidden=!gaps.length;$('start').disabled=!!gaps.length;
 syncReuse814();
}
function providers(engines){
 for(const [name,title] of [['supervisor','Supervisor · 监督者'],['main','Main Agent · 主控']]){
  const wrap=document.createElement('div'),l=document.createElement('label'),select=document.createElement('select');l.textContent=title;select.name=name;select.required=true;
  for(const [k,v] of Object.entries(labels)){const op=new Option(v+(engines[k]?'':'（未安装）'),k);op.disabled=!engines[k];op.dataset.missing=op.disabled?'yes':'no';select.add(op)}
  select.value=Object.keys(labels).find(k=>engines[k])||'';l.append(select);
  const m=document.createElement('label'),model=document.createElement('input');m.textContent='模型名称 · 搜索或手填';model.name=name+'Model';model.maxLength=120;model.placeholder='默认 · OpenCode 用 provider/model';m.append(model);wrap.append(l,m);$('providers').append(wrap);picker812.insert(name,select,model,wrap);
 }
 text('availability','按所选引擎查询本机 CLI，可能联网刷新目录，不提交项目内容。列表不保证账号权限或余额，可直接填写模型 ID。');
}
function page(showNew){
 if(showNew)picker812.sync(true);
 $('setup').hidden=!showNew;$('dashboard').hidden=showNew;$('create').classList.toggle('on',showNew);$('current').classList.toggle('on',!showNew);
}
let clockOffset=0;
function tickApproval(){
 const s=current,t=s?.ticket;
 $('merge86').hidden=!t?.mergeApproval||s.status!=='OWNER'||s.id!==active;
 if(t?.mergeApproval){const live=(Date.now()+clockOffset)<t.expiresAt*1000;$('merge86').disabled=!live;text('merge86',live?`提交并快进合并至 ${s.config.target.branch}（${clock(t.expiresAt)} 前）`:'合并已过期 · 未执行')}
 if(t?.kind!=='execute'||s.status!=='OWNER'||s.id!==active){$('recheck').hidden=true;return}
 const now=(Date.now()+clockOffset)/1000, left=Math.max(0,Math.ceil(t.expiresAt-now));
 const canRenew=!s.config.trial&&now<s.deadline&&s.calls<s.config.maxCalls;
 $('approvalClock').classList.toggle('expired',!left);
 text('remaining',left?`审批剩余 ${Math.floor(left/60)}:${String(left%60).padStart(2,'0')}`:'审批已过期 · 未执行');
 text('expiry',left?`截止 ${new Date(t.expiresAt*1000).toLocaleString('zh-CN')} · ${t.expiresAt===s.deadline?'受项目总时限限制':'等待期间不调用模型'}`:canRenew?'可申请复核，取得新票后仍须单独批准。':'请保留候选和记录，再结束项目。');
 $('execute').disabled=!left||!!s.config.trial&&s.assessment?.fixture!=='MATCH';
 $('recheck').hidden=!!left||!canRenew;
}
function showFiles(s){
 const select=$('fileSelect'), patch=s.config.target?.kind==='patch';
 const names=patch&&s.draft?Object.keys(s.draft).sort():[];
 const prior=select.value;select.replaceChildren();select.hidden=!names.length;
 $('patchSummary').replaceChildren();$('patchSummary').hidden=!patch;
 if(!names.length){text('draft',s.draft||'尚未收到交付稿。主控交稿后，可在这里查看全文。');return}
 const changed=new Map(s.changes.map(row=>[row.path,row]));
 for(const name of names){
  const row=changed.get(name);
  select.add(new Option(name+(row?(row.beforeSha===null?' · 新增':' · 已修改'):' · 未改动'),name));
  if(row){
   const line=document.createElement('div');line.className='patchRow';
   const title=document.createElement('b');title.textContent=(row.beforeSha===null?'新增 · ':'')+name;line.append(title);
   for(const [key,prefix] of [['additions','+'],['deletions','−']]){
    const count=document.createElement('span');count.className=key;count.textContent=prefix+row[key];line.append(count);
   }
   const quote=document.createElement('code');quote.textContent=s.evidence?.[name]||'待复核';line.append(quote);$('patchSummary').append(line);
  }
 }
 if(names.includes(prior))select.value=prior;
 select.onchange=()=>text('draft',s.draft[select.value]??'本项尚未创建');select.onchange();
}
function recoveryReport(s){
 const f=s.format84,e=s.encoding84,r=s.repair84;
 $('repairPanel').hidden=!s.config.autoRecover;$('repairDetails').replaceChildren();
 if(!s.config.autoRecover)return;
 const phases84={PLAN:'等待监督诊断',ACK:'已重新派单',WORK:'主控返工中',REVIEW:'验证修复',VERIFIED:'修复已核验'};
 text('repairState',s.status==='RECONCILE'?'待核查':s.ticket?.kind==='diagnosis'?'已停损':r?phases84[r.stage]:s.probe84?'待独立复现':f&&!f.correctedAt?'待纠正格式':e&&!e.submittedAt?'待纠正字符':'已启用');
 if(f)entry('repairDetails',`#${f.turn} · ${f.phase} 格式错误`,`${f.kind} · 位置 ${f.offset} · `+(f.correctedAt?`第 ${f.correctedAt} 次回复通过`:'原回复未采纳'));
 if(e)entry('repairDetails',`#${e.turn} · 损坏字符已拦截`,e.paths.join('、')+' · 本批未执行'+(e.submittedAt?'，已重新交稿':''));
 if(!r)return;
 const d=r.diagnosis;
 entry('repairDetails',`${r.fault.ac} · ${r.fault.issue} · 失败已复现`,[...new Set(r.fault.rows.map(x=>`${x.path}:${x.line} · ${x.kind}`))].join('\n'));
 if(d){entry('repairDetails','监督者判断',d.cause);entry('repairDetails','返工 → Main',d.change);entry('repairDetails','验证方法',d.verify)}
 if(r.verification)entry('repairDetails',`独立复测 PASS · ${r.fault.draftSha.slice(0,10)} → ${r.afterSha.slice(0,10)}`,r.verification.why);
 if(r.rejected)for(const [ac,v] of Object.entries(r.rejected))entry('repairDetails',ac+' · '+v.verdict,v.reason);
}
function verdict(s,k){
 const row=s.review[k];
 if(s.continuity&&row?.verdict==='PASS')return s.continuity.roadmap.rows.some(r=>r.ac===k&&r.state==='PASS')?row:null;
 if(s.phase==='REVIEW'&&s.status==='RUNNING'||s.config.oversight&&(s.activeTools||s.reviewSha!==s.currentDraftSha))return null;
 return row;
}
function requestReport(s){
 const q=s.requestClock||s.requestFailure;
 $('request813').hidden=!q||!s.pending;
 if(!q||!s.pending)return;
 const duration=n=>`${Math.floor(n/60)} 分 ${n%60} 秒`;
 const stopped=!!s.requestFailure;
 const role=s.pending.role==='main'?'Main Agent':'Supervisor';
 const limit=q.projectLimited?'项目时限':'单次时限';
 const status=stopped?'已停止 · 待核查':s.status==='PAUSED'?'已暂停派单 · 等待回执':'等待回执';
 text('requestTitle',`第 ${s.calls} 次请求 · ${role} · ${phases[s.pending.phase]}`);
 text('requestState',status);
 text('requestTime',`${stopped?'停止时耗时':'已用'} ${duration(q.elapsed)} · ${stopped?'停止时剩余':'剩余'} ${duration(q.remaining)} · ${limit}截止 ${new Date(q.cutoff*1000).toLocaleString('zh-CN',{hour12:false})}`);
 const last=q.lastOutput?`最近观测到 CLI 输出 ${clock(q.lastOutput)}`:'尚未观测到 CLI 输出';
 text('requestActivity',`登记于 ${clock(s.pending.at)} · ${last}。输出不代表任务进展，静默也不代表卡死。`);
 $('longRequestHint').hidden=stopped||!q.long;
 $('request813').classList.toggle('attention',stopped||q.long);
}
function runReport(s,now){
 const v=s.continuity;
 $('runPanel').hidden=!v;
 if(!v)return;
 const label={BUSY:'在途',OVERDUE:'超时待核查',LIMIT:'预算已到',PACED:'等待定时复核',DOWN:'调度中断',IDLE:'正在唤醒',READY:'调度就绪'};
 const step=s.pending?.phase||s.phase;
 const left=Math.max(0,Math.ceil((s.deadline-now)/60));
 const focus=v.activeAC||v.roadmap.nextAC;
 text('runHealth',label[v.state]||states[v.state]);
 const action=s.status!=='RUNNING'?(s.notice||s.ticket?.question||states[s.status]):
   v.state==='PACED'?`${clock(s.nextCheck)} 复核目标，对齐后再派 ${focus}`:
   s.phase==='GATE'?'交付前复核根目标，不自动批准':
   `${phases[step]||step}${focus?' · '+focus+' '+s.config.acs[focus]:''}`;
 text('runAction',action);
 const last=v.lastProgress?clock(v.lastProgress):'尚无';
 const budget=v.runway?` · 按基础流程可覆盖 ${v.runway.affordable}/${v.runway.items} 个待办（全部至少 ${v.runway.required} 次）`:'';
 text('runStats',`剩余 ${s.config.maxCalls-s.calls} 次请求 / ${left} 分钟 · 截止 ${new Date(s.deadline*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})} · 最后改稿或通过复核 ${last} · 调度心跳 ${clock(v.heartbeat)} · 自动续接 ${v.resumeCount} 次${budget}`);
 const a=v.activity;
 const duration=n=>n>=3600?`${Math.floor(n/3600)} 小时 ${Math.floor(n%3600/60)} 分`:n>=60?`${Math.floor(n/60)} 分 ${Math.floor(n%60)} 秒`:`${n.toFixed(1)} 秒`;
 text('activity88',`总历时 ${duration(a.wallSeconds)} · 已回执请求（含工具）${duration(a.requestSeconds)} · 独立复测与诊断 ${duration(a.testSeconds)} · 计划等待 ${duration(a.waitSeconds)} · 其他（含在途）${duration(a.otherSeconds)}`);
 text('proof88',`目标三问 ${a.goalChecks} 次 · 独立复测通过 ${a.independentPasses} 次 · 通过交接 ${a.checkedOrders} 次 · 记录决策 ${a.decisions} 次。耗时不代表有效成果。`);
}
function runRoute(s){
 const v=s.continuity;if(!v)return;
 $('runRoute').replaceChildren();$('runLog').replaceChildren();
 for(const r of v.roadmap.rows){
  const state=v.activeAC===r.ac?'当前项':r.state==='PASS'?'已复核':r.state==='READY'?'可推进':'等待 '+r.waiting.join('、');
  const tag=document.createElement('span');tag.className=v.activeAC===r.ac?'focus':r.state;tag.textContent=r.ac+' · '+state;
  $('runRoute').append(tag);
 }
 for(const h of s.run85.handoffs)entry('runLog',`${clock(h.at)} · ${h.ac} → ${h.nextAC||'最终复核'}`,`该稿复测和监督复核通过 · ${h.sha.slice(0,12)} · 改稿后重审`);
 for(const r of s.run85.resumeHistory||[])entry('runLog',`${clock(r.at)} · 安全续接`,`${r.order} · ${r.sha.slice(0,12)}`);
 for(const r of s.run85.research||[])entry('runLog',`${r.ac} · 追加取证`,Object.keys(r.sources).join('、'));
 for(const r of s.run85.resolved||[])entry('runLog',`${r.ac} · 已核验返工`,r.verification.why);
 if(s.run85.deliveryGap)entry('runLog',`${s.run85.deliveryGap.ac} · 定向纠偏`,s.run85.deliveryGap.path+' · '+s.run85.deliveryGap.quote);
 for(const [k,n] of Object.entries(v.stalls))entry('runLog',k,`空转换方法 ${n}/1`);
 for(const [k,n] of Object.entries(v.revisions))entry('runLog',k,`监督退回 ${n}/3`);
}
let desk=null;
function when814(at){return new Date(at*1000).toLocaleString('zh-CN',{hour12:false})}
function permissionScope814(cfg){
 const rows=[['allowCreate','可新建'],['allowDocs','可改文档'],['allowMove','可移动'],['allowDelete','可删除']];
 const on=rows.filter(([key])=>cfg?.[key]).map(([,label])=>label);
 return on.length?on.join(' · '):'仅修改现有代码';
}
function reuseScope814(cfg){
 if(!automatic())return '仅文本';
 const limit=cfg?.repository?.limit??Number($('fileLimit').value);
 const flags=cfg||Object.fromEntries(['allowCreate','allowDocs','allowMove','allowDelete'].map(k=>[k,inputs[k].checked]));
 return `${repo?.path||'请检查仓库'} · ${repo?.head?.slice(0,10)||'未冻结'} · 文件上限 ${limit} · ${permissionScope814(flags)}`;
}
function grantScope814(g){
 return g.mode==='text'?'仅文本':`独立工作树${g.head?' @ '+String(g.head).slice(0,10):''} · 文件上限 ${g.fileLimit??'已冻结'} · ${permissionScope814(g)}`;
}
function grantNote814(g,delegated=false){
 const uses=g.uses??1,remaining=g.remaining??uses;
 const budget=uses>1?`每次最多 ${g.maxCalls} 次 / ${g.minutes} 分钟，总预算 ${g.totalCalls??uses*g.maxCalls} 次`:`最多 ${g.maxCalls} 次 / ${g.minutes} 分钟`;
 const expiry=uses>1?`${when814(g.expiresAt)} 失效，最晚 ${when814(g.latestStart)} 启动`:`${when814(g.expiresAt)} 失效`;
 const usage=delegated?`当前项目已委托 · 剩余 ${remaining}/${uses} 次`:`剩余 ${remaining}/${uses} 次`;
 return `${uses>1?'复用':'一次性'}委托已冻结 · ${usage} · 冻结范围：${grantScope814(g)} · ${g.supervisorModel} → ${g.mainModel} · ${budget} · ${expiry}。修改表单不影响已冻结委托。`;
}
function reuseAllowed814(){
 return !!desk?.enabled&&!desk?.draft&&!desk?.grant&&!preset&&!$('create').disabled&&!snapshotMode();
}
function reusePolicy814(cfg){
 if(!$('reuse814').checked)return null;
 if(desk?.draft)throw Error('待办审批仅支持一次性启动，不能复用。');
 if(snapshotMode())throw Error('复用仅限文本或干净 Git 主仓，不适用于子项目快照。');
 const uses=Number($('reuseUses814').value),hours=Number($('reuseHours814').value);
 if(!Number.isInteger(uses)||uses<2||uses>10)throw Error('复用次数须为 2–10 的整数。');
 if(!Number.isInteger(hours)||hours<1||hours>168)throw Error('复用有效期须为 1–168 小时的整数。');
 if(!Number.isInteger(cfg.maxCalls)||cfg.maxCalls<1||!Number.isInteger(cfg.minutes)||cfg.minutes<1)throw Error('请先填写有效的项目预算与时限。');
 if(hours*60<=cfg.minutes)throw Error(`复用有效期必须大于单个项目时限（${cfg.minutes} 分钟）。`);
 return {uses,hours};
}
function syncReuse814(){
 const opt=$('reuse814'),fields=$('reuseFields814'),allowed=reuseAllowed814();
 $('reusePermit814').hidden=!allowed;
 if(!allowed){opt.checked=false;opt.disabled=true;fields.hidden=true;text('reuseNote814','');return}
 opt.disabled=false;fields.hidden=!opt.checked;
 if(!$('delegateBox').hidden)text('grant814',desk?.draft?'审核并启动这条待办':opt.checked?'授权复用委托 · 使用前再次确认':'授权下一条任务 · 10 分钟内一次');
 if(!opt.checked){text('reuseNote814','');return}
 const uses=Number($('reuseUses814').value),hours=Number($('reuseHours814').value);
 const maxCalls=Number(inputs.maxCalls.value),minutes=Number(inputs.minutes.value),scope=reuseScope814();
 if(!Number.isInteger(uses)||uses<2||uses>10){text('reuseNote814','复用次数须为 2–10 的整数；未通过前不会授权。');return}
 if(!Number.isInteger(hours)||hours<1||hours>168){text('reuseNote814','有效期须为 1–168 小时的整数；未通过前不会授权。');return}
 if(!Number.isInteger(maxCalls)||maxCalls<1||!Number.isInteger(minutes)||minutes<1){text('reuseNote814','请先填写有效的项目预算与时限。');return}
 if(hours*60<=minutes){text('reuseNote814',`有效期必须大于单个项目时限（${minutes} 分钟）；未通过前不会授权。`);return}
 text('reuseNote814',`将冻结范围：${scope} · 总请求预算 ${uses*maxCalls} 次（${uses} 次 × 每次 ${maxCalls} 次） · 有效期 ${hours} 小时（授权时起算） · 须在失效前 ${minutes} 分钟启动 · 初始剩余 ${uses}/${uses} 次。`);
}
function resetReuse814(){
 $('reuse814').checked=false;$('reuseUses814').value='2';$('reuseHours814').value='24';syncReuse814();
}
function exceptionQueue(d){
 const item=d.exceptions?.[0],card=d.change;
 $('exceptionQueue').hidden=!item;
 $('changeCard').hidden=!card;
 if(!item)return;
 const names={change:'变更暂停',amendment:'增量申请',inspect:'结果未知，请只读核查，禁止重发',budget:'预算不足',pause:'已暂停',question:'待反馈',drift:'目标偏离',dispatch:'待派单',execute:'待执行或导出',final:'待验收',command:'待确认命令',diagnosis:'需核查故障'};
 text('exceptionSummary',`${item.request_id||item.project_id} · ${names[item.decision]||'待核查'} · ${card?'当前停止派发':item.in_flight?'请先核对在途请求':'请在当前项目看板处理'}`);
 if(!card)return;
 const r=card.request,k=r.field,label={calls:'请求上限',minutes:'总时限（分钟）',files:'已有文件编辑上限'}[k];
 text('changeDiff',[
  card.goal,card.path,`方案 v${r.version} → v${r.version+1}　${label}　${r.before[k]} → ${card.after[k]}`,
  `已用 ${card.used} / ${r.before.calls} 次请求 · 批准后截止 ${when814(card.deadline)}`,
  card.expired?'申请已过期，仅可拒绝':`请在 ${when814(r.expires)} 前决定`,
  ...(r.scope?['拟编辑',...r.scope.plan.edits,'固定测试',...r.scope.plan.tests]:[]),
  `申请说明（仅供参考）　${r.reason}`
 ].join('\n'));
 $('approveChange').hidden=card.expired;
 for(const action of ['approveChange','rejectChange'])$(action).onclick=()=>agentAction(action,{id:card.project,pin:card.pin});
}
function agentPanel(d){
 if(!d)return;
 exceptionQueue(d);
 const incoming=d.draft&&!desk?.draft||d.patch&&!desk?.patch;
 const card=d.patch,p=card?.plan;
 $('patchCard').hidden=!card;
 if(card){
  text('patchGoal',card.id+' · '+card.task.goal+'\n验收要求 · '+(card.task.criteria||'由 Supervisor 按目标拟定，逐项复核'));
  $('patchTerms').hidden=$('startPatch').hidden=!p;
  $('choosePatch').hidden=!!p;
  text('planSummary',card.error||'请在本机选择或检查 Git 主仓。选择目录仅作预检。');
  if(p){
   const f=p.form;
   text('planSummary',`${p.path} · ${card.branch} @ ${card.head.slice(0,12)} · 仅交付 .patch · 最多 ${f.repository.limit} 个文件 · 上限 ${f.maxCalls} 次请求 / ${f.minutes} 分钟，单次 ${f.requestMinutes} 分钟 · ${when814(p.expires)} 前可启动`);
   text('patchDetail',[`双 Codex · ${f.mainModel} · 自动派单 · 严格监督`,card.head,card.pin,'可调查',...card.files,'可编辑候选',...card.editable,'固定测试候选（调查后冻结 1–8 个）',...card.tests].join('\n'));
  }
 }
 desk=d;
 const g=d.grant,uses=g?.uses??1,remaining=g?.remaining??uses;
 text('mcpState',!d.enabled?'关闭':card?'补丁任务待处理':d.draft?'有一条待审核需求':g?(d.manage?`已委托当前项目 · 剩余 ${remaining}/${uses} 次`:`等待下一条任务 · 剩余 ${remaining}/${uses} 次`):d.manage?'已委托当前项目':'查询与收件已开启');
 $('toggleMcp').disabled=false;text('toggleMcp',d.enabled?'关闭 MCP':'开启 MCP');
 $('mcpSetup').hidden=!d.enabled;
 $('revokeMcp').hidden=!d.grant&&!d.manage;
 text('revokeMcp',g?`撤销委托 · 剩余 ${remaining} 次`:'撤销委托');
 $('manageMcp').hidden=!d.enabled||!!preset||!!d.manage||!current||current.id!==active||!['RUNNING','PAUSED'].includes(current.status);
 $('draft814').hidden=!d.draft;
 if(incoming)$('desk814').open=true;
 text('draftText',d.draft?`编号：${d.draft.request_id}\n目标：${d.draft.goal}\n验收：${d.draft.criteria||'按目标拆解'}`:'');
 $('delegateBox').hidden=!!card||!!preset||!!d.grant||$('create').disabled;
 text('grant814',d.draft?'审核并启动这条待办':'授权下一条任务 · 10 分钟内一次');
 text('mcpNote',card?'本次方案独立于下方新建项目表单。审批前请核对本机目录及目标。':preset?'预设项目仅可查询。':g?grantNote814(g,!!d.manage):d.manage?'已授权当前项目消息与暂停。不会自动批准决策。':$('create').disabled?'当前项目尚未结束，新待办不会自动启动。':'可在 Agent 中提交待办，或预先授权一次启动。');
 syncReuse814();
}
async function agentAction(action,extra={}){
 if(saving||!ready||!desk)return;
 saving=true;revision++;error('');
 try{
  const d=await api('agent',{action,...extra});agentPanel(d);
  if(action==='approve'||action==='startPatch'){selected=null;form.reset();resetBudget();invalidateRepo();notebook.reset();$('repoPath').value='';page(false)}
  if(action==='grant'||action==='approve'){inputs.consent.checked=false;resetReuse814()}
  if(action==='revoke'||action==='disable')resetReuse814();
 }catch(e){error(e.message+' · 请核对当前状态，不要重复授权。')}
 finally{saving=false;summary();poll()}
}
$('choosePatch').onclick=()=>{$('snapshot810').checked=false;page(true);scanRepo(true)};
for(const action of ['startPatch','revisePatch','rejectPatch'])$(action).onclick=()=>{
 const card=desk?.patch;
 if(card)agentAction(action,{id:card.id,pin:card.pin});
};
$('getPatch').onclick=()=>$('download').click();
$('toggleMcp').onclick=()=>{
 if(confirm(desk.enabled?'关闭接入并清空未启动的待办、撤销委托？已启动项目继续运行。':'允许同一系统账号的本机客户端查询本版全部项目名称、状态、角色链接和 MCP 答复，并提交待办？不会自动付费。'))agentAction(desk.enabled?'disable':'enable');
};
$('revokeMcp').onclick=()=>{
 if(confirm(desk?.grant?`撤销当前委托及剩余 ${desk.grant.remaining??desk.grant.uses??1} 次复用授权？已启动项目继续运行。`:'撤销当前委托？已启动项目继续运行。'))agentAction('revoke');
};
$('reuse814').onchange=()=>{inputs.consent.checked=false;syncReuse814();summary()};
for(const id of ['reuseUses814','reuseHours814'])$(id).oninput=()=>{inputs.consent.checked=false;syncReuse814();summary()};
$('reject814').onclick=()=>agentAction('reject',{draft:desk.draft});
$('manageMcp').onclick=()=>{
 if(confirm(`委托「${current.config.name}」的消息、暂停和继续 MCP 暂停？发出消息或恢复可能计费，不授予审批权限。`))agentAction('manage',{id:active});
};
$('grant814').onclick=()=>{
 if($('setup').hidden)return error('请先点「新建项目」并配置授权和预算。');
 if(preset||$('adoptMode').checked||inputs.allowMerge.checked||!inputs.strict.checked||inputs.paced.checked||inputs.historyPack.value.trim()||$('book').value||inputs.source.value.trim())return error('仅支持严格监督的新项目；请先清空材料、历史和记忆，关闭接管、分项等待及合并。');
 if(!inputs.consent.checked)return error('请先核对引擎、预算并勾选下方费用授权。');
 if(automatic()&&!$('fileLimit').validity.valid)return error('文件上限须为 1–100 的整数。');
 if(!inputs.supervisorModel.value.trim()||!inputs.mainModel.value.trim())return error('委托须明确填写两个模型。');
 const cfg={consent:true};
 for(const k of ['supervisor','main','supervisorModel','mainModel','authority','limits'])cfg[k]=inputs[k].value;
 for(const k of ['maxCalls','minutes','interval','requestMinutes'])cfg[k]=Number(inputs[k].value);
 cfg.desktop=inputs.desktop.checked;
 if(automatic()){
  if(!repo||repo.path!==$('repoPath').value||!inputs.share.checked||!inputs.treeWrite.checked)return error('请先检查目录，并明确授权源码与工作树。');
  cfg.repository={token:repo.token,limit:Number($('fileLimit').value)};
  for(const k of ['share','treeWrite','continuous','allowCreate','allowDocs','allowMove','allowDelete','autoRecover','autoRework'])cfg[k]=inputs[k].checked;
  if(snapshotMode())cfg.confirmSnapshot=$('confirmSnapshot').checked;
 }
 const draft=desk.draft;
 const scope=automatic()?`${repo.path} · ${repo.head.slice(0,10)} · 文件上限 ${cfg.repository.limit} · ${permissionScope814(cfg)}`:'仅文本';
 let reuse;try{reuse=reusePolicy814(cfg)}catch(e){return error(e.message)}
 const title=draft?`立即启动上方待办 ${draft.request_id}`:reuse?`允许本机 Agent 在 ${reuse.hours} 小时内使用冻结范围最多启动 ${reuse.uses} 次`:'允许本机 Agent 在 10 分钟内指定任意一个目标并启动一次';
 const policy=reuse?`复用委托：冻结 ${reuse.uses} 次 · 总请求预算 ${reuse.uses*cfg.maxCalls} 次（每次最多 ${cfg.maxCalls} 次请求 / ${cfg.minutes} 分钟） · 有效期 ${reuse.hours} 小时（授权时起算，最晚须在失效前 ${cfg.minutes} 分钟启动） · 初始剩余 ${reuse.uses} 次。撤销后剩余次数作废。`:`默认单次：10 分钟内一次 · 最多 ${cfg.maxCalls} 次请求 / ${cfg.minutes} 分钟 · 初始剩余 1 次。启动或撤销后失效。`;
 if(confirm(`${title}，可能计费。\n冻结范围：${scope}\n${policy}\n${cfg.supervisorModel} → ${cfg.mainModel}\n${$('summary').textContent}\n同时委托消息与暂停。下方手填目标不会提交，审批仍由你决定。`))agentAction(draft?'approve':'grant',{form:cfg,previous:active,draft,...(reuse?{reuse}:{})});
};
function render(data){
 clockOffset=data.serverTime*1000-Date.now();
 ready=true; text('health','本机已连接');$('health').className='ok';
 if(!inputs.supervisor){providers(data.engines);setupTarget(data);$('desktopNote').textContent=data.desktop?'桌面通知只显示通用提醒，不包含任务内容。':'当前未找到 notify-send，仍会在此页提示。';inputs.desktop.disabled=!data.desktop;$('probe').disabled=!data.desktop}
 const historyHash=JSON.stringify(data.projects);
 if(historyHash!==historyKey){historyKey=historyHash;$('history').replaceChildren(new Option('项目记录',''));for(const s of data.projects)$('history').add(new Option(s.name+' · '+states[s.status],s.id))}
 if(data.agent814&&data.active!==active&&data.active&&data.project?.id!==data.active){selected=null;poll();return}
 if(data.agent814&&data.project?.submission814&&data.active!==active&&data.project.id===data.active){
  inputs.consent.checked=false;inputs.treeWrite.checked=false;inputs.share.checked=false;
 }
 active=data.active;current=data.project;
 if(current?.effectiveLimits)current.config={...current.config,maxCalls:current.effectiveLimits.calls,minutes:current.effectiveLimits.minutes};
 selected=current?.id||null;$('history').value=selected||'';$('current').disabled=!active;
 $('create').disabled=!!active&&!['DONE','STOPPED','PATCH_READY'].includes(data.projects.find(s=>s.id===active)?.status);
 if($('create').disabled||(!lastRender&&current))page(false);
 if(data.agent814)agentPanel(data.agent814);
 summary();
 const command=current?.ticket?.kind==='command';
 $('commandApprove').hidden=$('commandDeny').hidden=!command||!current.ticket.id||current.id!==active||current.status!=='OWNER';
 const readyPatch=current?.status==='PATCH_READY',changeReason=current?.status==='PAUSED'&&!current.amendment&&!current.changeDeclined&&current.changeRequest;
 $('patchOutcome').hidden=!readyPatch&&!changeReason;
 $('getPatch').hidden=!readyPatch;
 if(readyPatch||changeReason){
  text('patchHeading',readyPatch?'补丁已就绪 · 未应用 · 尚未业务验收':'调用方请求变更 · 已暂停');
  const v=current.patchVerification;
  const usage=current.usage, cost=usage?.cost_usd;
  const metering=usage? ` · 金额 ${cost==null?'未知':cost+' USD（CLI 报告）'}`:'';
  const verification=v?`独立复测 ${v.test_runs} 次，失败 ${v.failed_runs} 次，最终通过 · Owner 反馈 ${v.owner_feedback} 次`:'独立复测通过';
  text('patchReceipt',readyPatch?`${verification} · 修改 ${current.result.receipt.changedFiles} 个文件 · job-${current.id}/review.patch · SHA-256 ${current.result.receipt.resultSha}${metering}`:`${changeReason}。权限未改变，继续仅执行原方案。需要增量时，可由调用方按当前版本另提申请。`);
 }
 if(!current)return;
 const s=current, c=s.config, t=s.ticket, locked=s.id!==active||['DONE','STOPPED','PATCH_READY'].includes(s.status);
 if(c.adopt){
  const health={BUSY:'在途',OVERDUE:'超时',LIMIT:'到达预算',PACED:'等待复核',DOWN:'调度中断',IDLE:'正在唤醒',READY:'就绪'};
  text('monitor89',`监控：${health[s.monitor89.state]||states[s.monitor89.state]} · 每 ${c.interval} 分钟在安全步骤复核目标 · 已复核 ${s.checkpoints?.length||0} 次`);
 }
 requestReport(s);board812.renderBoard(s,locked);runReport(s,data.serverTime);tickApproval();if(lastRender===s.id+':'+s.rev)return;lastRender=s.id+':'+s.rev;
 document.title=(t||s.notice?'● 等你处理 · ':'')+s.config.name+' · OSAS';
 text('title',c.name);text('target',c.goal);text('badge',states[s.status]);
 $('adoptPanel').hidden=!c.adopt;
 if(c.adopt){
  text('state89',locked?'已结束':s.status==='RECONCILE'?'已停止 · 待核查':s.handoff89?'已校准 · '+states[s.status]:'正在交接');
  text('origin89',`Codex · ${c.adopt.uid} · 原有 ${c.adopt.count} 轮 · 已核验追加 ${s.cursor89.count-c.adopt.count} 轮`+(c.adopt.private810?(s.cursor89.switched810?' · 私有只读交接已核验':' · 私有只读交接待核验'):''));
  $('report89').replaceChildren();
  if(s.handoff89)for(const [k,v] of Object.entries({prior:'旧项目背景（须核实）',risk:'监督缺口',adjustment:'调整方式',next:'交接时的下一步'}))entry('report89',v,s.handoff89[k]);
 }
 projectReport(s);notebook.report(s);trail.report(s);recoveryReport(s);runRoute(s);
 $('oversight').hidden=!c.oversight;
 if(c.oversight){
  const ac=Object.keys(c.acs);
  const passed=ac.filter(k=>verdict(s,k)?.verdict==='PASS').length;
  text('coverage',`${passed} / ${ac.length} 项当前稿复核通过`);
  text('baseline',s.survey?`已核对 ${Object.keys(s.survey.quotes).length} 项来源 · 复用基线：${s.survey.baseline||'未指定'} · 执行者：Main Agent`:'尚未完成证据核查和全量拆解，不得派单。');
  $('path81').replaceChildren();$('trace81').replaceChildren();
  const cursor=s.executionState;
  if(cursor){
   const actions={WAITING_RESULT:'等待回执',WAITING_CHECK:'等待定时复核',RECONCILE:'核对现场，禁止重派',OWNER:'等待你的决定',READY_FOR_ACCEPTANCE:'等待最终验收',BUDGET_EXHAUSTED:'预算已用尽',BLOCKED:'已停损'};
   const next=actions[cursor.nextAction]||phases[cursor.nextAction]||states[cursor.nextAction]||cursor.nextAction;
   const pending=cursor.inflight.map(r=>phases[r.phase]||r.phase).join('、');
   const details=[cursor.activeAC,pending&&'在途 '+pending,cursor.lastTool&&'最近工具 '+cursor.lastTool,cursor.suiteStatus&&'隔离套件 '+cursor.suiteStatus];
   entry('path81','下一步 · '+next,details.filter(Boolean).join(' · ')||'剩余 '+cursor.remaining.length+' 项');
   for(const row of cursor.remaining)entry('trace81',row.ac+' · 待验收',row.gap);
  }
  if(s.survey){
   entry('trace81','核查结论',s.survey.findings);
   for(const [k,v] of Object.entries(s.survey.quotes))entry('trace81',k,v);
   for(const step of s.route.steps){
    const stage=verdict(s,step.ac)?.verdict==='PASS'?'已复核':s.assignment?.order?.ac===step.ac&&['ACK','WORK','REVIEW'].includes(s.phase)?(s.ackId===s.assignment.id?'已接单，待复核':'待接单'):'未通过';
    entry('path81',`${step.ac} · ${step.issue} · ${stage}`,`${step.deliverable}　核验：${step.verify}　停损：${step.stop}`);
   }
  }
  for(const x of s.orders||[])entry('trace81',`${x.order.ac} · ${x.order.method} → Main`,`${x.order.impact}（${x.order.basis.join('、')}）`);
  if(c.oversight.deferred.length)entry('trace81','后置，不阻塞本轮',c.oversight.deferred.join('、'));
  const check=s.checkpoints?.at(-1);if(check)entry('path81','最近一次目标复核 · '+check.verdict,check.card.risk+'　下一步：'+check.card.next);
 }
 $('actionBox').hidden=!t&&!s.notice;
 text('actionTitle',command?'请批准动态命令':t?.kind==='execute'?'请审核一次性操作 · '+c.target.label:s.notice?'本次请求需要人工核查':t?.kind==='final'?'请验收交付稿':'需要你的决定');
 text('question',s.notice||t?.question||'');text('alertStatus',s.notification);
 $('recovery').hidden=locked||s.status!=='RECONCILE'||!s.quarantineSha||!s.pending||s.deadline<=data.serverTime||s.calls>=c.maxCalls;
 if($('messageSha').dataset.tag!==s.pending?.tag){$('messageSha').value='';$('messageSha').dataset.tag=s.pending?.tag||''}
 const tr=s.continuity&&s.activeTools?.some(r=>['replace_source','create_source'].includes(r.tool))?null:s.testReceipt;
 $('testBanner').hidden=!tr;
 $('testBanner').className=tr?.status==='PASS'?'match':'mismatch';
 if(tr)text('testBanner',`隔离 ${c.target?.profiles||'unittest'} · ${tr.status}　候选 ${tr.draftSha.slice(0,12)}　${tr.status==='PASS'?'进程报告成功，仍须独立核查。':'本稿禁止导出。'}`);
 if(prevTicket!==t?.id){$('learnFeedback').checked=false;prevTicket=t?.id;$('answer').value=''}
 const waiting=locked||s.status!=='OWNER';
 const executing=t?.kind==='execute',patch=c.target?.kind==='patch';
 $('approval').hidden=!executing&&!t?.mergeApproval;$('approvalClock').hidden=!executing;$('execute').hidden=waiting||!executing;
 const score=s.assessment, matched=score?.fixture==='MATCH';
 $('assessment').hidden=!c.trial;
 $('assessment').className=matched?'match':'mismatch';
 text('assessment',matched?`样例复算一致 · 2/2 项　${score.ackCount} 次接单　${score.goalChecks} 次目标检查　${score.elapsedSeconds} 秒。未验证计费、通知实收或 S5。`:score?.fixture==='MISMATCH'?'样例复算不一致，已禁止写入。请保留记录并结束本轮。':'隔离验收证据不足，已禁止写入。请核对试验条件及原件。');
 text('preview',s.preview||'');text('proposal',executing?'候选指纹：'+t.proposal:'');
 text('execute',patch?'批准并导出补丁':c.target?.kind==='repo'?'批准并写入此文件':'批准并运行一次');
 text('draftTitle',patch?`候选文件 · ${s.changes?.length||0}/${Object.keys(c.target.files).length} 已修改`:!c.target?'交付稿':c.target.kind==='repo'?'候选文件 · '+c.target.file:'操作说明 · 非执行指令');
 text('download',patch?'下载 .patch':c.target?.kind==='repo'?'下载候选文本':'下载 Markdown');
 $('evidence').hidden=!s.result;$('result').replaceChildren();
 if(s.result&&!s.merged){entry('result','操作编号',s.result.tag);entry('result','结果 SHA-256',s.result.receipt.resultSha);entry('result','验证范围',patch?'补丁已通过 git apply --check 和导出回读。未应用。'+(tr?(c.treeWrite?'工作树变更保留在分支工作区，未提交。':'隔离测试仅覆盖所选文件。'):'未运行项目测试。'):s.result.receipt.readback?'已回读文件，不代表测试通过':'固定校验程序返回成功，仍需独立核验产物')}
 text('accept',t?.mergeApproval?'仅验收补丁，不合并':'确认交付');
 if(s.merged)entry('result','已合并至本地 '+s.merged.branch,`${s.merged.base.slice(0,12)} → ${s.merged.head.slice(0,12)} · 已回读，未推送`);
 $('approve').hidden=waiting||t?.kind!=='dispatch';$('accept').hidden=waiting||t?.kind!=='final';
 $('feedback').hidden=$('answer').hidden=waiting||!t||command||['budget','diagnosis'].includes(t.kind)||!!s.result||!!s.probe84||!!(s.repair84&&s.repair84.stage!=='VERIFIED')||!!c.trial;
 $('learnBox').hidden=$('feedback').hidden||!c.journey;
 $('pause').hidden=locked||s.status!=='RUNNING';$('resume').hidden=locked||s.status!=='PAUSED'||!!s.pending||!!s.amendment;
 $('stop').hidden=locked||!!s.pending&&s.status!=='RECONCILE';text('stop',c.adopt?'结束接管':'结束项目');
 showFiles(s);$('download').disabled=patch?!s.result?.receipt?.exported||!!c.patchPlan&&!readyPatch:!s.draft;
 for(const id of ['review','events','stats','policy','goalCheck'])$(id).replaceChildren();
 const policy=c.commandPolicy??s.commandPolicy;
 if(policy){
  const names={seconds:'单次时限（秒）',calls:'次数上限',output:'输出上限',network:'允许联网',enabled:'启用'};
  const details=typeof policy==='object'?Object.entries(policy).map(([k,v])=>`${Object.hasOwn(names,k)?names[k]:k}：${typeof v==='boolean'?(v?'是':'否'):JSON.stringify(v)}`).join(' · '):String(policy);
  entry('policy','动态命令 · 冻结策略',`${details} · 已执行 ${s.commandUsed??0} 次`);
 }
 if(s.commandPending)entry('stats','待处理命令',typeof s.commandPending==='string'?s.commandPending:JSON.stringify(s.commandPending));
 if(s.commandResults){
  const results=Array.isArray(s.commandResults)?s.commandResults:[s.commandResults];
  for(const result of results){
   const outcome=[];
   let detail='';
   if(result&&typeof result==='object'&&!Array.isArray(result)){
    const {status,exitCode,timedOut,...rest}=result;
    if(status!=null&&status!=='')outcome.push(`状态：${status}`);
    if(exitCode!=null)outcome.push(`退出码：${exitCode}`);
    if(typeof timedOut==='boolean')outcome.push(`超时：${timedOut?'是':'否'}`);
    if(Object.keys(rest).length)detail=JSON.stringify(rest);
   }else detail=typeof result==='string'?result:JSON.stringify(result);
   const preview=detail.length>512?detail.slice(0,512)+'…':detail;
   entry('stats','命令回执',[outcome.join(' · '),preview].filter(Boolean).join('\n'));
  }
 }
 for(const [k,v] of Object.entries(c.acs)){
  const r=verdict(s,k); entry('review',k+' · '+(r?.verdict||'待复核'),v+(r?'\n'+r.reason+(r.quote?'\n原文：'+r.quote:''):''));
 }
 for(const ev of [...s.events].reverse())entry('events',clock(ev.at),ev.text);
 entry('stats','单次 Agent 请求时限',`${c.requestMinutes} 分钟，不超过项目截止时间`);
 entry('stats','已登记请求',`${s.calls} / ${c.maxCalls} 次 · ${s.status==='RECONCILE'?'待核查':s.pending?'在途：'+phases[s.pending.phase]:states[s.status]}`);
 if(s.diagnostic){
  const d=s.diagnostic;
  entry('stats',`Codex 错误事件 · ${d.errorCount} 条`,'回执流 SHA-256：'+d.stdoutSha+(d.completedMessageSha?'\n待核查消息 SHA-256：'+d.completedMessageSha:''));
 }
 entry('stats','时限',new Date(s.deadline*1000).toLocaleString('zh-CN'));
 for(const [k,name] of [['supervisor','Supervisor'],['main','Main Agent']])entry('stats',name+' · '+labels[c[k]],(c[k+'Model']||'默认模型')+'\n'+(s.sessions[k]||'尚未确认会话'));
 const g=s.check;entry('goalCheck','周期',`每 ${c.interval} 分钟，下一安全步骤前检查`);
 if(g){entry('goalCheck',clock(g.at)+' · '+g.verdict,g.goal);entry('goalCheck','判断依据',g.evidence);entry('goalCheck','建议（不自动执行）',g.action)}else entry('goalCheck','首次检查','等待回复');
 if(c.target)entry('policy','冻结预设',describe(c.target));
 if(patch)entry('policy','补丁附加授权',`自动纠偏：${c.autoRework?(s.rework?'已用 1/1':'可用 1 次'):'关闭'} · 隔离测试：${c.isolatedTests?'开启':'关闭'}`);
 if(s.activeTools)entry('stats','本轮工具',s.activeTools.map(r=>r.tool+' '+(r.path||r.status||'')).join('\n'));
 if(c.treeWrite){entry('stats','开发分支','codex/'+c.target.tree);for(const round of s.workLog||[])entry('stats','工作树操作',round.map(r=>r.tool+(r.path?' '+r.path:'')+(r.status?' '+r.status:'')).join('\n'))}
 if(s.rework)entry('stats','自动纠偏 · 已退回一次',s.rework.action);
 if(s.recoveries?.length)entry('stats','人工对账重验',`${s.recoveries.length} 条 · 未重发`);
 if(s.waitingForCheck)entry('stats','等待定时复核',clock(s.nextCheck));
 entry('policy','派发',c.authority==='confirm'?'每次派单先确认':'授权内自动推进');entry('policy','限制',c.patchPlan?'仅限本次任务，核验后自动导出补丁，未授权应用或合并':c.limits||(c.target?'仅按冻结预设操作':'只处理提交的文本'));entry('policy','项目编号',s.id);
}
async function poll(){
 if(saving||closed)return;const n=++revision;
 try{const data=await api('view',{id:selected});if(n===revision){if(!ready)error('');render(data)}}catch(e){if(n!==revision)return;ready=false;$('health').className='';text('health','连接中断');$('start').disabled=true;error(e.message+' · 请检查本机服务，不要重复启动项目。')}
}
async function change(action,body){
 if(saving||!ready)return;saving=true;revision++;summary();error('');
 try{const data=await api(action,body);if(data.closed){closed=true;ready=false;text('health','服务已退出');$('health').className='';error('服务已退出，可以关闭此标签页。');return}
  if(action==='start'){form.reset();resetBudget();if(!preset){invalidateRepo();$('thread89').value='';$('repoPath').value=''}notebook.reset();for(const role of ['supervisor','main'])inputs[role].value=data.project.config[role];page(false);window.scrollTo(0,0)}
  render(data);
 }catch(e){error(e.message+' · 请先核对项目状态。')}finally{saving=false;summary();if(current)board812.renderBoard(current,current.id!==active)}
}
form.oninput=e=>{
 if(['minutes','maxCalls','interval'].includes(e.target.name))customBudget.add(e.target.name);
 if(e.target===inputs.authority)manualDispatch=inputs.authority.value==='confirm';
 if(e.target===inputs.continuous)preferContinuous=inputs.continuous.checked;
 if(e.target===inputs.mainModel)autoModel='';
 if(e.target===inputs.main&&autoModel){inputs.mainModel.value='';autoModel=''}if([$('adoptMode'),$('thread89'),inputs.supervisor,inputs.supervisorModel].includes(e.target))clear89();if(e.target===inputs.target){inputs.share.checked=inputs.treeWrite.checked=false;if(!preset)invalidateRepo()}if(e.target.id==='fileLimit'||['allowMerge','allowCreate','allowDocs','allowMove','allowDelete'].includes(e.target.name))inputs.treeWrite.checked=false;if(e.target!==inputs.consent)inputs.consent.checked=false;summary()};
$('sample').onclick=()=>{if((inputs.goal.value||inputs.criteria.value)&&!confirm('替换当前尚未提交的目标和验收条件？'))return;inputs.name.value='上线检查清单';inputs.goal.value='为第一次发布内部网页的团队编写一份可勾选的上线检查清单，使用 Markdown。';inputs.criteria.value='覆盖发布准备、上线验证和回滚三个阶段\n每项列出负责人角色和可核验的完成依据\n文末说明何时应停止发布';inputs.consent.checked=false;summary()};
form.onsubmit=e=>{e.preventDefault();if($('start').disabled)return;const cfg=Object.fromEntries(new FormData(form));if($('adoptMode').checked){if(!original89||!$('confirm89').checked||!([original89.uid,'codex://threads/'+original89.uid].includes($('thread89').value)))return error('请先检查并授权原对话');cfg.adopt={token:original89.token,confirm:true}}for(const k of ['maxCalls','minutes','interval','requestMinutes'])cfg[k]=Number(cfg[k]);
 for(const k of ['consent','desktop','share','paced','autoRework','isolatedTests','treeWrite','strict','autoRecover','continuous','allowMerge','allowCreate','allowDocs','allowMove','allowDelete','allowCommands'])cfg[k]=inputs[k].checked;
 if(!automatic())cfg.allowCommands=false;
 if(cfg.allowCommands){
  cfg.commandSeconds=Number($('commandSeconds').value);
  cfg.commandCalls=Number($('commandCalls').value);
  cfg.commandOutput=Number($('commandOutput').value);
  cfg.commandNetwork=$('commandNetwork').checked;
 }else for(const id of commandFields)delete cfg[id];
 if(cfg.adopt)cfg.strict=true;if(automatic()){if(!repo||repo.path!==$('repoPath').value){invalidateRepo();summary();return error('目录已变化，请重新检查。')}cfg.repository={token:repo.token,limit:Number($('fileLimit').value)};if(snapshotMode()){cfg.confirmSnapshot=$('confirmSnapshot').checked;if(cfg.adopt)cfg.privateHandoff=$('privateHandoff').checked}cfg.target='';cfg.historyPack=''}if(!cfg.strict)cfg.historyPack='';const memory=notebook.selection();if(memory)cfg.memory=memory;const journey=trail.selection();if(journey)cfg.journey=journey;change('start',{form:cfg,previous:active})};
$('probe').onclick=async()=>{
 if(!ready||closed||saving||$('probe').disabled)return;
 $('probe').disabled=true;
 text('desktopNote','正在测试，仅发送固定提示…');
 try{const result=await api('test-notification');text('desktopNote',result.message)}
 catch(e){text('desktopNote',e.message)}finally{$('probe').disabled=inputs.desktop.disabled}
};
$('create').onclick=()=>{page(true);inputs.consent.checked=false;summary()};
$('recover').onclick=()=>{
 const s=current,answer=$('messageSha').value.trim();
 if(!s?.quarantineSha||!s.pending||!/^[0-9a-f]{64}$/.test(answer))return error('请先独立核对并输入原消息摘要。');
 if(confirm(`已核对原 Codex 线程、请求及完整消息？仅离线重验第 ${s.calls} 轮，成功后保持暂停，不批准操作。`))
  change('control',{action:'recover',id:s.id,ticket:s.pending.tag,answer});
};
$('current').onclick=()=>{selected=active;page(false);poll()};$('history').onchange=e=>{selected=e.target.value||active;if(selected){page(false);poll()}};
$('recheck').onclick=()=>{
 const s=current,t=s.ticket;
 if(t?.kind==='execute'&&confirm('使用 1 次剩余请求让原 Supervisor 复核目标？可能计费。此操作不会批准执行。'))
  change('control',{action:'recheck',id:s.id,ticket:t.id,answer:t.proposal});
};
$('merge86').onclick=()=>{
 const s=current,t=s.ticket,target=s.config.target;
 if(!t?.mergeApproval)return;
 const name=prompt(`将提交已导出的改动并修改本地仓库 ${s.config.repository.name} 的 ${target.branch} 分支（基线 ${target.head.slice(0,12)}）。不会推送，失败不会自动回滚。\n文件：${s.changes.map(r=>r.path).join('、')}\n核对补丁后输入完整分支名确认：`);
 if(name===target.branch)change('control',{action:'merge',id:s.id,ticket:t.id,answer:t.mergeApproval});
};
$('execute').onclick=()=>{
 const s=current,t=s.ticket;
 if(!t||t.kind!=='execute'||!confirm((s.config.target.kind==='patch'?'仅在 OSAS 私有项目目录导出补丁，不修改仓库。':s.config.target.kind==='repo'?'将替换已审阅文件，不自动回滚。':'将运行一次固定作业，可能产生生产副作用；超时不代表取消。')+'\n根本目标：'+s.config.goal+'\n请确认目标未变，已独立核查权限、备份、停损及所有前置门禁。\n'+describe(s.config.target)))return;
 change('control',{action:'execute',id:s.id,ticket:t.id,answer:t.proposal});
};
function canDecideCommand(s,t){
 return ready&&!saving&&!closed&&s===current&&!!s?.id&&s.id===active&&s.id===selected&&s.status==='OWNER'&&
  t===s.ticket&&t?.kind==='command'&&!!t.id&&t.id===prevTicket;
}
$('commandApprove').onclick=()=>{
 const s=current,t=s?.ticket;
 if(!canDecideCommand(s,t))return;
 const detail=s.commandPending?JSON.stringify(s.commandPending):t.question;
 if(!confirm(`确认在只读快照沙箱执行一次此动态命令？\n项目：${s.config.name}\n票号：${t.id}\n${detail||''}`))return;
 if(canDecideCommand(s,t))change('control',{action:'command',id:s.id,ticket:t.id,answer:''});
};
$('commandDeny').onclick=()=>{
 const s=current,t=s?.ticket;
 if(canDecideCommand(s,t))change('control',{action:'deny',id:s.id,ticket:t.id,answer:''});
};
for(const action of ['approve','accept','feedback','stop','pause','resume'])$(action).onclick=()=>{
 if(action==='stop'&&!confirm(current.config.adopt?'结束接管并停止派发？保留原对话与已追加消息，已发请求无法撤回，记录将保留。':'停止本地推进？已发请求无法撤回，记录将保留。'))return;
 change('control',{action,id:current.id,ticket:current.ticket?.id,answer:$('answer').value,learn:action==='feedback'&&!!current.config.journey&&$('learnFeedback').checked});
};
$('download').onclick=async()=>{
 const s=current,patch=s.config.target?.kind==='patch';
 const content=patch?s.preview:s.draft;
 if(!content||patch&&!s.result?.receipt?.exported||s.config.patchPlan&&s.status!=='PATCH_READY')return;
 if(patch){
  const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(content));
  if(Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('')!==s.result.receipt.resultSha)return error('补丁摘要不匹配，请核对本机记录。');
 }
 const url=URL.createObjectURL(new Blob([content],{type:patch?'text/x-diff;charset=utf-8':'text/markdown;charset=utf-8'})),a=document.createElement('a');
 a.href=url;a.download=`OSAS-${s.id}.${patch?'patch':s.config.target?.kind==='repo'?'txt':'md'}`;a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
};
$('exit').onclick=()=>{if(confirm('退出本机服务？运行中的项目需要先暂停。'))change('exit',{})};
poll();setInterval(poll,1800);setInterval(tickApproval,500);
