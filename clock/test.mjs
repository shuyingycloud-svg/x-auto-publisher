import assert from "node:assert/strict";
import worker from "./worker.mjs";
let calls=0;
globalThis.fetch=async (url,opts)=>{
  assert.equal(url,"https://api.github.com/repos/shuyingycloud-svg/x-auto-publisher/actions/workflows/publish.yml/dispatches");
  assert.deepEqual(JSON.parse(opts.body),{ref:"main"});
  assert.equal(opts.method,"POST");
  assert.equal(opts.redirect,"error");
  calls++;
  return {ok:true};
};
for (const day of ["2027-01-01","2027-07-01","2027-03-14","2027-11-07"]) {
  calls=0;
  for(let i=0;i<360;i++) {
    const scheduledTime=Date.parse(day+"T00:00:00Z")+300000*i;
    if(new Intl.DateTimeFormat("sv-SE",{timeZone:"America/New_York"}).format(scheduledTime)===day)
      await worker.scheduled({scheduledTime},{DISPATCH_TOKEN:"test"});
  }
  assert.equal(calls,192);
}
console.log("PASS winter, summer and US clock changes");
