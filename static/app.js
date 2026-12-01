const el=id=>document.getElementById(id);
const labels={pass:'通过',review:'待复核',pending:'待补证',retest:'需复测',compare:'对比规范',scan:'检索记录',decide:'选择工具',clarify:'待澄清',ready:'待确认',confirmed:'已建单',new_fail:'原通过，新版超限',still_fail:'两版均超限',different_condition:'条件不匹配',unknown:'证据不足',now_pass:'新版通过'};
const escapeHTML=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let current=null,busy=false;
async function api(path,body){
 const r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await r.json(); if(!r.ok)throw Error(data.error);return data;
}
async function historyList(){
 const rows=await api('/api/tasks');el('history').innerHTML='<option value="">历史任务</option>'+rows.map(r=>'<option value="'+r.id+'">'+escapeHTML(labels[r.phase])+' · '+r.id.slice(0,8)+'</option>').join('');
}
function renderRecord(r){
 const header=[r.record.record_id,r.record.date,r.record.current,(r.record.temperature_c||'未知')+' °C',(r.record.vdd_v||'未知')+' V'].join(' · ');
 const types={raw:'原始测试日志',sensor:'传感器实测',setpoint:'设备设定值',link:'运行单关联',missing:'证据缺失',unlinked:'关联失败',conflict:'实测冲突',stop:'调查结束',routing:'路由依据',risk:'核验触发条件'};
 const chain=(r.chain||[]).map(e=>'<li><b>'+escapeHTML(types[e.kind]||e.kind)+'</b> · '+escapeHTML(e.source)+'<br>'+escapeHTML(e.text)+'</li>').join('');
 const missing=[!r.record.temperature_c?'温度':'',!r.record.vdd_v?'电压':''].filter(Boolean);
 const reason=missing.length?'原始记录缺少'+missing.join('和')+'。':'原始测量条件完整。';
 return '<div class="item"><b>'+escapeHTML(header)+'</b><br>'+reason+
   (chain?'<ol>'+chain+'</ol>':r.log?'<pre>'+escapeHTML(JSON.stringify(r.log))+'</pre>':'')+
   '<strong>'+escapeHTML(labels[r.status])+'</strong> · '+escapeHTML(r.reason)+'</div>';
}
function show(s){
 current=s;localStorage.setItem('specpilot.task',s.id);
 const active=['compare','scan','decide'].includes(s.phase);
 el('phase').textContent=labels[s.phase];el('resume').hidden=!active;el('clarify').hidden=s.phase!=='clarify';
 el('propose').hidden=s.phase!=='clarify'||!['model','hybrid'].includes(s.policy);
 if(s.proposal&&s.phase==='clarify'){
   if(s.proposal.request)el('request').value=s.proposal.request;
   const note=s.proposal.review_note?' 模型提示另行核对「'+s.proposal.review_note+'」。':'';
   el('message').textContent=s.proposal.unresolved||('原始指令：'+s.request+'。'+note+' 确认后仅按输入框中的范围执行。');
 }
 el('results').innerHTML=s.results.map(b=>'<details class="batch"><summary><b>批次 '+escapeHTML(b.batch)+'</b><span class="status s-'+b.status+'">'+labels[b.status]+'</span>　<small>'+b.rows.length+' 条记录</small></summary>'+b.rows.map(renderRecord).join('')+'</details>').join('')||'<div class="empty">'+(s.phase==='clarify'?'请补全型号 DEMO、Rev. A 到 Rev. B、日期范围和待机电流测试项。日期可写“上周”或“2026-11-16至2026-11-22”。':s.phase==='ready'?'当前范围内没有匹配的测量记录。':'审查进行中，结果将随任务更新。')+'</div>';
 el('evidence').innerHTML=s.trace.length?'<h3>规范证据</h3>'+['before','after'].map(k=>{const x=s.spec[k];return '<details><summary>'+escapeHTML(x.document)+' · '+escapeHTML(x.parameter)+' · '+escapeHTML(x.value)+'</summary><pre>'+escapeHTML(x.quote)+'\nSHA-256 '+escapeHTML(x.chunk_id)+'</pre></details>'}).join(''):'';
 const retest=s.results.filter(b=>b.status==='retest').map(b=>b.batch);
 el('draft').innerHTML=s.ticket?'<h3>复测工单</h3><div class="item ticket">'+escapeHTML(s.ticket)+'</div>':retest.length?'<h3>复测草稿</h3><p>批次 '+escapeHTML(retest.join('、'))+' · '+escapeHTML(s.spec.after.condition)+'</p><button id="confirm">确认并创建工单</button>':'';
 if(el('confirm'))el('confirm').onclick=()=>action(async()=>show(await api('/api/tasks/'+s.id+'/confirm',{})));
 const lookups=s.trace.filter(e=>['lookup_raw_log','lookup_equipment_run'].includes(e.tool)).length;
 el('trace').innerHTML=s.trace.length?'<h3>执行轨迹</h3><small>证据查询 '+lookups+' 次 · 模型调用 '+Number(s.calls||0)+' 次 · '+Number(s.tokens||0)+' Token</small>'+s.trace.map(x=>'<details><summary>'+escapeHTML(x.tool)+'　<small>'+x.ms+' ms</small></summary><pre>'+escapeHTML(JSON.stringify(x,null,2))+'</pre></details>').join(''):'';
}
async function loop(){while(['compare','scan','decide'].includes(current.phase))show(await api('/api/tasks/'+current.id+'/step',{}))}
async function action(fn){
 if(busy)return;busy=true;el('message').textContent='';document.querySelectorAll('button,select').forEach(x=>x.disabled=true);
 try{await fn();await historyList()}catch(e){el('message').textContent=e.message}finally{busy=false;document.querySelectorAll('button,select').forEach(x=>x.disabled=false)}
}
el('start').onclick=()=>action(async()=>{show(await api('/api/tasks',{request:el('request').value,policy:el('policy').value,logs:el('logs').value}));await loop()});
el('resume').onclick=()=>action(loop);
el('propose').onclick=()=>action(async()=>show(await api('/api/tasks/'+current.id+'/propose',{})));
el('clarify').onclick=()=>action(async()=>{show(await api('/api/tasks/'+current.id+'/clarify',{request:el('request').value}));await loop()});
async function openTask(id){const s=await api('/api/tasks/'+id);el('request').value=s.request;el('policy').value=s.policy;el('logs').value=s.logs_mode||'available';show(s)}
el('history').onchange=e=>{if(e.target.value)action(()=>openTask(e.target.value))};
action(async()=>{const id=localStorage.getItem('specpilot.task');if(id){const rows=await api('/api/tasks');if(rows.some(r=>r.id===id))await openTask(id)}});

