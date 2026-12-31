import unittest, tempfile
from unittest.mock import Mock,patch
from pathlib import Path
import editorial as e, live_news as l, publisher as p
from datetime import date,datetime

class Editorial(unittest.TestCase):
    def test_formats(self):
        x=[l.rotation(i,"format",["image"]*13+["text"]*5+["link"]*2) for i in range(20)]
        self.assertEqual([x.count(k) for k in ("image","text","link")],[13,5,2])
        self.assertNotIn(e.art_style({"category":"gaming"},[{"art":k} for k in list(e.ART)[:2]]),list(e.ART)[:2])

    def test_no_image(self):
        now=l.plan(date(2027,1,1))[0]
        for fmt in ("text","link"):
            row={"title":"Test article","format":fmt}
            with patch.object(l,"candidates",return_value=iter([(row,"key","feed")])),patch.object(l,"compose",return_value=("post","art")),patch.object(l.news,"Cloudflare") as cf,patch.dict(l.os.environ,CLOUDFLARE_ACCOUNT_ID="test",CLOUDFLARE_API_TOKEN="test"):
                out=l.generate({"items":{}},now,None,p.digest)
                self.assertIsNone(out[1])
                cf.return_value.illustration.assert_not_called()

    def test_time(self):
        day=l.plan(date(2027,1,1))[0]
        row=dict(lane="us",category="sports",title="A final")
        score=lambda t:e.score(row,1,0,t,[],{})
        self.assertGreater(score(day+10*3600),score(day))

    def test_update(self):
        old=dict(headline="Denver football team opens new stadium",picked_at=100)
        self.assertFalse(e.match_story(dict(title=old["headline"]),[old],101))
        new=dict(title="Denver football team stadium announces ticket prices")
        self.assertTrue(e.match_story(new,[old],101))
        self.assertEqual(new["part"],2)
        old["part"]=3
        self.assertFalse(e.match_story(new,[old],101))

    def test_metrics(self):
        api=Mock(remaining={"30d":800,"24h":500,"15m":100})
        api.request.side_effect=lambda q,v:{k:dict(metricsUpdatedAt="today",metrics=[dict(type="reactions",value=int(x)%2)]) for k,x in v.items()}
        state={"items":{j:dict(status="sent",file="news_v2",buffer_id=str(j),category=str(j%2),sent_at="2027-01-01T00:00:00Z") for j in range(20)}}
        e.metrics(state,api,datetime.fromisoformat("2027-01-03T00:00:00+00:00").timestamp())
        self.assertEqual(state["weights"],{"0":.9,"1":1.1})

    def test_monitor(self):
        now=l.plan(date(2027,1,1))[0]
        s=dict(items={})
        factory=Mock()
        self.assertTrue(e.monitor(s,now,factory))
        self.assertFalse(e.monitor(s,now+60,factory))
        factory.assert_not_called()
        self.assertEqual(s["reports"][0]["date"],"2026-12-31")

    def test_text_delivery(self):
        import json,sys
        now=int(l.plan(date(2027,1,1))[0])+60
        rate={"30d":900,"24h":510,"15m":133}
        api=Mock(remaining=rate,reset_in={})
        api.request.return_value={"createPost":{"post":{"id":"abc","status":"sent","sentAt":datetime.fromtimestamp(now,l.news.UTC).isoformat()}}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(p,"STATE",Path(tmp)/"state.json"), patch.object(p,"CONFIG",Path(tmp)/"config.json"),patch.object(p,"Buffer",return_value=api),patch("time.time",return_value=now),patch.object(l,"sample",return_value=False),patch.object(l,"generate",return_value=("Sample test body",None,dict(title="A sample headline",url="https://example.org",lane="us",voice_mode="test",format="text"),"key","feed")):
            p.save(p.CONFIG,dict(posting_enabled=True,source="news_v2",channel_id="test",organization_id="org",monthly_success_limit=1000))
            state=p.initial()
            state["api_rate"]={"remaining":rate,"observed_at":now}
            p.save(p.STATE,state)
            for mode in ["reserve","preflight","mark-send","send","send"]:
                with patch.object(sys,"argv",["publisher.py",mode]):
                    p.main()
            api.upload.assert_not_called()
            self.assertEqual(api.request.call_count,1)
            self.assertNotIn("assets",api.request.call_args.args[1]["input"])
            self.assertEqual(next(iter(json.loads(p.STATE.read_text())["items"].values()))["status"],"sent")

    def test_rush(self):
        t=int(l.plan(date(2027,1,1))[0])
        item=dict(status="sent",file="news_v2",et_date="2027-01-01",sent_at=datetime.fromtimestamp(t,l.news.UTC).isoformat())
        s=dict(items={"one":item},next_at=t+6000,traffic={"a":[[t,20000],[t+2700,50000]]})
        self.assertFalse(l.can_rush(s,t+2699))
        self.assertTrue(l.can_rush(s,t+2700))
        self.assertFalse(l.can_rush(s,t+5000))
        item["rush"]=True
        s["items"]["two"]=item.copy()
        self.assertFalse(l.can_rush(s,t+2700))
        self.assertEqual(l.traffic_value("1.5M+"),1500000)
        self.assertEqual(l.growth({}, "a", t, 50000),0)

    def test_profile_and_filters(self):
        self.assertTrue(l.LOW_VALUE.search("How to watch the finals"))
        self.assertFalse(l.LOW_VALUE.search("Denver wins the finals"))
        self.assertEqual(e.memory({"category":"sports"},[dict(text=str(i),category="sports") for i in range(30)])["older_opinions"],["7","8","9"])
        self.assertIn("No jokes",e.humor(dict(category="sports",title="Player injured"),"dry wit"))

    def test_underperformance(self):
        s=dict(weights={"a":.95})
        e.learn(s,{"a":[0]*5},1,1800000000)
        self.assertEqual(s["weights"]["a"],.95)
        e.learn(s,{"a":[0]*5},1,1800000000+604800)
        self.assertEqual(s["weights"]["a"],.55)

    def test_fast_feed(self):
        now=int(l.plan(date(2027,1,1))[0])
        k=p.digest(b"denver")[:20]
        s=dict(items={},traffic={k:[[now-1200,10000],[now,50000]]})
        row=("Denver wins the final","https://example.org/game",now,"Google Trends US",5,"Denver",None)
        with patch.object(l,"trends",return_value=[row]):
            picks=list(l.ranked_news(s,now,p.digest,"us",True))
            self.assertTrue(picks[0][0]["rush"])
            s["traffic"]={}
            self.assertEqual(list(l.ranked_news(s,now,p.digest,"us",True)),[])
