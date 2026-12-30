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


if __name__ == "__main__":
    unittest.main()
