"""Live Shuying lane. Select one fresh article with measured public interest."""
from datetime import datetime, timedelta
import os
import re
import urllib.error
import news_v2 as news


import html
import random
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
import urllib.request


def plan(day):
    # Reproducible across ephemeral Actions runners.
    rng = random.Random("shuying:" + day.isoformat())
    start = datetime.combine(day, datetime.min.time(), news.ET) + timedelta(
        hours=8, minutes=rng.randint(0, 20))
    return start.timestamp(), rng.choice((8, 10))


def local_day(now):
    return datetime.fromtimestamp(now, news.ET).date()


def open_now(now):
    return plan(local_day(now))[0] <= now and news.in_window(datetime.fromtimestamp(now, news.ET))


def tomorrow(now):
    return plan(local_day(now) + timedelta(days=1))[0]


def sent_today(state, now):
    return sum(i["status"] == "sent" and i.get("et_date") == local_day(now).isoformat()
               for i in state["items"].values())


def next_slot(now, state):
    delivered = sent_today(state, now)
    # Reserve ten minutes of scheduler slack per remaining post up to eight.
    midnight = datetime.combine(local_day(now)+timedelta(days=1), datetime.min.time(), news.ET)
    left = max(1,8-delivered)
    upper = max(85,min(108,int((midnight.timestamp()-now)//(60*left))-10))
    candidate = now + random.randint(85,upper)*60
    if delivered >= plan(local_day(now))[1] or local_day(candidate) != local_day(now):
        return tomorrow(now)
    return candidate


def next_lane(state):
    sent = [i.get("lane") for i in state["items"].values() if i["status"]=="sent"]
    return "world" if sent.count("us") > sent.count("world") else "us"


def world_feed(url, label):
    req = urllib.request.Request(url, headers={"User-Agent":"ShuyingNewsResearch/1.0"})
    with urllib.request.urlopen(req, timeout=12) as response:
        raw = response.read(1500000)
    if b"<!ENTITY" in raw.upper():
        return
    for rank,row in enumerate(ElementTree.fromstring(raw).findall("./channel/item")[:15]):
        try:
            stamp = parsedate_to_datetime(row.findtext("pubDate")).timestamp()
        except (TypeError,ValueError,OverflowError):
            continue
        title = row.findtext("title")
        yield title,row.findtext("link"),stamp,label,1/(1+rank/6),title,row.findtext("description")


def bbc():
    yield from world_feed("https://feeds.bbci.co.uk/news/world/rss.xml","BBC World")


def npr():
    yield from world_feed("https://feeds.npr.org/1004/rss.xml","NPR World")


def trends():
    from email.utils import parsedate_to_datetime
    from xml.etree import ElementTree as ET
    import urllib.request
    req = urllib.request.Request("https://trends.google.com/trending/rss?geo=US",
                                 headers={"User-Agent":"ShuyingNewsResearch/1.0"})
    with urllib.request.urlopen(req,timeout=12) as response:
        raw = response.read(1500000)
    if b"<!ENTITY" in raw.upper():
        return
    for row in ET.fromstring(raw).findall("./channel/item"):
        try:
            traffic = int(re.sub(r"\D","",row.findtext("{*}approx_traffic") or ""))
            stamp = parsedate_to_datetime(row.findtext("pubDate")).timestamp()
        except (TypeError,ValueError,OverflowError):
            continue
        if traffic < 10000:
            continue
        for item in row.findall("{*}news_item"):
            yield (item.findtext("{*}news_item_title"),item.findtext("{*}news_item_url"),
                   stamp,"Google Trends US",traffic/10000, row.findtext("title"),
                   item.findtext("{*}news_item_snippet"))


def ranked_news(state, now, digest, lane):
    used = set()
    recent_topics = set()
    for item in state["items"].values():
        used.update(item.get("sources", []))
        used.add(item.get("topic"))
        if item.get("status")=="sent" and item.get("et_date","") >= (local_day(now)-timedelta(days=1)).isoformat():
            recent_topics.add(item.get("trend_key"))
    used.update(state.get("skipped_hot", []))
    ranked = []
    print("Checking lane:", lane)
    for feed in ((trends,) if lane == "us" else (bbc,npr)):
        try:
            for title,url,stamp,platform,heat,topic,summary in feed():
                if not title or not url or not topic or not 0 <= now-stamp <= 43200:
                    continue
                if len(url)>=500 or re.search(r"\s|@",url):
                    continue
                if re.search(r"(?i)\b(killed|dead|shooting|murder|rape|suicide|election|war|bombing|alleged|arrested)\b", title):
                    continue
                article = news.normalize_article({"title":title,"url":url,
                    "seendate":datetime.fromtimestamp(stamp,news.UTC).strftime("%Y%m%dT%H%M%SZ")},
                    datetime.fromtimestamp(now,news.UTC))
                if not article or not news.terms(title):
                    continue
                if summary:
                    clean = re.sub(r"<[^>]*>", " ", html.unescape(summary[:3000]))
                    article["summary"] = " ".join(clean.split())[:500]
                key = digest(topic.strip().casefold().encode())[:20]
                if key in recent_topics or key in used or url in used or news.topic_id([article]) in used:
                    continue
                score = heat / (1+(now-stamp)/10800)
                ranked.append((score,article,key,platform))
        except Exception as exc:
            print(feed.__name__, "unavailable:",type(exc).__name__)
    print("Eligible trending links:",len(ranked))
    for score,article,key,platform in sorted(ranked,key=lambda r:-r[0]):
        article["lane"] = lane
        yield article,key,platform


def candidates(state,now,digest):
    first = next_lane(state)
    second = "world" if first == "us" else "us"
    feeds = {lane:ranked_news(state,now,digest,lane) for lane in (first,second)}
    seen = set()
    # Prefer the underrepresented lane, then try the other before cooling down.
    for lane in (first,first,second,second,second,first):
        for article,key,platform in feeds[lane]:
            ids = {key,article["url"],news.topic_id([article])}
            if seen.isdisjoint(ids):
                seen.update(ids)
                yield article,key,platform
                break


CANNED = re.compile(
    r"\b(game[ -]?changer|let'?s dive in|time will tell|only time will tell|"
    r"what do you think|thoughts\?|drop (your|a) (thoughts|comment)|"
    r"here's (why (this|it) matters|the kicker)|in today's fast.paced world|"
    r"speaks volumes|a stark reminder|buckle up|let that sink in|"
    r"this changes everything|as an ai)\b|^(breaking|hot take|my take|unpopular opinion)\s*:",
    re.I)


def opening(body):
    return " ".join(re.findall(r"[a-z0-9']+", body.lower())[:4])


def fresh_voice(body, title, recent):
    if not body.strip() or CANNED.search(body) or "#" in body:
        return False
    words = lambda s: re.findall(r"[a-z0-9]+", s.lower())
    if words(body) == words(title) or opening(body) in recent:
        return False
    return not re.search(r"\bthoughts\?\s*$", body, re.I)


def rotation(index, name, choices):
    block, pos = divmod(index,len(choices))
    bag = list(choices)
    random.Random(f"nia:{name}:{block}").shuffle(bag)
    return bag[pos]


def assignment(index):
    mode = rotation(index,"voice",["personal judgment"]*5 + ["event commentary"]*4 +
                    ["overlooked angle"]*3 + ["dry wit if appropriate","empathy",
                    "genuine question","brief reaction"]*2)
    size = rotation(index,"size",["tiny"]*3+["short"]*6+["medium"]*7+["long"]*4)
    link = rotation(index,"source",[True]*3+[False]*7)
    return mode,size,link


def compose(client, article, state, digest):
    sent = [i for i in state["items"].values()
            if i["status"]=="sent" and i.get("file")=="news_v2"]
    history = [i["text"].split("https://")[0].strip()[:260] for i in sent[-20:]]
    recent = [opening(body) for body in history]
    mode,size,linked = assignment(sum("voice_mode" in i for i in sent))
    brief = dict(mode=mode, history=history, cap=250 if linked else 260)
    evidence = dict(article,section=article.get("lane") or next_lane(state))
    numbers = lambda s: set(re.findall(r"\d+(?:[.,]\d+)*",s))
    for attempt in range(2):
        draft = client.draft([evidence],size,recent,brief=brief)
        if not draft:
            return None
        body = draft["text"].strip().translate(str.maketrans({"’":"'", "“":'"', "”":'"', "—":"-", "–":"-"}))
        brief["previous_draft"] = body[:260]
        if (not fresh_voice(body,article["title"],recent) or not 15<=len(body)<=brief["cap"]
                or not body.isascii() or re.search(r"@|https?://|www\.",body)
                or not numbers(body)<=numbers(article["title"])):
            brief["rewrite"] = "Use a fresh opening, correct length, ASCII and only headline numbers."
            continue
        verdict = client.review(evidence,body,history)
        if verdict["approve"] is not True:
            brief["rewrite"] = str(verdict.get("reason","Reconsider relevance."))[:240]
            continue
        include = linked or verdict["require_link"]
        if include and len(body)>250:
            brief.update(cap=250,rewrite="Shorten to leave room for the source.")
            continue
        text = body + ("\n\n"+article["url"] if include else "")
        if digest(text.encode()) in state["items"]:
            return None
        article["voice_mode"] = mode
        return text,draft["image_prompt"]
    return None


def generate(state, now, inbox, digest):
    day = local_day(now)
    start,limit = plan(day)
    if now < start:
        state["next_at"] = start
        return None
    if not open_now(now) or sent_today(state,now) >= limit:
        state["next_at"] = tomorrow(now)
        return None
    current = datetime.fromtimestamp(now, news.ET)
    attempt_group = day.isoformat() + "/" + str(sent_today(state,now))
    try:
        state.update(news_attempt_slot=attempt_group,news_attempts=0)
        utc_day = int(now//86400)
        if state.get("ai_day") != utc_day:
            state.update(ai_day=utc_day, ai_batches=0)
        budget = min(3,24-state["ai_batches"])
        if budget <= 0:
            state["next_at"] = (utc_day+1)*86400
            return None
        from itertools import islice
        for article,key,platform in islice(candidates(state,now,digest),budget):
            state["ai_batches"] += 1
            state["news_attempts"] += 1
            print("Selected",platform,"attempt",state["news_attempts"])
            client = news.Cloudflare(os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"])
            composed = compose(client, article, state, digest)
            if composed:
                text,prompt = composed
                image = client.illustration(prompt)
                if digest(image) not in {h for i in state["items"].values() for h in i.get("image_hashes",[])}:
                    path = inbox/"news-current.jpg"
                    path.write_bytes(image)
                    state["news_slot"] = current.isoformat()
                    return text, path, article, key, platform
            state["skipped_hot"] = (state.get("skipped_hot", []) + [key])[-30:]
            print("Skipped candidate after review or duplicate illustration")
        import time
        state["next_at"] = ((utc_day+1)*86400 if state["ai_batches"] >= 24
                            else max(now,int(time.time())) + 900)
        print("No publishable candidate; next check at",state["next_at"])
    except urllib.error.HTTPError as exc:
        if exc.code in (401,403):
            raise
        print("News or AI provider unavailable",exc.code)
        state["next_at"] = now + (3600 if exc.code==429 else 900)
    except (ValueError,OSError,RuntimeError,KeyError,TypeError,IndexError) as exc:
        print("No usable news or illustration",type(exc).__name__)
        state["next_at"] = now + 900
    return None
