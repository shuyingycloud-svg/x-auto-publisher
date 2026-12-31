"""Live Shuying lane. Select one fresh article with measured public interest."""
from datetime import datetime, timedelta
import os
import re
import urllib.error
import news_v2 as news
import editorial as ed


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


LOW_VALUE = re.compile(r"\b(how to (watch|stream)|where to (watch|stream)|watch live|tv (schedule|channel)|kickoff time|live stream|birthday wishes|celebrity birthdays|turns \d+ today|promo code|coupon|best deals|deals of the day|shop now|buy now|affiliate links?|you won't believe|what happens next|everything we know so far|release date speculation|year in review|ICYMI|throwback|on this day in)\b|\d+% off",re.I)


def traffic_value(raw):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMB]?)\+?",(raw or "").replace(",","").strip().upper())
    return int(float(m[1])*1000**" KMB".index(m[2] or " ")) if m else 0


def sample(state,now,digest):
    if now-state.get("sampled",0)<900:
        return False
    state["sampled"]=now
    try:
        current={digest(topic.strip().casefold().encode())[:20]:round(heat*10000)
                 for _,_,stamp,_,heat,topic,_ in trends() if topic and 0<=now-stamp<=43200}
        if current:
            state["traffic"]={k:[r for r in state.get("traffic",{}).get(k,[]) if 0<now-r[0]<=3600]+[[now,v]]
                              for k,v in current.items()}
            return True
    except Exception as exc:
        print("Traffic unavailable",type(exc).__name__)
    return False


def growth(state,key,now,volume):
    rows=state.get("traffic",{}).get(key,[])
    if not rows or now-rows[-1][0]>1200:
        return 0
    prior=[v for t,v in rows if 900<=now-t<=3600 and v>0]
    return max(0,min(volume,rows[-1][1])/prior[0]-1) if prior else 0


