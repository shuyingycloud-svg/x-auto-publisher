"""Editorial scoring, rotation and monitoring for Shuying."""
import os, re, random, time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
import news_v2 as news

ART = {"cinematic realism":5,"satirical cartoon":4,"surreal concept art":4,
       "vintage American poster":3,"playful illustration":2,"minimal graphic art":2}
PREF = [(10,{"finance","US searches","daily life"}),(12,{"finance","technology","world news"}),
        (14,{"entertainment","reported X post","daily life"}),(17,{"gaming","technology","finance"}),
        (20,{"sports","entertainment","US searches"}),(24,{"daily life","reported X post","entertainment","gaming"})]


def sent(state):
    return [i for i in state["items"].values() if i["status"]=="sent" and i.get("file")=="news_v2"]


def match_story(article, history, now):
    words = news.terms(article["title"])
    for old in reversed(history[-60:]):
        if not old.get("headline") or now-old.get("picked_at",0)>7*86400:
            continue
        prior = news.terms(old["headline"])
        overlap = prior & words
        if len(overlap)>=3 and len(overlap)/len(prior|words)>=.35:
            if len(words-prior)<2 or old.get("part",1)>=3:
                return False
            article.update(previous=old["headline"],part=old.get("part",1)+1)
            break
    return True


def score(article,heat,age,now,recent,weights):
    cat = article["category"]
    hour = datetime.fromtimestamp(now,news.ET).hour
    title = article["title"].lower()
    preferred = next(c for end,c in PREF if hour<end)
    discussion = .35 + .35*bool(re.search(r"\b(why|how|changes?|debate|cost|price|wins?|record|reaction|final|fans|launch|ban|cuts?)\b",title)) + .30*bool(article.get("previous") or cat=="reported X post")
    us = article["lane"]=="us" or re.search(r"\b(american|usa|u\.s\.|nba|nfl|new york|california)\b",title)
    base = 30*min(1,heat/2)+25*max(0,1-age/43200)+20*discussion+15*bool(us)+10/(1+recent.count(cat))
    return round((base+5*(cat in preferred))*weights.get(cat,1),2)


def art_style(article,history):
    recent = [i["art"] for i in history if i.get("art")]
    choices = set(ART)-set(recent[-2:])
    if article["category"] in ("world news","finance"):
        choices -= {"satirical cartoon","playful illustration"}
    if not choices:
        choices = set(ART)-set(recent[-2:])
    counts = Counter(recent[-19:])
    keys = sorted(choices)
    return random.choices(keys,[max(.1,ART[k]-counts[k]) for k in keys])[0]


TRAITS = {"technology":"Curious about innovation, skeptical of marketing.",
          "finance":"Weigh risk and real costs before upside.",
          "sports":"Appreciate great execution and underdogs.",
          "gaming":"Put player experience above launch hype.",
          "daily life":"Prefer practical value and transparent prices.",
          "entertainment":"Enjoy public moments, respect private lives."}


def memory(article,history):
    cat=article.get("category")
    old=[p["text"].split("https://")[0][:200] for p in history[:-20]
         if cat and p.get("category")==cat and p.get("text")]
    return dict(values=list(TRAITS.values()),focus=TRAITS.get(cat,"Look for everyday consequences."),
                older_opinions=old[-3:])


def humor(article,mode):
    if article.get("category") in ("finance","world news") or re.search(
            r"injur|disaster|death|victim|abuse|crash|illness|lawsuit|layoff",article["title"],re.I):
        return "Stay matter-of-fact. No jokes or memes."
    if "wit" not in mode and random.random()>.2:
        return "No forced jokes."
    return random.choice(["US deadpan understatement","a self-aware aside without fake anecdotes",
                          "everyday American analogy","a playful reversal",
                          "a meme-like setup and punchline only if the reference is clear from evidence"])


def learn(state,groups,avg,now):
    week=(datetime.fromtimestamp(now,news.ET).date()-timedelta(days=datetime.fromtimestamp(now,news.ET).weekday())).toordinal()
    previous=state.get("weak",{})
    weak={}
    for k,v in groups.items():
        if len(v)>=5 and sum(v)/len(v)<avg*.6:
            weak[k]=week
            if previous.get(k)==week-7:
                state["weights"][k]=.55
    state["weak"]=weak


