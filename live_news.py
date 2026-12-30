"""Live Shuying lane. Only independent news pairs are eligible."""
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


def select_pair(state):
    used = set()
    for item in state["items"].values():
        used.update(item.get("sources", []))
        used.add(item.get("topic"))
    for pair in news.recent_news():
        if news.topic_id(pair) in used or any(a["url"] in used for a in pair):
            continue
        a, b = [news.terms(x["title"]) for x in pair]
        if len(a & b) < 4 or len(a & b)/len(a | b) < .55:
            continue
        if any(re.search(r"(?i)\b(killed|dead|shooting|murder|rape|suicide|election|war|bombing|alleged|arrested)\b", x["title"]) for x in pair):
            continue
        return pair


def generate(state, now, inbox, digest):
    current = slot(now)
    if not current or current.isoformat() == state.get("news_slot"):
        return None
    try:
        if state.get("news_attempt_slot") != current.isoformat():
            state.update(news_attempt_slot=current.isoformat(), news_attempts=0)
        if state["news_attempts"] >= 3:
            return None
        pair = select_pair(state)
        if not pair:
            print("No fresh matching reports")
            state["next_at"] = now + 900
            return None
        state["news_attempts"] += 1
        client = news.Cloudflare(os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"])
        index = sum(i["status"]=="sent" and i.get("file")=="news_v2" for i in state["items"].values())
        draft = client.draft(pair,news.length_for(index))
        if draft:
            body = draft["text"].strip().translate(str.maketrans({"’":"'", "“":'"', "”":'"', "—":"-", "–":"-"}))
            numbers = lambda s: set(re.findall(r"\d+(?:[.,]\d+)*",s))
            common = numbers(pair[0]["title"]) & numbers(pair[1]["title"])
            text = body + "\n\n" + pair[0]["url"] + "\n" + pair[1]["url"]
            if (len(body)<=220 and body.isascii() and not re.search(r"@|https?://|www\.",body)
                    and numbers(body)<=common and digest(text.encode()) not in state["items"]
                    and all(len(x["url"])<500 and not re.search(r"\s", x["url"]) for x in pair)):
                image = client.illustration(draft["image_prompt"])
                if digest(image) not in {h for i in state["items"].values() for h in i.get("image_hashes",[])}:
                    path = inbox/"news-current.jpg"
                    path.write_bytes(image)
                    state["news_slot"] = current.isoformat()
                    return text, path, pair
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
