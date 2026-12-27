/* Function serialized by chrome.scripting.executeScript: self-contained. 
   No form values, attributes containing secrets, storage, network, iframe traversal or page mutation. */
export function inspectVisiblePage(mode){
  const maxWidth=Math.max(0,window.innerWidth|0), maxHeight=Math.max(0,window.innerHeight|0);
  const viewport={width:maxWidth,height:maxHeight,scroll_x:Math.round(window.scrollX),scroll_y:Math.round(window.scrollY),device_pixel_ratio:window.devicePixelRatio||1};
  const reject=(reason)=>({allowed:false,reason,viewport});
  const limit=1200;
  const isVis=(e)=>{
    if(!e||!(e instanceof Element)||e.hidden)return false;
    for(let n=e;n&&n instanceof Element;n=n.parentElement){
      const cs=getComputedStyle(n);
      if(n.hidden||cs.display==="none"||cs.visibility!=="visible"||Number(cs.opacity)<=0||cs.contentVisibility==="hidden"||n.getAttribute("aria-hidden")==="true")return false;
    }
    return [...e.getClientRects()].some(r=>r.width>1&&r.height>1&&r.right>0&&r.bottom>0&&r.left<maxWidth&&r.top<maxHeight);
  };
  const inside=(r,b)=>r.left>=b.left-1&&r.top>=b.top-1&&r.right<=b.right+1&&r.bottom<=b.bottom+1;
  const clipped=(rect,node)=>{
    if(!inside(rect,{left:0,top:0,right:maxWidth,bottom:maxHeight}))return true;
    for(let n=node;n&&n instanceof Element;n=n.parentElement){
      const c=getComputedStyle(n);
      if([c.overflowX,c.overflowY,c.overflow].some(x=>["hidden","clip","auto","scroll"].includes(x))
        && !inside(rect,n.getBoundingClientRect()))return true;
    }
    const x=Math.max(0,Math.min(maxWidth-1,(rect.left+rect.right)/2));
    const y=Math.max(0,Math.min(maxHeight-1,(rect.top+rect.bottom)/2));
    const hit=document.elementFromPoint(x,y);
    return !hit||!(node.contains(hit)||hit.contains(node));
  };
  const ownText=(root,cap=256)=>{
    // Only text nodes whose rendered rectangles are fully exposed in the viewport.
    if(!isVis(root))return "";
    let result="",walked=0;
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    while(walker.nextNode()){
      if(++walked>limit)break;
      const node=walker.currentNode,p=node.parentElement;
      if(!p||!isVis(p)||p.closest("script,style,noscript,textarea,input,select,option,button,[contenteditable=true]"))continue;
      const range=document.createRange();range.selectNodeContents(node);
      const rects=[...range.getClientRects()].filter(x=>x.width>0&&x.height>0);
      if(!rects.length||rects.some(r=>clipped(r,p)))continue;
      result+=(result?" ":"")+node.nodeValue.replace(/[\r\n\t ]+/g," ").trim();
      if(result.length>=cap)return result.slice(0,cap);
    }
    return result.trim().slice(0,cap);
  };
  // Path only; we do not read query, hash, field values, or storage.
  if(location.protocol!=="https:")return reject("HTTPS_REQUIRED");
  if(/(?:^|\/)(?:login|signin|sign-in|auth|oauth|sso|cas|captcha|challenge|verify|callback|password)(?:[\/._-]|$)/i.test(location.pathname))
    return reject("AUTH_OR_CHALLENGE_PATH");
  // Password/OTP field presence is sufficient, even if collapsed. Never read its value.
  if(document.querySelector("input[type=password],input[autocomplete=one-time-code],input[autocomplete=current-password],input[autocomplete=new-password]"))
    return reject("PASSWORD_OR_OTP_FIELD_PRESENT");
  // Conservative: no frames/object content can be verified safely by this top-frame inspection.
  if([...document.querySelectorAll("iframe,frame,object,embed")].some(isVis))
    return reject("VISIBLE_FRAME_UNINSPECTED");
  const controls=[...document.querySelectorAll("input,textarea,button,[role=button],form,[data-sitekey],[contenteditable=true],img,[aria-label]")];
  if(controls.length>limit)return reject("PAGE_TOO_COMPLEX");
  const authMarker=/(?:captcha|recaptcha|hcaptcha|geetest|challenge|password|passwd|one.?time.?code|login|signin|sms.?code|验证码|安全验证|人机验证|滑块|拖动验证|图形验证|密码|扫码登录|手机登录|账号登录|短信登录|实名认证)/i;
  for(const e of controls){
    if(!isVis(e))continue;
    if(e.matches("input[type=password],input[autocomplete=one-time-code],input[autocomplete=current-password],input[autocomplete=new-password],[data-sitekey],[contenteditable=true]"))
      return reject("SENSITIVE_INPUT_OR_CHALLENGE");
    // Inspect only non-value structural labels; do not include any in outputs.
    const attrs=["id","name","type","autocomplete","placeholder","aria-label","alt","class"].map(k=>e.getAttribute(k)||"").join(" ");
    if(authMarker.test(attrs))return reject("AUTH_OR_CHALLENGE_CONTROL");
    if(e.matches("button,[role=button]")){
      const t=ownText(e,100); // buttons not copied; fallback checks short visible label
      if(t&&authMarker.test(t))return reject("AUTH_OR_CHALLENGE_BUTTON");
    }
  }
  const labels=[...document.querySelectorAll("h1,h2,h3,h4,[role=heading],[role=alert],legend,button,[role=button]")];
  if(labels.length>limit)return reject("PAGE_TOO_COMPLEX");
  const authText=/(?:请输入.{0,10}验证码|请.{0,8}登录|用户名.{0,6}密码|账号登录|用户登录|扫码登录|统一身份认证|身份认证|拖动滑块|安全验证|人机验证|图形验证码|短信验证码|登录页面|captcha|sign\s?in|log\s?in|access denied|verify you are human)/i;
  const errors=/(?:服务.{0,8}(?:异常|不可用|维护)|系统.{0,8}(?:异常|错误)|访问拒绝|403|404|500 internal|请求.{0,8}(?:失败|超时)|稍后重试|网络异常|access denied)/i;
  let error=false;
  for(const e of labels.filter(isVis)){
    // No copying of labels; only classify rendered short UI text.
    const t=e.matches("button,[role=button]")?(e.innerText||"").trim().slice(0,120):ownText(e,120);
    if(authText.test(t))return reject("AUTH_OR_CHALLENGE_TEXT");
    if(errors.test(t))error=true;
  }
  // Additional visible CAPTCHA markers, including common image/canvas verification widgets.
  const markers=[...document.querySelectorAll("[id],[class]")];
  if(markers.length>8000)return reject("PAGE_TOO_COMPLEX");
  if(markers.some(e=>/(?:captcha|recaptcha|hcaptcha|geetest|slider-?verify|verify-?code|challenge-?form|password-?form|login-?form)/i.test((e.getAttribute("id")||"")+" "+(e.getAttribute("class")||""))&&isVis(e)))
    return reject("AUTH_OR_CHALLENGE_MARKER");
  if(markers.some(e=>e.shadowRoot&&isVis(e)))return reject("VISIBLE_SHADOW_UNINSPECTED");
  // Explicit zero indicators only, never generic initial "暂无数据" or a blank table.
  const zeroNodes=[...document.querySelectorAll("[role=status],[aria-live],.empty,.no-data,.no-result,.ant-empty-description,.el-table__empty-text,[class*=total],[id*=total],td")];
  const zeroIndicator=zeroNodes.length<=1000&&zeroNodes.some(e=>isVis(e)&&
    /(?:^|\s|[：:])(?:共\s*0\s*条(?:记录|结果)?|0\s*条记录|未查询到.{0,8}(?:记录|结果)|未检索到.{0,8}(?:记录|结果))(?:\s|$|[。；，])/u.test(ownText(e,100)));
  const selection=window.getSelection();
  let table=null;
  if(selection&&selection.rangeCount===1&&!selection.isCollapsed){
    const element=n=>n?.nodeType===Node.ELEMENT_NODE?n:n?.parentElement;
    const a=element(selection.anchorNode)?.closest("table"), b=element(selection.focusNode)?.closest("table");
    if(a&&a===b&&isVis(a))table=a;
  }
  const base={allowed:true,reason:error?"VISIBLE_ERROR_REVIEW":"TOP_FRAME_PRECHECK_ONLY",viewport,visible_error:error,zero_indicator:zeroIndicator,table_available:Boolean(table)};
  if(mode!=="table")return base;
  if(error)return {...base,table:null};
  if(!table)return {...base,table:null};
  // Only selected table's top-level rows and fully visible cells; no hidden data attributes, inputs, links or hrefs.
  const allRows=[...table.rows].filter(row=>row.closest("table")===table);
  if(allRows.length>5000)return reject("TABLE_TOO_COMPLEX");
  const rows=[];
  let omitted=0, bounded=false;
  for(const row of allRows){
    if(rows.length>=12){bounded=true;break;}
    if(!isVis(row))continue;
    const cells=[...row.cells];
    if(cells.length>8)bounded=true;
    const values=[];
    for(const cell of cells.slice(0,8)){
      if(!isVis(cell)||clipped(cell.getBoundingClientRect(),cell)){values.push(null);omitted++;continue;}
      // Prevent a selected table containing editable/sensitive content from being harvested.
      if(cell.querySelector("input,textarea,select,[contenteditable=true],iframe,object,embed")){values.push(null);omitted++;continue;}
      const t=ownText(cell,256);
      // Avoid copying obvious personal ID numbers, phone numbers, email or secret-like strings.
      if(/(?:\d{17}[\dXx]|(?:\+?86[- ]?)?1[3-9]\d{9}|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:token|密码|password|secret|cookie)\s*[:：=])/i.test(t)){
        values.push(null);omitted++;continue;
      }
      values.push(t||null);
    }
    if(values.some(x=>x!==null))rows.push({header:cells.length>0&&cells.every(c=>c.tagName==="TH"),cells:values});
  }
  return {...base,table:{kind:"selected_table_visible_cells_only",rows,omitted_cells:omitted,
      bounded,limit_rows:12,limit_columns:8,limit_cell_chars:256,complete:false,verified:false}};
}