def metrics(state,api,now):
    # Query only mature posts, once per week. No new credentials or write operations.
    rows = [i for i in sent(state) if i.get("buffer_id") and i.get("sent_at")
            and 36*3600 <= now-datetime.fromisoformat(i["sent_at"].replace("Z","+00:00")).timestamp() < 9*86400]
    if not rows:
        return "no mature posts"
    groups = defaultdict(list)
    breakdown = defaultdict(list)
    for start in range(0,len(rows),10):
        group = rows[start:start+10]
        variables = {f"id{j}":i["buffer_id"] for j,i in enumerate(group)}
        params = ",".join("$"+k+":PostId!" for k in variables)
        fields = " ".join(k+":post(input:{id:$"+k+"}){metricsUpdatedAt metrics{type value}}" for k in variables)
        data = api.request("query("+params+"){"+fields+"}",variables)
        for j,item in enumerate(group):
            post = data.get(f"id{j}") or {}
            if not post.get("metricsUpdatedAt"):
                continue
            m = {v["type"]:v["value"] for v in post.get("metrics") or [] if isinstance(v.get("value"),(int,float))}
            item.update(metrics=m,measured=post["metricsUpdatedAt"])
            if "reactions" in m and item.get("category"):
                groups[item["category"]].append(m["reactions"]+m.get("comments",0)+m.get("shares",0))
                for field in ("voice_mode","art","format"):
                    if item.get(field):
                        breakdown[field+"/"+item[field]].append(groups[item["category"]][-1])
                opening = item.get("text","").split("\n")[0][:60]
                shape = "question" if "?" in opening else ("first person" if re.match(r"(?i)^(i|my|we)\b",opening) else "statement")
                breakdown["opening/"+shape].append(groups[item["category"]][-1])
                hour = datetime.fromisoformat(item["sent_at"].replace("Z","+00:00")).astimezone(news.ET).hour
                breakdown[f"hour_ET/{hour}"].append(groups[item["category"]][-1])
        if api.remaining.get("30d",0)<125 or api.remaining.get("15m",0)<20 or api.remaining.get("24h",0)<40:
            break
    state["weekly_breakdown"]={k:dict(samples=len(v),mean=round(sum(v)/len(v),2)) for k,v in breakdown.items()}
    vals = [v for g in groups.values() for v in g]
    avg = sum(vals)/max(1,len(vals))
    state["weekly_samples"] = {k:len(v) for k,v in groups.items()}
    if len(vals)>=20 and avg>0:
        state["weights"] = {k:round(max(.9,min(1.1,1+.1*(sum(v)/len(v)/avg-1))),3)
                            for k,v in groups.items() if len(v)>=5}
        learn(state,groups,avg,now)
    return f"{len(vals)} usable samples"


def monitor(state,now,api_factory):
    day = datetime.fromtimestamp(now,news.ET).date()
    yesterday = (day-timedelta(days=1)).isoformat()
    if state.get("report_day")==yesterday:
        return False
    state["report_day"] = yesterday
    week = (day-timedelta(days=day.weekday())).isoformat()
    rate = state.get("api_rate",{}).get("remaining",{})
    if state.get("metrics_week")!=week and not state.get("pause") and all(rate.get(k,0)>=v for k,v in {"30d":140,"24h":55,"15m":30}.items()):
        state.update(metrics_week=week,weights={},weekly_samples={},weekly_breakdown={})
        try:
            api = api_factory()
            state["analytics"] = metrics(state,api,now)
            if state["analytics"]=="no mature posts":
                state.pop("metrics_week",None)
            if getattr(api,"remaining",None):
                state["api_rate"] = dict(remaining=api.remaining,reset_in=api.reset_in,observed_at=now)
        except Exception as exc:
            state["analytics"] = "Unavailable: "+type(exc).__name__
    posts = [i for i in sent(state) if i.get("et_date")==yesterday]
    log = state.get("health",{}).pop(yesterday,{})
    report = dict(date=yesterday,sent=len(posts),target_met=8<=len(posts)<=10,
                  categories=dict(Counter(i.get("category","unknown") for i in posts)),
                  formats=dict(Counter(i.get("format","legacy") for i in posts)),
                  buffer_remaining=state.get("api_rate",{}).get("remaining",{}),
                  ai_batches=state.get("ai_batches",0),ai_utc_day=state.get("ai_day"),
                  analytics=state.get("analytics","not queried"),pause=state.get("pause",""),**log)
    report["weekly_weights"]=state.get("weights",{})
    report["weekly_samples"]=state.get("weekly_samples",{})
    state["reports"]=(state.get("reports",[])+[report])[-30:]
    return True


def heartbeat(state,now):
    today = datetime.fromtimestamp(now,news.ET).date().isoformat()
    entry = state.setdefault("health",{}).setdefault(today,{})
    last = state.get("last_check",now)
    if now-last>=3600:
        entry["max_gap_minutes"]=max(entry.get("max_gap_minutes",0),(now-last)//60)
    state["last_check"]=now
    return entry
