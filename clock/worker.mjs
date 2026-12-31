const endpoint = "https://api.github.com/repos/shuyingycloud-svg/x-auto-publisher/actions/workflows/publish.yml/dispatches";
const hour = new Intl.DateTimeFormat("en-US", {timeZone:"America/New_York",hour:"2-digit",hourCycle:"h23"});
export default {
  async scheduled(event, env) {
    if (Number(hour.format(event.scheduledTime)) < 8) return;
    if (!env.DISPATCH_TOKEN) throw Error("Missing dispatch credential");
    const res = await fetch(endpoint,{
      method:"POST",redirect:"error",
      headers:{"User-Agent":"shuying-clock","Accept":"application/vnd.github+json",
        "Content-Type":"application/json",Authorization:"Bearer "+env.DISPATCH_TOKEN},
      body:JSON.stringify({ref:"main"})
    });
    if (!res.ok) throw Error("Dispatch status "+res.status);
  }
};
