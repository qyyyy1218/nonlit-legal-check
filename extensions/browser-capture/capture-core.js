/* Local pure helpers, no network, no storage. */
export const VERSION="0.1.0";
const BINDING_KEYS=["matter_id","subject_id","name","category","start_date","end_date","site","run_id"];
const USCC_ALPHABET="0123456789ABCDEFGHJKLMNPQRTUWXY";
const USCC_WEIGHTS=[1,3,9,27,19,26,16,17,20,29,25,13,8,24,10,30,28];
export function need(ok,message){if(!ok)throw new Error(message);}
function normalizedText(s,max=256){
  return typeof s==="string" && s.length>0 && s.length<=max && s.trim()===s && !/[\u0000-\u001f\u007f-\u009f]/u.test(s);
}
export function checkDate(s){
  need(typeof s==="string" && /^\d{4}-\d\d-\d\d$/.test(s),"无效日期");
  const t=Date.parse(s+"T00:00:00Z");
  need(Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===s,"无效日期");
}
function validHost(s){
  return typeof s==="string" && s.length<=253 && /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(s);
}
function validCode(s,site){
  if(site.endsWith(".example"))return /^DEMO-[A-Za-z0-9_-]{1,64}$/.test(s);
  if(typeof s!=="string"||!/^[0-9ABCDEFGHJKLMNPQRTUWXY]{18}$/.test(s))return false;
  const sum=[...s.slice(0,17)].reduce((a,c,i)=>a+USCC_ALPHABET.indexOf(c)*USCC_WEIGHTS[i],0);
  return s[17]===USCC_ALPHABET[(31-sum%31)%31];
}
export function validateExpected(obj){
  need(obj&&typeof obj==="object"&&!Array.isArray(obj),"请选择批准任务 expected.json");
  const allow=[...BINDING_KEYS,...(Object.hasOwn(obj,"entity_identifier")?["entity_identifier"]:[])];
  need(Object.keys(obj).length===allow.length&&allow.every(k=>Object.hasOwn(obj,k)),"任务文件字段不符，拒绝其余字段及凭证");
  for(const k of ["matter_id","subject_id","run_id"])need(typeof obj[k]==="string"&&/^[A-Za-z0-9_-]{1,64}$/.test(obj[k]),"任务或运行ID无效");
  for(const k of ["name","category"])need(normalizedText(obj[k]),"主体/类别无效");
  need(validHost(obj.site),"核准站点应为无端口的精确官方主机名");
  checkDate(obj.start_date);checkDate(obj.end_date);
  need(obj.start_date<=obj.end_date,"任务期间逆序");
  if(Object.hasOwn(obj,"entity_identifier"))need(validCode(obj.entity_identifier,obj.site),"企业代码无效");
  return Object.freeze(Object.fromEntries(allow.map(k=>[k,obj[k]])));
}
export function sourceFor(raw,expected){
  const u=new URL(raw);
  need(u.protocol==="https:"&&!u.username&&!u.password&&u.port===""&&u.origin==="https://"+expected.site,"当前标签与批准的精确 HTTPS 站点不符");
  // Never export raw path if it could include a token, personal id, or unsupported encoded path.
  const path=u.pathname;
  const suspicious=/(?:^|\/)(?:token|session|credential|password|secret|auth|oauth|callback|ticket|sso|login)(?:[\/._-]|$)/i.test(path)
    || path.split("/").some(x=>x.length>64 || /[0-9A-Za-z_-]{32,}/.test(x)
      || /(?:1[3-9]\d{9}|\d{17}[\dXx]|\d{15})/.test(x)
      || /(?:token|session(?:id)?|credential|password|secret|auth(?:entication)?|oauth|ticket|sso|login|api[-_]?key|bearer|jwt)/i.test(x)
      || x.includes("@"));
  // Encoded and unrecognized punctuation paths fail the allowlist below; do not decode or export them.
  // This is a conservative heuristic, not a guarantee that arbitrary public-looking URLs are anonymous.
  const safe=/^\/[A-Za-z0-9._~/-]*$/.test(path)&&path.length<=384&&!path.includes("//")
    &&!path.split("/").some(x=>x==="."||x==="..")&&!suspicious;
  return Object.freeze({origin:u.origin,url:safe?u.origin+path:null,
    source_state:!safe?"PATH_REDACTED_REVIEW":u.search||u.hash?"QUERY_OR_FRAGMENT_OMITTED_REVIEW":"PATH_ONLY_REVIEW",
    query_or_fragment_omitted:Boolean(u.search||u.hash),path_omitted:!safe,
    verified:false});
}
function toIntegerOrNull(s,min,max,label){
  if(s===""||s===null)return null;
  need(typeof s==="string"&&/^\d{1,9}$/.test(s),label+"应为整数或留空");
  const n=Number(s);need(Number.isInteger(n)&&n>=min&&n<=max,label+"超出范围");return n;
}
export function validateObservation(raw){
  const states=["results","partial","explicit_zero","unknown","error"];
  need(states.includes(raw.state),"请选择实际观察状态");
  const page=toIntegerOrNull(raw.page,1,100000,"页号");
  const pages=toIntegerOrNull(raw.pages,1,100000,"总页数");
  const total=toIntegerOrNull(raw.total,0,100000000,"页面显示总条数");
  need(page===null||pages===null||page<=pages,"页号超过显示总页数");
  if(raw.state==="explicit_zero"){
    need(total===0&&raw.zeroConfirmed===true,"明确零条必须来自实际提交后的可见零命中且由本人确认");
  }else if(raw.state==="results"){
    need(total===null||total>0,"有结果状态不能输入零条");
  }
  return Object.freeze({state:raw.state,page,pages,total,zero_confirmed:raw.state==="explicit_zero",
    scope_confirmed:raw.scopeConfirmed===true,manual_observation_only:true,verified:false});
}
export async function sha256(bytes){
  const digest=await crypto.subtle.digest("SHA-256",bytes);
  return [...new Uint8Array(digest)].map(b=>b.toString(16).padStart(2,"0")).join("");
}
export function pngBytes(dataUrl){
  need(typeof dataUrl==="string"&&dataUrl.startsWith("data:image/png;base64,"),"截图不是PNG");
  need(dataUrl.length<=28*1024*1024,"截图超出本地大小限制");
  const raw=atob(dataUrl.slice("data:image/png;base64,".length));
  const bytes=Uint8Array.from(raw,x=>x.charCodeAt(0));
  need(bytes.length>=24&&bytes.slice(0,8).every((b,i)=>b===[137,80,78,71,13,10,26,10][i]),"无效PNG");
  return bytes;
}
export function candidate(binding,expectedHash,source,observation,scan,table,screenshot,started){
  need(scan&&scan.allowed===true,"敏感或无法核验页面不可导出");
  need(/^[0-9a-f]{64}$/.test(expectedHash),"任务文件SHA无效");
  need(observation&&observation.scope_confirmed,"必须确认当前查询属于所选批准任务；否则不取证");
  return {schema:"lzt-browser-viewport-sidecar-v1",extension_version:VERSION,
    binding,expected_sha256:expectedHash,source,observation,
    capture_started_at:started,capture_recorded_at:new Date().toISOString(),
    viewport:scan.viewport,table:table||null,screenshot:screenshot||null,
    status:"CANDIDATE_PENDING_HUMAN_REVIEW",verified:false,legal_conclusion:null,
    notices:["本地用户确认候选：不能证明登录成功、截图对应真实官方记录、完整页面或完整分页。",
      "PNG仅当前可见区域，非PDF原件。表格仅有限可见选定文本，不能充当完整结果行。",
      "明确零条亦仅人工观察待核，初始空白/验证码/失败/局部内容不构成查无。",
      "此文件不是 a4 result.json，须在当前项目 intake 手工复核/补录、保留官方原件。"]};
}