def can_rush(state,now):
    day=local_day(now)
    posts=[i for i in ed.sent(state) if i.get("et_date")==day.isoformat()]
    if state.get("next_at",0)-now>108*60 or not posts or len(posts)>=plan(day)[1] or sum(bool(i.get("rush")) for i in posts)>=2:
        return False
    last=posts[-1].get("sent_at")
    return bool(last and open_now(now) and now<state["next_at"] and
                2700<=now-datetime.fromisoformat(last.replace("Z","+00:00")).timestamp()<85*60 and
                (state.get("ai_day")!=int(now//86400) or state.get("ai_batches",0)<20) and
                any(rows[-1][1]>=50000 and growth(state,k,now,rows[-1][1])>=1
                    for k,rows in state.get("traffic",{}).items() if rows))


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
            traffic = traffic_value(row.findtext("{*}approx_traffic"))
            stamp = parsedate_to_datetime(row.findtext("pubDate")).timestamp()
        except (TypeError,ValueError,OverflowError):
            continue
        if traffic <= 0:
            continue
        for item in row.findall("{*}news_item"):
            yield (item.findtext("{*}news_item_title"),item.findtext("{*}news_item_url"),
                   stamp,"Google Trends US",traffic/10000, row.findtext("title"),
                   item.findtext("{*}news_item_snippet"))


SECTIONS = {
  "us": [
    [
      "Variety",
      "entertainment",
      "https://variety.com/feed/"
    ],
    [
      "ESPN",
      "sports",
      "https://www.espn.com/espn/rss/news"
    ],
    [
      "IGN",
      "gaming",
      "https://feeds.feedburner.com/ign/games-all"
    ],
    [
      "Polygon",
      "gaming",
      "https://www.polygon.com/rss/index.xml"
    ],
    [
      "CNBC",
      "finance",
      "https://www.cnbc.com/id/100003114/device/rss/rss.html"
    ],
    [
      "MarketWatch",
      "finance",
      "https://feeds.content.dowjones.io/public/rss/mw_topstories"
    ],
    [
      "Kitchn",
      "daily life",
      "https://www.thekitchn.com/main.rss"
    ],
    [
      "Apartment",
      "daily life",
      "https://www.apartmenttherapy.com/main.rss"
    ]
  ],
  "world": [
    [
      "BBC Sport",
      "sports",
      "https://feeds.bbci.co.uk/sport/rss.xml"
    ],
    [
      "BBC Culture",
      "entertainment",
      "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml"
    ],
    [
      "BBC Business",
      "finance",
      "https://feeds.bbci.co.uk/news/business/rss.xml"
    ],
    [
      "BBC Tech",
      "technology",
      "https://feeds.bbci.co.uk/news/technology/rss.xml"
    ],
    [
      "GamesRadar",
      "gaming",
      "https://www.gamesradar.com/feeds.xml"
    ]
  ]
}
X_NEWS = "https://news.google.com/rss/search?q=intitle%3A%22on%20X%22%20OR%20intitle%3A%22tweet%22%20OR%20intitle%3A%22X%20post%22%20OR%20intitle%3A%22Twitter%22%20OR%20intitle%3A%22on%20Twitter%22%20when%3A1d&hl=en-US&gl=US&ceid=US:en"
X_SIGNAL = re.compile(r"\b(?:on (?:X|Twitter)|tweets?|tweeted|X posts?|Twitter reactions?|Twitter posts?)\b",re.I)
UNVERIFIED = re.compile(r"\b(?:rumou?rs?|unconfirmed|allegedly|accused|allegations?|blind item|leaked|sponsored|press release|predictions?|stocks? to buy|price target)\b",re.I)


def x_coverage():
    # These are reports about public posts. Never use a trends list or infer reach.
    for headline,url,stamp,_,heat,_,_ in world_feed(X_NEWS,"US news search"):
        title,sep,outlet = (headline or "").rpartition(" - ")
        if not sep or not outlet.strip() or len(outlet)>80 or not X_SIGNAL.search(title):
            continue
        if re.search(r"\b(?:trending|trends?|hashtags?|AMA on X|giveaway|reaches new heights)\b",title,re.I):
            continue
        yield title,url,stamp,"X coverage / "+outlet,heat,title,None


def sections(lane, failures=None):
    from concurrent.futures import ThreadPoolExecutor
    def fetch(spec):
        name,category,url = spec
        try:
            return list(world_feed(url,name))[:6]
        except Exception as exc:
            if failures is not None:
                failures.append(name)
            print(name,"feed unavailable:",type(exc).__name__)
            return []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for rows in pool.map(fetch,SECTIONS[lane]):
            yield from rows


def ranked_news(state, now, digest, lane, fast=False):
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
    recent = [i.get("category") for i in state["items"].values() if i["status"]=="sent"][-4:]
    categories = {name:cat for name,cat,_ in SECTIONS[lane]}
    failures = []
    def topical():
        yield from sections(lane,failures)
    feeds = (trends,x_coverage,topical) if lane == "us" else (bbc,npr,topical)
    weights = {} if random.random()<.15 and not fast else state.get("weights",{})
    for feed in ((trends,) if fast else feeds):
        try:
            for title,url,stamp,platform,heat,topic,summary in feed():
                if platform=="Google Trends US" and heat<1:
                    continue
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
                if LOW_VALUE.search(title) or UNVERIFIED.search(title+" "+article.get("summary","")):
                    continue
                if platform.startswith("X coverage / "):
                    article["source"] = platform.split(" / ",1)[1]
                    article["category"] = "reported X post"
                    heat *= 6
                else:
                    article["category"] = categories.get(platform,"US searches" if lane=="us" else "world news")
                    if platform in categories:
                        heat *= 1.4
                key = digest(topic.strip().casefold().encode())[:20]
                if key in used or url in used or news.topic_id([article]) in used:
                    continue
                article["lane"]=lane
                if not ed.match_story(article,ed.sent(state),now) or (key in recent_topics and not article.get("previous")):
                    continue
                score = ed.score(article,heat,now-stamp,now,recent,weights)
                speed = growth(state,key,now,heat*10000) if platform=="Google Trends US" else 0
                if fast and (speed<1 or heat<5 or now-stamp>10800 or score<65):
                    continue
                score += min(15,speed*10)
                article.update(score=score,rush=fast,growth=round(speed,2))
                ranked.append((score,article,key,platform))
        except Exception as exc:
            failures.append(feed.__name__)
            print(feed.__name__, "unavailable:",type(exc).__name__)
    if failures:
        entry = ed.heartbeat(state,now)
        entry["feed_errors"]=sorted(set(entry.get("feed_errors",[])+failures))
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


def clean_copy(text):
    text = re.sub(r"https?://\S+", "", text.lower().replace("’","'"))
    text = re.sub(r"\bi(?:'d|d)\b", "i would", text)
    return " ".join(re.findall(r"[a-z0-9]+", text))


FRAMES = (
    r"\b(?:i would|would|i d|i)\s+(?:much |honestly )?rather\b.{1,150}\bthan\b",
    r"\btell me\b.{1,120}\bwithout telling me\b",
    r"\bnobody\b.{0,28}\b(?:literally )?no one\b",
    r"\b(?:feels|looks|sounds) like\b.{1,80}\b(?:designed|made|written) by\b",
    r"\b(?:my|the) .{1,35} called (?:and )?(?:it|they) want",
    r"\bif i had a (?:nickel|dollar|penny) for\b",
    r"\b(?:i was today years old|hold my beer|understood the assignment|plot twist|has entered the chat|left the chat|in this economy|asking for a friend|make it make sense|living rent free)\b",
)
PROPS = {
    "spreadsheet": r"\b(?:spread ?sheets?|excel|google sheets?|pivot tables?)\b",
    "paint drying": r"\b(?:watching |watch )?paint dry(?:ing)?\b",
    "bank balance": r"\b(?:bank account|bank balance|checking account|wallet crying)\b",
    "group chat": r"\bgroup (?:chats?|texts?)\b",
    "bingo card": r"\bbingo cards?\b",
}


def repeats(body,title,archive):
    new = clean_copy(body)
    source = clean_copy(title)
    old = [clean_copy(s) for s in archive[-100:]]
    for prop,pattern in PROPS.items():
        if re.search(pattern,new) and not re.search(pattern,source) and any(re.search(pattern,s) for s in old):
            return "reused comparison: "+prop
    for pattern in FRAMES:
        m = re.search(pattern,new)
        if m and any(re.search(pattern,s) for s in old[-30:]):
            if pattern == FRAMES[-1] and not any(m[0] in s for s in old[-30:]):
                continue
            return "repeated joke structure"
    def spans(s,n):
        words=s.split()
        return {" ".join(words[j:j+n]) for j in range(len(words)-n+1)}
    for width,window in ((6,100),(5,20)):
        phrases=spans(new,width)-spans(source,width)
        if phrases and any(phrases & spans(s,width) for s in old[-window:]):
            return "repeated phrase in opening, middle or ending"
    for s in old[-20:]:
        if len(new.split())>=4 and new.split()[-4:]==s.split()[-4:]:
            return "same closing words"
    return ""


def compose(client, article, state, digest):
    sent = [i for i in state["items"].values()
            if i["status"]=="sent" and i.get("file")=="news_v2"]
    history = [i["text"].split("https://")[0].strip()[:260] for i in sent[-20:]]
    archive = [i["text"] for i in sent[-100:]]
    recent = [opening(body) for body in history]
    mode,size,linked = assignment(sum("voice_mode" in i for i in sent))
    fmt = rotation(sum("format" in i for i in sent),"format",["image"]*13+["text"]*5+["link"]*2)
    linked = fmt=="link" or (fmt=="image" and linked)
    brief = dict(mode=mode, history=history, long_term=ed.memory(article,sent), humor=ed.humor(article,mode), cap=250 if linked else 260)
    brief["avoid_props"] = [k for k,v in PROPS.items() if any(re.search(v,clean_copy(t)) for t in archive)]
    evidence = dict(article,section=article.get("lane") or next_lane(state))
    numbers = lambda s: set(re.findall(r"\d+(?:[.,]\d+)*",s))
    for attempt in range(2):
        try:
            draft = client.draft([evidence],size,recent,brief=brief)
        except ValueError:
            print("Malformed draft, pass", attempt+1)
            brief["rewrite"] = "Return JSON with post and image_prompt strings, or skip=true."
            continue
        if not draft:
            print("Writer skipped story")
            return None
        body = draft["text"].strip().translate(str.maketrans({"’":"'", "“":'"', "”":'"', "—":"-", "–":"-"}))
        brief["previous_draft"] = body[:260]
        if (not fresh_voice(body,article["title"],recent) or not 15<=len(body)<=brief["cap"]
                or not body.isascii() or re.search(r"@|https?://|www\.",body)
                or not numbers(body)<=numbers(article["title"])):
            print("Local voice, length or evidence check failed")
            brief["rewrite"] = "Use a fresh opening, correct length, ASCII and only headline numbers."
            continue
        problem = repeats(body,article["title"],archive)
        if problem:
            print("Repeated phrasing")
            brief.update(rewrite=problem+". Change the premise, sentence structure and ending. Use a concrete observation about this story.",
                         humor="Skip analogies, memes and jokes on this rewrite.")
            brief.pop("previous_draft",None)
            continue
        # Retrieve relevant older examples without sending the entire archive.
        terms = news.terms(body)
        matches = [(len(terms & news.terms(s)),s) for s in archive[:-20]]
        similar = [s.split("https://")[0][:260] for count,s in sorted(matches,reverse=True) if count>=2][:4]
        try:
            verdict = client.review(evidence,body,similar+history)
        except ValueError:
            print("Malformed review; retry with fresh draft")
            continue
        if verdict["approve"] is not True:
            print("Editorial rejection")
            brief["rewrite"] = str(verdict.get("reason","Reconsider relevance."))[:240]
            continue
        include = linked or verdict["require_link"] or article.get("category") in ("reported X post","finance")
        if include and len(body)>250:
            brief.update(cap=250,rewrite="Shorten to leave room for the source.")
            continue
        text = body + ("\n\n"+article["url"] if include else "")
        if digest(text.encode()) in state["items"]:
            return None
        article["format"] = "link" if include and fmt=="text" else fmt
        article["voice_mode"] = mode
        return text,draft["image_prompt"]
    return None


def approved_card(text):
    """Render only the reviewed copy, leaving any source URL in the post."""
    import io
    import textwrap
    from PIL import Image, ImageDraw, ImageFont
    canvas = Image.new("RGB", (1024, 1024), "#102039")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((72, 76, 164, 86), fill="#52e3c2")
    draw.text((72, 120), "NIA   /   IN FOCUS", fill="#52e3c2",
              font=ImageFont.truetype("DejaVuSans-Bold.ttf", 30))
    copy = text.split("https://")[0].strip()
    if not copy:
        return None
    for size in range(58, 25, -2):
        font = ImageFont.truetype("DejaVuSans.ttf", size)
        lines = textwrap.fill(" ".join(copy.split()), width=1500 // size)
        bounds = draw.multiline_textbbox((0, 0), lines, font=font, spacing=12)
        if bounds[2] <= 870 and bounds[3] <= 680:
            draw.multiline_text((74, 560 - bounds[3]//2), lines,
                                font=font, spacing=12, fill="#fff9eb")
            out = io.BytesIO()
            canvas.save(out, "JPEG", quality=92)
            return out.getvalue()
    return None


def generate(state, now, inbox, digest, fast=False):
    day = local_day(now)
    start,limit = plan(day)
    if now < start:
        state["next_at"] = start
        return None
    if not open_now(now) or sent_today(state,now) >= limit:
        state["next_at"] = tomorrow(now)
        return None
    current = datetime.fromtimestamp(now, news.ET)
    health = ed.heartbeat(state,now)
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
        pool=ranked_news(state,now,digest,"us",True) if fast else candidates(state,now,digest)
        for article,key,platform in islice(pool,1 if fast else budget):
            state["ai_batches"] += 1
            state["news_attempts"] += 1
            print("Selected",platform,"attempt",state["news_attempts"])
            client = news.Cloudflare(os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"])
            try:
                composed = compose(client, article, state, digest)
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                import traceback
                frame = traceback.extract_tb(exc.__traceback__)[-1]
                print("Invalid draft/review", type(exc).__name__, frame.name, frame.lineno)
                composed = None
            if composed:
                text,prompt = composed
                if article.get("format") in ("text","link"):
                    state["news_slot"]=current.isoformat()
                    state["reject_streak"]=0
                    return text,None,article,key,platform
                style = ed.art_style(article,ed.sent(state))
                article["art"]=style
                seen_images = {h for i in state["items"].values() for h in i.get("image_hashes", [])}
                try:
                    image = prompt and client.illustration(style+". Strong foreground subject filling the frame, rich light, depth and texture. No empty expanses. Symbolic scene only, never recreate an actual event or identifiable person. "+prompt)
                except urllib.error.HTTPError as exc:
                    if exc.code in (401, 403, 429):
                        raise
                    print("Illustration HTTP error", exc.code)
                    image = None
                except (ValueError, OSError, RuntimeError, KeyError, TypeError, IndexError) as exc:
                    print("Illustration error", type(exc).__name__)
                    image = None
                if not image or digest(image) in seen_images:
                    print("Using approved copy card")
                    try:
                        image = approved_card(text)
                        article["art"] = "approved-copy-card"
                    except (OSError, ValueError) as exc:
                        print("Card rendering failed", type(exc).__name__)
                        image = None
                if image and digest(image) not in seen_images:
                    path = inbox/"news-current.jpg"
                    path.write_bytes(image)
                    state["news_slot"] = current.isoformat()
                    state["reject_streak"]=0
                    return text, path, article, key, platform
            state["reject_streak"]=state.get("reject_streak",0)+1
            health["max_rejections"]=max(health.get("max_rejections",0),state["reject_streak"])
            state["skipped_hot"] = (state.get("skipped_hot", []) + [key])[-30:]
            print("Skipped candidate: no approved copy or unique image")
        if fast:
            return None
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
