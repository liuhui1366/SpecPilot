// Run against the SpecPilot tab in a dedicated Chromium debugging session.
import fs from 'node:fs/promises';
const endpoint=process.env.CDP_URL||'http://127.0.0.1:18245';
const page=(await (await fetch(endpoint+'/json/list')).json()).find(p=>p.type==='page'&&p.url.startsWith('http://127.0.0.1:8765/'));
if(!page)throw Error('Open the local SpecPilot page first');
const ws=new WebSocket(page.webSocketDebuggerUrl);
await new Promise((ok,fail)=>{ws.onopen=ok;ws.onerror=fail});
let seq=0;const pending=new Map();
ws.onmessage=e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id)}};
async function cdp(method,params={}){const id=++seq;const p=new Promise(ok=>pending.set(id,ok));ws.send(JSON.stringify({id,method,params}));const m=await p;if(m.error)throw Error(m.error.message);return m.result}
async function js(expression){const x=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(x.exceptionDetails)throw Error(x.exceptionDetails.exception?.description||x.exceptionDetails.text);return x.result.value}
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function wait(expr){for(let i=0;i<160;i++){if(await js(expr))return;await delay(400)}throw Error('Timeout: '+expr+' '+await js('el("message").textContent'))}
await cdp('Emulation.setDeviceMetricsOverride',{width:1280,height:880,deviceScaleFactor:1,mobile:false});
await js('localStorage.removeItem("specpilot.task")');
await cdp('Page.reload',{ignoreCache:true});await delay(900);
const scenes=[];
async function shot(title,caption,sec=9){await delay(220);const {data}=await cdp('Page.captureScreenshot',{format:'jpeg',quality:82});scenes.push({data,title,caption,sec})}
await shot('审查请求','以历史业务时钟解析“上周”，核查 DEMO 的待机电流。');
await js('el("policy").value="model";el("start").click()');await wait('!busy&&current?.phase==="ready"');
await shot('四个批次，三种处置','原始日志提供运行单编号，真实 4B 模型选择设备查询工具。');
await fs.writeFile(new URL('./console.jpg',import.meta.url),Buffer.from(scenes.at(-1).data,'base64'));
await js('document.querySelectorAll(".batch")[2].open=true;document.querySelectorAll(".batch")[2].scrollIntoView({block:"center"})');
if(await js('current.results[2].rows[0].log.temperature_c')!=='25')throw Error('Expected linked sensor at 25');
await shot('C01 · 缺失温度可从日志找回','沿 C01 找到 R-17，核对设备、批次与测量时间。传感器实测 25 °C。',11);
await js('document.querySelectorAll("#evidence details").forEach(d=>d.open=true);el("evidence").scrollIntoView({block:"center"})');
await shot('双侧证据','展开 A/B 原文和快照摘要，可独立核对测试条件与单位。',10);
await js('el("confirm").click()');await wait('!busy&&current.phase==="confirmed"');
const receipt=await js('current.ticket');
await js('el("draft").scrollIntoView({block:"center"})');
await shot('D01 · 人工确认复测','D 批次只有 85 °C 测量。确认后，Java 事务提交工单及记录编号。',10);
await cdp('Page.reload',{ignoreCache:true});await wait('typeof current!=="undefined"&&current?.phase==="confirmed"');
if(await js('current.ticket')!==receipt)throw Error('Receipt changed after reload');
await js('el("logs").value="conflict";el("start").click()');await wait('!busy&&current?.phase==="ready"');
await js('document.querySelectorAll(".batch")[2].open=true;document.querySelectorAll(".batch")[2].scrollIntoView({block:"center"})');
if(await js('current.results[2].status')!=='retest')throw Error('Expected C to require retest');
await shot('同一指令 · 实测偏离设定','R-17 设定 25 °C，传感器实测 31 °C。C 转为需复测，两种证据同时保留。',11);
await js('document.querySelectorAll("#trace details")[3].open=true;el("trace").scrollIntoView({block:"end"})');
await shot('工具轨迹','检查模型选择、传入的缺失记录、查回的证据、Token 用量和耗时。',9);
// Encode captured browser frames with caption overlays. One cluster per second.
const encoded=await js('('+async function(scenes){
 const canvas=document.createElement('canvas');canvas.width=1280;canvas.height=992;
 const ctx=canvas.getContext('2d');const chunks=[];
 const enc=new VideoEncoder({output:c=>{const bytes=new Uint8Array(c.byteLength);c.copyTo(bytes);let str='';for(let i=0;i<bytes.length;i+=8192)str+=String.fromCharCode(...bytes.slice(i,i+8192));chunks.push(btoa(str))},error:e=>{throw e}});
 enc.configure({codec:'vp8',width:1280,height:992,bitrate:900000,framerate:1});
 let t=0;
 for(const scene of scenes){
  const img=new Image();img.src='data:image/jpeg;base64,'+scene.data;await img.decode();
  ctx.drawImage(img,0,0);ctx.fillStyle='#173e36';ctx.fillRect(0,880,1280,112);
  ctx.fillStyle='#d5eb9f';ctx.font='bold 24px Microsoft YaHei';ctx.fillText(scene.title,40,921);
  ctx.fillStyle='white';ctx.font='20px Microsoft YaHei';ctx.fillText(scene.caption,40,959);
  for(let k=0;k<scene.sec;k++){const f=new VideoFrame(canvas,{timestamp:t++*1000000,duration:1000000});enc.encode(f,{keyFrame:true});f.close();await enc.flush()}
 }
 enc.close();return chunks;
}.toString()+')('+JSON.stringify(scenes)+')');
function elem(id,body){
 const bytes=Buffer.isBuffer(body)?body:Buffer.concat(body);let n=1;
 while(bytes.length>=2**(7*n)-1)n++;
 const size=Buffer.alloc(n);size.writeUIntBE(bytes.length,n-n,n);size[0]|=1<<(8-n);
 return Buffer.concat([Buffer.from(id,'hex'),size,bytes]);
}
function uint(v){const b=Buffer.alloc(4);b.writeUInt32BE(v);return b}
const str=s=>Buffer.from(s);
const head=elem('1a45dfa3',[elem('4286',uint(1)),elem('42f7',uint(1)),elem('42f2',uint(4)),elem('42f3',uint(8)),elem('4282',str('webm')),elem('4287',uint(2)),elem('4285',uint(2))]);
const dur=Buffer.alloc(8);dur.writeDoubleBE(encoded.length*1000);
const info=elem('1549a966',[elem('2ad7b1',uint(1000000)),elem('4489',dur),elem('4d80',str('SpecPilot')),elem('5741',str('SpecPilot'))]);
const track=elem('1654ae6b',[elem('ae',[elem('d7',uint(1)),elem('73c5',uint(1)),elem('83',uint(1)),elem('86',str('V_VP8')),elem('23e383',uint(1000000000)),elem('e0',[elem('b0',uint(1280)),elem('ba',uint(992))])])]);
const clusters=encoded.map((b,i)=>elem('1f43b675',[elem('e7',uint(i*1000)),elem('a3',Buffer.concat([Buffer.from([129,0,0,128]),Buffer.from(b,'base64')]))]));
await fs.writeFile(new URL('./demo.webm',import.meta.url),Buffer.concat([head,elem('18538067',[info,track,...clusters])]));
console.log('Verified browser interactions and encoded '+encoded.length+' seconds');
ws.close();

