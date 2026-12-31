import unittest
from datetime import date, datetime, timedelta
import live_news as live
import publisher as pub
import news_v2 as news


class Schedule(unittest.TestCase):
    def test_year(self):
        state = {"items":{}}
        limits = set()
        for d in range(365):
            day = date(2027,1,1)+timedelta(days=d)
            start, limit = live.plan(day)
            limits.add(limit)
            self.assertTrue(live.open_now(start))
            self.assertFalse(live.open_now(start-1))
            self.assertEqual(datetime.fromtimestamp(start,news.ET).hour,8)
            state["items"] = {}
            now = start
            while live.local_day(now) == day:
                lane = live.next_lane(state)
                item = dict(status="sent",lane=lane)
                state["items"][now] = item
                pub.confirmed(state,item,datetime.fromtimestamp(now,news.UTC).isoformat())
                due = state["next_at"]
                self.assertLessEqual(len(state["items"]),limit)
                if live.local_day(due) != day:
                    self.assertEqual(due,live.tomorrow(now))
                    break
                self.assertTrue(85*60 <= due-now <= 108*60)
                now = due
            self.assertGreaterEqual(len(state["items"]),8)
            self.assertLessEqual(abs(sum(1 if i["lane"]=="us" else -1 for i in state["items"].values())),1)
        self.assertEqual(limits,{8,10})

    def test_failures(self):
        state = {"items":{1:dict(status="sent",lane="us"),2:dict(status="failed",lane="world")}}
        self.assertEqual(live.next_lane(state),"world")
        self.assertFalse(pub.quota_is_safe({"remaining":{"15m":149,"24h":586,"30d":99}}))
        midnight = datetime(2027,1,1,0,0,tzinfo=news.ET).timestamp()
        self.assertFalse(live.open_now(midnight))
        self.assertFalse(live.open_now(midnight+28799))
        self.assertEqual(live.next_slot(midnight-60,state),live.plan(date(2027,1,1))[0])


class RetryTests(unittest.TestCase):
    def run_case(self,us,world,results,used=0,prefer="us",image_error=None):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        now = int(live.plan(date(2027,1,1))[0])
        state = dict(items={},ai_day=now//86400,ai_batches=used)
        if prefer=="world":
            state["items"]["old"] = dict(status="sent",lane="us")
        def feed(names):
            for name in names:
                yield name+" opens a downtown theater","https://example.org/"+name,now,name,1,name,None
        with patch.object(live,"sections",return_value=()), patch.object(live,"x_coverage",return_value=()), patch("time.time",return_value=now), patch.object(live,"trends",lambda:feed(us)), patch.object(live,"bbc",lambda:feed(world)), patch.object(live,"npr",lambda:iter([])), patch.object(news,"Cloudflare") as cf, patch.object(live,"compose",side_effect=results) as write, patch.dict(live.os.environ,CLOUDFLARE_ACCOUNT_ID="test",CLOUDFLARE_API_TOKEN="test"), TemporaryDirectory() as tmp:
            cf.return_value.illustration.return_value = b"image"
            cf.return_value.illustration.side_effect = image_error
            out = live.generate(state,now,Path(tmp),pub.digest)
            self.assertEqual(cf.return_value.illustration.call_count,int(bool(out)))
            self.assertEqual(write.call_count,len(results))
            self.assertEqual(state["ai_batches"],used+len(results))
            return out,state,now

    def test_switch_both_ways(self):
        for us,world,first,actual in [([],["London"],"us","world"),(["Denver"],[],"world","us")]:
            out,_,_ = self.run_case(us,world,[("post","art")],prefer=first)
            self.assertEqual(out[2]["lane"],actual)

    def test_same_run_retry(self):
        out,state,_ = self.run_case(["Denver","Denver","Boston"],["London"],[None,None,("post","art")])
        self.assertEqual(out[2]["lane"],"world")
        self.assertEqual(len(set(state["skipped_hot"])),2)

    def test_malformed_candidate_does_not_end_batch(self):
        out,state,_ = self.run_case(["Denver","Boston"],[],[ValueError("invalid draft"),("post","art")])
        self.assertEqual(out[0],"post")
        self.assertEqual(len(state["skipped_hot"]),1)

    def test_invalid_illustration_recovers(self):
        out,_,_ = self.run_case(["Denver"],[],[("Approved commentary","art")],
                                image_error=ValueError("invalid image"))
        self.assertEqual(out[2]["art"],"approved-copy-card")

    def test_approved_card(self):
        from PIL import Image
        import io
        text = "Reviewed commentary on the news. " * 7
        card = live.approved_card(text)
        self.assertEqual(card,live.approved_card(text+"\n\nhttps://example.org"))
        with Image.open(io.BytesIO(card)) as im:
            self.assertEqual(im.size,(1024,1024))
            im.verify()

    def test_cooldown(self):
        for names in ([],["Denver","Boston","Austin","Dallas"]):
            out,state,now = self.run_case(names,[],[None]*min(3,len(names)))
            self.assertIsNone(out)
            self.assertEqual(state["next_at"],now+900)

    def test_budget(self):
        for used in (23,24):
            out,state,now = self.run_case(["Denver","Boston"],[],[None]*(24-used),used)
            self.assertIsNone(out)
            self.assertEqual(state["next_at"],(now//86400+1)*86400)


class Topics(unittest.TestCase):
    def test_x_coverage_is_attributed(self):
        from unittest.mock import patch
        titles = ["Actor posts festival lineup on X - News Desk",
                  "Ticket sales start today - News Desk", "A new tweet",
                  "Hashtag trending on X - News Desk"]
        rows = [(t,"https://example.org",1,"search",1,t,None) for t in titles]
        with patch.object(live,"world_feed",return_value=rows):
            items = list(live.x_coverage())
            self.assertEqual(len(items),1)
            self.assertEqual(items[0][3],"X coverage / News Desk")

    def test_rumors_and_stock_picks(self):
        for title in ("Relationship rumors", "Top stocks to buy now", "Unconfirmed cast"):
            self.assertTrue(live.UNVERIFIED.search(title))
        self.assertFalse(live.UNVERIFIED.search("A new game launches Friday"))

    def test_feed_isolation(self):
        from unittest.mock import patch
        def source(url,name):
            if name=="ESPN":
                return [("Sports","https://example.org",1,name,1,"Sports",None)]
            raise OSError()
        with patch.object(live,"world_feed",side_effect=source):
            self.assertEqual([row[3] for row in live.sections("us")],["ESPN"])


if __name__ == "__main__":
    unittest.main()
