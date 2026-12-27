import {need,validateExpected,sourceFor,validateObservation,sha256,pngBytes,candidate} from "./capture-core.js";
import {inspectVisiblePage} from "./guard.js";
const $=id=>document.getElementById(id);
let approved=null, expectedHash=null, captureContext=null, screen=null, screenUrl=null, rawTable=null, rowBoxes=[],colBoxes=[],busy=false, fileVersion=0;
const status=t=>{$("status").textContent=t;};
const controls=["state","page","pages","total","zero","scope","privacy"];
function revokeScreen(){
  if(screenUrl)URL.revokeObjectURL(screenUrl);
  screenUrl=null;screen=null;
  $("preview").removeAttribute("src");
  $("screen-area").hidden=true;
  $("screen-ok").checked=false;
}
function clearTable(){
  rawTable=null;rowBoxes=[];colBoxes=[];
  $("table-wrap").replaceChildren();$("columns").replaceChildren();
  $("table-area").hidden=true;
  $("tsv").value="";$("tsv").hidden=true;
}
function clearCapture(message){
  captureContext=null;revokeScreen();clearTable();
  $("source-review-area").hidden=true;$("source-ok").checked=false;$("source-preview").textContent="";
  if(message)status(message);
  buttons();
}
function buttons(){
  // Prevent approval/observation changes while asynchronous capture/export is in flight.
  for(const id of [...controls,"expected","screen-ok","source-ok","select-all","clear-all","make-tsv"])$(id).disabled=busy;
  for(const box of [...rowBoxes,...colBoxes])box.disabled=busy;
  const ready=Boolean(approved&&$("scope").checked&&$("privacy").checked&&!busy);
  $("probe").disabled=!ready;
  $("capture").disabled=!ready;
  $("save-json").disabled=!ready||!captureContext||!$("source-ok").checked;
  $("save-png").disabled=!ready||!screen||!$("screen-ok").checked||!$("source-ok").checked;
}
function observation(){
  return validateObservation({state:$("state").value,page:$("page").value,pages:$("pages").value,total:$("total").value,
    zeroConfirmed:$("zero").checked,scopeConfirmed:$("scope").checked});
}
function parseExpectedText(text){
  // Strict flat JSON binding. Reject duplicate keys rather than accept last-wins.
  const seen=new Set();
  for(const m of text.matchAll(/"(?:\\.|[^"\\])*"/g)){
    if(/^\s*:/.test(text.slice(m.index+m[0].length))){
      const k=JSON.parse(m[0]);need(!seen.has(k),"任务文件出现重复键");seen.add(k);
    }
  }
  return validateExpected(JSON.parse(text));
}
$("expected").addEventListener("change",async()=>{
  const version=++fileVersion;
  approved=null;expectedHash=null;clearCapture("正在核对任务文件……");
  $("scope").checked=false;$("privacy").checked=false;
  $("binding").replaceChildren();
  try{
    const f=$("expected").files[0];need(f&&f.name==="expected.json"&&f.size>0&&f.size<=16384,"请选择本次 expected.json 文件（不接受其他资料）");
    const bytes=await f.arrayBuffer();
    const decoded=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
    const parsed=parseExpectedText(decoded),hash=await sha256(bytes);
    if(version!==fileVersion)return;
    approved=parsed;expectedHash=hash;
    const pairs=[["运行",approved.run_id],["事项",approved.matter_id],["主体",approved.name],
      ["企业代码",approved.entity_identifier||"无（自然人身份须人工核对）"],["类别",approved.category],
      ["期间",approved.start_date+" 至 "+approved.end_date],["核准来源","https://"+approved.site],["文件 SHA256",expectedHash]];
    for(const [k,v] of pairs){
      const dt=document.createElement("dt"),dd=document.createElement("dd");dt.textContent=k;dd.textContent=v;
      $("binding").append(dt,dd);
    }
    status("任务已绑定。核对当前网页及实际查询条件后勾选两项确认。");
  }catch(e){
    if(version!==fileVersion)return;
    approved=null;expectedHash=null;status("绑定失败："+(e instanceof SyntaxError?"非法 JSON":e.message));
  }
  buttons();
});
for(const id of controls)$(id).addEventListener("change",()=>clearCapture("观察条件已改变。旧候选已清空，请重新预检当前页。"));
$("screen-ok").addEventListener("change",buttons);
$("source-ok").addEventListener("change",buttons);
function sameContext(a,b){
  return a.tabId===b.tabId&&a.windowId===b.windowId&&a.rawUrl===b.rawUrl;
}
async function active(){
  const list=await chrome.tabs.query({active:true,currentWindow:true});
  need(list.length===1&&Number.isInteger(list[0].id)&&typeof list[0].url==="string","没有当前活动标签授权；请在网页上点击扩展图标");
  const t=list[0],source=sourceFor(t.url,approved);
  return {tabId:t.id,windowId:t.windowId,rawUrl:t.url,source};
}
async function stablePage(mode,context){
  const before=await active();
  if(context)need(sameContext(before,context),"当前标签或导航已变化；请重新核对并取证");
  let result;
  try{
    const r=await chrome.scripting.executeScript({target:{tabId:before.tabId,frameIds:[0]},func:inspectVisiblePage,args:[mode]});
    need(r.length===1&&r[0].frameId===0&&r[0].result,"顶层页面检查没有有效结果");
    result=r[0].result;
  }catch(e){throw new Error("无法检查当前页；不允许截图、读取或导出（可能权限不足或页面变化）");}
  const after=await active();need(sameContext(before,after),"标签或导航发生变化，已放弃");
  need(result.allowed===true,"拒绝读取或截图： "+result.reason);
  return {context:before,scan:result};
}
function requireReady(){
  need(approved&&expectedHash,"未选择批准任务");
  need($("scope").checked&&$("privacy").checked,"必须明确本页范围与可见区域隐私确认");
  return observation();
}
function assess(obs,scan){
  if(scan.visible_error)need(obs.state==="unknown"||obs.state==="error","检测到可见错误；不得标记有结果或零条");
  if(obs.state==="explicit_zero")need(scan.zero_indicator===true,"未检测到可见明确零命中提示；不能作为零条记录");
}
async function guarded(work){
  if(busy)return;
  busy=true;buttons();
  try{await work();}
  catch(e){clearCapture("未取得候选："+(e.message||"操作失败")+"。不代表查无。");}
  finally{busy=false;buttons();}
}
function renderTable(table,scan){
  clearTable();
  if(!table||!table.rows.length)return;
  rawTable={...table,viewport:scan.viewport,observed_at:new Date().toISOString()};
  const columns=Math.max(...table.rows.map(r=>r.cells.length));
  for(let c=0;c<columns;c++){
    const label=document.createElement("label"),box=document.createElement("input");
    box.type="checkbox";colBoxes.push(box);label.append(box,document.createTextNode("第"+(c+1)+"列"));$("columns").append(label);
  }
  const grid=document.createElement("table"),tbody=document.createElement("tbody");grid.append(tbody);
  table.rows.forEach((r,i)=>{
    const tr=document.createElement("tr"),td=document.createElement("td"),box=document.createElement("input");
    box.type="checkbox";box.setAttribute("aria-label","选择第"+(i+1)+"行");rowBoxes.push(box);td.append(box);tr.append(td);
    for(const val of r.cells){
      const cell=document.createElement(r.header?"th":"td");
      cell.textContent=val===null?"[省略]":val;tr.append(cell);
    }
    tbody.append(tr);
  });
  $("table-wrap").append(grid);$("table-area").hidden=false;
}
$("select-all").addEventListener("click",()=>[...rowBoxes,...colBoxes].forEach(x=>x.checked=true));
$("clear-all").addEventListener("click",()=>[...rowBoxes,...colBoxes].forEach(x=>x.checked=false));
function selectedTable(){
  if(!rawTable)return null;
  const columns=colBoxes.flatMap((x,i)=>x.checked?[i]:[]);
  const rows=rawTable.rows.flatMap((row,i)=>rowBoxes[i]?.checked?[{
    candidate_row:i+1,header:row.header,
    cells:columns.map(c=>({column:c+1,text:row.cells[c]??null}))}]:[]);
  if(!columns.length||!rows.length)return null;
  return {kind:rawTable.kind,rows,omitted_cells:rawTable.omitted_cells,bounded:rawTable.bounded,
    viewport:rawTable.viewport,observed_at:rawTable.observed_at,complete:false,verified:false};
}
$("make-tsv").addEventListener("click",()=>{
  const choice=selectedTable();
  if(!choice){status("先明确选择所需行与列。");return;}
  $("tsv").value=choice.rows.map(r=>r.cells.map(c=>c.text??"").join("\t")).join("\n");
  $("tsv").hidden=false;$("tsv").focus();$("tsv").select();
  status("已生成选定候选的纯文本；可手工复制到 intake，再核对实际列序和字段。");
});
function anchorContext(context,scan,obs){
  if(captureContext)need(sameContext(captureContext,context),"当前页面已变化；旧候选作废，请重新预检");
  captureContext={...context,scan,obs,started:new Date().toISOString()};
  $("source-preview").textContent=(context.source.url||context.source.origin+"（完整路径省略）")+" / "+context.source.source_state+"。无法由扩展证明真实来源；待人工复核。";
  $("source-review-area").hidden=false;$("source-ok").checked=false;
}
$("probe").addEventListener("click",()=>guarded(async()=>{
  const obs=requireReady();
  clearCapture("预检当前页……");
  const x=await stablePage("table");
  assess(obs,x.scan);
  anchorContext(x.context,x.scan,obs);renderTable(x.scan.table,x.scan);
  status("预检通过（仅已检查顶层可见界面，不证明认证）。\n"+
    (x.scan.table?.rows?.length?"找到有限选定表格候选，请核对并选择行列。":"未取得选定可见表格；如需要，先在网页选中表格内文本，再打开扩展。")+
    "\n来源："+(x.context.source.url||x.context.source.origin+"（路径省略，待核）")+
    "\n"+x.context.source.source_state);
}));
$("capture").addEventListener("click",()=>guarded(async()=>{
  const obs=requireReady();
  revokeScreen();
  const x=await stablePage("guard",captureContext);
  assess(obs,x.scan);
  if(!captureContext)anchorContext(x.context,x.scan,obs);
  const before=await active();need(sameContext(before,x.context),"标签或导航已变化；拒绝截图");
  let data;
  try{data=await chrome.tabs.captureVisibleTab(before.windowId,{format:"png"});}
  catch{throw new Error("无法捕获当前可见标签（权限不足或标签已切换）");}
  const after=await stablePage("guard",before);assess(obs,after.scan);
  need(JSON.stringify(x.scan.viewport)===JSON.stringify(after.scan.viewport),"截图期间视口发生变化；已丢弃");
  // Do not expose image until post-check passed; no network requests, no hidden screenshot.
  const bytes=pngBytes(data),digest=await sha256(bytes);
  const filename="lzt-viewport-"+approved.run_id+"-"+Date.now()+".png";
  screen={bytes,record:{name:filename,bytes:bytes.length,sha256:digest,
    viewport:x.scan.viewport,captured_at:new Date().toISOString(),kind:"VISIBLE_VIEWPORT_PNG_ONLY",complete:false,verified:false}};
  screenUrl=URL.createObjectURL(new Blob([bytes],{type:"image/png"}));
  $("preview").src=screenUrl;$("screen-area").hidden=false;$("screen-ok").checked=false;
  status("已取得可见区域 PNG 候选。请人工检查预览，确认后才可下载。\n不证明完整网页或真实登录。");
}));
function localDownload(blob,filename){
  const href=URL.createObjectURL(blob);
  const a=document.createElement("a");a.href=href;a.download=filename;
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(href),120000);
}
$("save-png").addEventListener("click",()=>{
  // Second explicit human click; no downloads API or persistent state.
  if(!screen||!$("screen-ok").checked||!$("source-ok").checked||!$("scope").checked||!$("privacy").checked)return;
  localDownload(new Blob([screen.bytes],{type:"image/png"}),screen.record.name);
  status("已触发浏览器本地下载，是否最终保存请在本机确认。");
});
$("save-json").addEventListener("click",()=>guarded(async()=>{
  const obs=requireReady();need(captureContext&&$("source-ok").checked,"尚未预检或确认本地来源预览");
  const current=await stablePage("guard",captureContext);assess(obs,current.scan);
  need(JSON.stringify(obs)===JSON.stringify(captureContext.obs),"观察条件已改变");
  const shot=screen&&$("screen-ok").checked?{...screen.record,download_completion_verified:false}:null;
  const data=candidate(approved,expectedHash,captureContext.source,obs,captureContext.scan,selectedTable(),shot,captureContext.started);
  const filename="lzt-sidecar-"+approved.run_id+"-"+Date.now()+".json";
  localDownload(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}),filename);
  status("已触发本地 JSON 下载（不是 result.json）。请核对实际保存的PNG/官方原件，在 intake 继续人工复核。");
}));
window.addEventListener("unload",()=>{if(screenUrl)URL.revokeObjectURL(screenUrl);});
buttons();

