import unittest
from unittest.mock import Mock
from datetime import datetime, date, timezone
from pathlib import Path
import tempfile,json
import news_v2 as n

class TestNews(unittest.TestCase):
    def test_eastern_schedule_dst(self):
        for day in (date(2026,12,30),date(2027,7,10)):
            for count in (8,10,12):
                slots=n.daily_slots(day,count)
                self.assertEqual(len(slots),count)
                self.assertTrue(all(n.in_window(s.astimezone(timezone.utc)) for s in slots))
                self.assertEqual(len(set(slots)),count)
        self.assertFalse(n.in_window(datetime(2026,12,30,12,59,tzinfo=timezone.utc)))
        self.assertTrue(n.in_window(datetime(2026,12,30,13,0,tzinfo=timezone.utc)))
        self.assertFalse(n.in_window(datetime(2026,12,31,5,0,tzinfo=timezone.utc)))
        self.assertTrue(n.in_window(datetime(2027,7,10,12,0,tzinfo=timezone.utc)))
    def test_ratios(self):
        self.assertEqual([n.length_for(i) for i in range(100)].count("medium"),50)
        self.assertEqual([n.length_for(i) for i in range(100)].count("short"),40)
        self.assertEqual([n.length_for(i) for i in range(100)].count("long"),10)
    def test_sources(self):
        now=datetime(2026,12,30,15,0,tzinfo=timezone.utc)
        def row(url, title, ts="20261230T140000Z"):
            return n.normalize_article({"url":url,"title":title,"seendate":ts},now)
        a=row("https://a.test/a","New solar battery factory opens in Texas")
        b=row("https://b.test/b","Solar battery factory opens in Texas today")
        c=row("https://www.a.test/c","Solar battery factory opens in Texas today")
        self.assertTrue(n.pair_articles([a,b]))
        self.assertEqual(n.pair_articles([a,c]),[])
        self.assertIsNone(row("https://b.test/b","A story about old battery factories","20261229T140000Z"))
        self.assertIsNone(row("file:///etc/passwd","A headline about solar batteries"))
    def test_preview_and_draft_only(self):
        pair=[{"source":"a.test","title":"Solar battery factory opens in Texas","url":"https://a.test/a"},
              {"source":"b.test","title":"Texas solar battery factory opens","url":"https://b.test/b"}]
        c=Mock()
        c.draft.return_value={"text":"A solar production milestone.","image_prompt":"Abstract solar cells"}
        c.illustration.return_value=b"test-image"
        with tempfile.TemporaryDirectory() as tmp:
            for lane in ["x_trend_draft","independent_news"]:
                d=n.preview(pair,0,c,tmp,lane)
                self.assertEqual(d["status"],"preview_only")
                self.assertTrue(d["requires_review"])
                self.assertTrue((Path(tmp)/d["image"]).exists())
                self.assertEqual(d["lane"],lane)
        with self.assertRaises(ValueError):
            n.preview(pair,0,c,"unused","automatically_publish_trend")
        c.draft.return_value=None
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(n.preview(pair,0,c,tmp))
            self.assertEqual(list(Path(tmp).iterdir()),[])
    def test_no_key_no_network(self):
        with self.assertRaises(ValueError):
            n.Cloudflare("","")
        with self.assertRaises(ValueError):
            n.daily_slots(date(2026,12,30),13)

if __name__=="__main__":
    unittest.main()
