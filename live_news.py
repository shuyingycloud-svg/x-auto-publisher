"""Live Shuying lane. Select one fresh article with measured public interest."""
from datetime import datetime, timedelta
import os
import re
import urllib.error
import news_v2 as news


def slot(now):
    local = datetime.fromtimestamp(now, news.ET)
    if not news.in_window(local):
        return None
    return max((s for s in news.daily_slots(local.date()) if s <= local), default=None)


def next_slot(now):
    local = datetime.fromtimestamp(now, news.ET)
    slots = news.daily_slots(local.date()) + news.daily_slots(local.date()+timedelta(days=1))
    return next(s.timestamp() for s in slots if s.timestamp() >= now+85*60)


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
                   stamp,"Google Trends US",traffic/10000, row.findtext("title"))


def front_page():
    data = news.read_json("https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30",timeout=12)
    for row in data["hits"]:
        points, comments = row.get("points") or 0, row.get("num_comments") or 0
        if points >= 100 or (points >= 50 and comments >= 50):
            yield (row.get("title"),row.get("url"),row["created_at_i"],
                   "Hacker News", (points+comments*.5)/100, row.get("title"))


def select_hot(state, now, digest):
    used = set()
    for item in state["items"].values():
        used.update(item.get("sources", []))
        used.add(item.get("topic"))
        used.add(item.get("trend_key"))
    used.update(state.get("skipped_hot", []))
    ranked = []
    for feed in (trends, front_page):
        try:
            for title,url,stamp,platform,heat,topic in feed():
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
                key = digest(topic.strip().casefold().encode())[:20]
                if key in used or url in used or news.topic_id([article]) in used:
                    continue
                score = heat / (1+(now-stamp)/10800)
                ranked.append((score,article,key,platform))
        except Exception as exc:
            print(feed.__name__, "unavailable:",type(exc).__name__)
    print("Eligible trending links:",len(ranked))
    if ranked:
        score,article,key,platform = max(ranked,key=lambda r:r[0])
        print("Selected",platform,"score",round(score,2))
        return article,key,platform


def generate(state, now, inbox, digest):
    current = slot(now)
    if not current or current.isoformat() == state.get("news_slot"):
        return None
    try:
        if state.get("news_attempt_slot") != current.isoformat():
            state.update(news_attempt_slot=current.isoformat(), news_attempts=0)
        if state["news_attempts"] >= 3:
            return None
        selected = select_hot(state, now, digest)
        if not selected:
            print("No eligible trending links")
            state["next_at"] = now + 900
            return None
        article,key,platform = selected
        state["news_attempts"] += 1
        client = news.Cloudflare(os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"])
        index = sum(i["status"]=="sent" and i.get("file")=="news_v2" for i in state["items"].values())
        draft = client.draft([article],news.length_for(index))
        if draft:
            body = draft["text"].strip().translate(str.maketrans({"’":"'", "“":'"', "”":'"', "—":"-", "–":"-"}))
            numbers = lambda s: set(re.findall(r"\d+(?:[.,]\d+)*",s))
            common = numbers(article["title"])
            text = body + "\n\n" + article["url"]
            if (len(body)<=220 and body.isascii() and not re.search(r"@|https?://|www\.",body)
                    and numbers(body)<=common and digest(text.encode()) not in state["items"]):
                image = client.illustration(draft["image_prompt"])
                if digest(image) not in {h for i in state["items"].values() for h in i.get("image_hashes",[])}:
                    path = inbox/"news-current.jpg"
                    path.write_bytes(image)
                    state["news_slot"] = current.isoformat()
                    return text, path, article, key, platform
        state["skipped_hot"] = (state.get("skipped_hot", []) + [key])[-30:]
        print("Draft skipped by editorial checks")
        state["next_at"] = now + 1200
    except urllib.error.HTTPError as exc:
        if exc.code in (401,403):
            raise
        print("News or AI provider unavailable",exc.code)
        state["next_at"] = now + (3600 if exc.code==429 else 900)
    except (ValueError,OSError,RuntimeError,KeyError,TypeError,IndexError) as exc:
        print("No usable news or illustration",type(exc).__name__)
        state["next_at"] = now + 900
    return None
