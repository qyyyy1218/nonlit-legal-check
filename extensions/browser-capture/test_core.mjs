import assert from "node:assert/strict";
import fs from "node:fs";
import {validateExpected,sourceFor,validateObservation,candidate,sha256,pngBytes} from "./capture-core.js";
const m=JSON.parse(fs.readFileSync(new URL("./manifest.json",import.meta.url),"utf8"));
assert.deepEqual(m.permissions,["activeTab","scripting"]);
for(const k of ["host_permissions","optional_host_permissions","background","content_scripts","externally_connectable","web_accessible_resources","optional_permissions"])assert(!Object.hasOwn(m,k));
assert.match(m.content_security_policy.extension_pages,/connect-src 'none'/);
const expected=validateExpected({matter_id:"M01",subject_id:"I01",name:"虚构甲发行人",category:"行政处罚",start_date:"2024-01-01",end_date:"2025-12-31",site:"office.example",run_id:"R01",entity_identifier:"DEMO-I01"});
for(const wrong of [{...expected,password:"do not accept"}, {...expected,entity_identifier:"123456789012345678"}, {...expected,start_date:"2024-02-30"}, {...expected,site:"https://office.example"}])assert.throws(()=>validateExpected(wrong));
for(const url of ["http://office.example/results","https://office.example.evil/results","https://office.example:8443/results","https://user:pw@office.example/results","file:///c:/x"])assert.throws(()=>sourceFor(url,expected));
const s=sourceFor("https://office.example/results?token=secret#private",expected);
assert.equal(s.url,"https://office.example/results");assert.equal(s.source_state,"QUERY_OR_FRAGMENT_OMITTED_REVIEW");
assert(!JSON.stringify(s).includes("secret"));assert(!JSON.stringify(s).includes("private"));
for(const url of ["https://office.example/token/abc","https://office.example/results/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","https://office.example/path%20encoded","https://office.example/123456789012345678"]){assert.equal(sourceFor(url,expected).url,null);}
for(const path of ["/public/13800000000","/public/user-13800000000.pdf","/public/13000000000","/public/123456789012345","/public/12345678901234567X","/public/name@example.com","/public/name%40example.com","/public/sessionidABC","/public/myTokenABC","/public/apikey123","/public/bearerXYZ","/public/token=hidden"]){
  const redacted=sourceFor("https://office.example"+path,expected);
  assert.equal(redacted.url,null);assert.equal(redacted.path_omitted,true);assert.equal(redacted.source_state,"PATH_REDACTED_REVIEW");assert.equal(redacted.verified,false);
}
assert.equal(sourceFor("https://office.example/public/list-2026",expected).url,"https://office.example/public/list-2026");
const obs=validateObservation({state:"partial",page:"1",pages:"3",total:"10",scopeConfirmed:true,zeroConfirmed:false});
assert.throws(()=>validateObservation({state:"explicit_zero",page:"1",pages:"1",total:"0",scopeConfirmed:true,zeroConfirmed:false}));
assert.throws(()=>validateObservation({state:"results",page:"2",pages:"1",total:"1",scopeConfirmed:true}));
assert.throws(()=>validateObservation({state:"results",page:"1",pages:"1",total:"0",scopeConfirmed:true}));
const zero=validateObservation({state:"explicit_zero",page:"1",pages:"1",total:"0",scopeConfirmed:true,zeroConfirmed:true});
const hash=await sha256(new TextEncoder().encode("synthetic"));
const scan={allowed:true,viewport:{width:1000,height:700}};
const out=candidate(expected,hash,s,zero,scan,null,null,new Date().toISOString());
assert.equal(out.status,"CANDIDATE_PENDING_HUMAN_REVIEW");assert.equal(out.verified,false);assert.equal(out.legal_conclusion,null);
assert.throws(()=>candidate(expected,hash,s,obs,{allowed:false},null,null,new Date().toISOString()));
assert.throws(()=>candidate(expected,hash,s,{...obs,scope_confirmed:false},scan,null,null,new Date().toISOString()));
assert.throws(()=>pngBytes("data:image/jpeg;base64,abcd"));assert.throws(()=>pngBytes("data:image/png;base64,AAAA"));
console.log("PASS manifest permissions, strict independent binding, exact origin, source redaction, zero/partial guard, review-only metadata, PNG type");

