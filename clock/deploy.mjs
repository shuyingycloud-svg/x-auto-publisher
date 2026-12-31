import {readFileSync} from "node:fs";
const {CF_ID,CF_TOKEN,DISPATCH_TOKEN}=process.env;
if(!/^[a-f0-9]{32}$/i.test(CF_ID)||!CF_TOKEN||!DISPATCH_TOKEN) throw Error("Clock secrets missing");
const api="https://api.cloudflare.com/client/v4/accounts/"+CF_ID+"/workers/scripts/shuying-x-clock";
async function cf(path,method,body){
  const headers={Authorization:"Bearer "+CF_TOKEN};
  if(typeof body==="string")headers["Content-Type"]="application/json";
  const res=await fetch(api+path,{method,headers,body,redirect:"error"});
  if(!res.ok)throw Error("Cloudflare "+method+" status "+res.status);
  const result=await res.json();
  if(!result.success)throw Error("Cloudflare rejected configuration");
  return result.result;
}
const data=new FormData();
const meta={main_module:"worker.mjs",compatibility_date:"2025-06-01",
  bindings:[{type:"secret_text",name:"DISPATCH_TOKEN",text:DISPATCH_TOKEN}]};
data.set("metadata",new Blob([JSON.stringify(meta)],{type:"application/json"}),"metadata.json");
data.set("worker.mjs",new Blob([readFileSync("clock/worker.mjs")],{type:"application/javascript+module"}),"worker.mjs");
await cf("","PUT",data);
const cron="*/5 * * * *";
await cf("/schedules","PUT",JSON.stringify([{cron}]));
const result=await cf("/schedules","GET");
if(!(result.schedules||result).some(s=>s.cron===cron)) throw Error("Schedule verification failed");
console.log("Shuying clock deployed and cron verified");
