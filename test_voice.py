import json
import unittest
from unittest.mock import patch
import live_news as live
import news_v2 as news


class VoiceTests(unittest.TestCase):
    def test_samples(self):
        title = "League moves the final to Monday night"
        post = "Monday night for a final? I'd take Sunday. Kids ought to be able to stay up for the trophy."
        self.assertTrue(live.fresh_voice(post,title,[]))
        self.assertTrue(live.fresh_voice(
            "France wants cheaper train tickets. I'd judge the plan by what a family pays during school breaks.",
            "France proposes cheaper train tickets",[]))
        for bad in [title+"!", "This changes everything!", "A game changer for fans.",
                    "Monday night for a big game is rough.", "Thoughts?", "Hot take: Monday is fine."]:
            self.assertFalse(live.fresh_voice(bad,title,[live.opening(post)]),bad)

    def test_prompt(self):
        client = news.Cloudflare("a"*32, "test")
        with patch.object(client,"run",return_value={"response":'{"skip":true}'}) as run:
            article = {"section":"world","title":"Test title","summary":"Context"}
            self.assertIsNone(client.draft([article],"short",["another opening"]))
            payload = json.loads(run.call_args.args[1]["messages"][1]["content"])
            self.assertEqual(payload["avoid_openings"],["another opening"])
            self.assertEqual(payload["evidence"],[article])
            self.assertEqual(run.call_count,1)


    def test_rotation(self):
        from collections import Counter
        modes,sizes,links = zip(*(live.assignment(i) for i in range(20)))
        self.assertEqual(sorted(Counter(modes).values()),[2,2,2,2,3,4,5])
        self.assertEqual(Counter(sizes),dict(tiny=3,short=6,medium=7,long=4))
        self.assertEqual(sum(links),6)

    def test_review_and_history(self):
        from unittest.mock import Mock
        items = {i:dict(status="sent",file="news_v2",text=f"old post {i}") for i in range(24)}
        items[24] = dict(status="failed",file="news_v2",text="unpublished")
        article = dict(title="Tickets go on sale Monday",url="https://example.org/news")
        c = Mock()
        c.draft.return_value = dict(text="I'd wait until Monday to compare ticket prices.",image_prompt="art")
        c.review.side_effect = [dict(approve=False,reason="irrelevant"),dict(approve=True,require_link=True)]
        with patch.object(live,"assignment",return_value=("empathy","short",False)):
            text,_ = live.compose(c,article,dict(items=items),lambda data:"id")
            self.assertTrue(text.endswith(article["url"]))
            self.assertEqual(c.review.call_args.args[2],[f"old post {i}" for i in range(4,24)])
            self.assertEqual(c.draft.call_count,2)
            c.review.side_effect = [dict(approve=False)]*2
            self.assertIsNone(live.compose(c,article,dict(items=items),lambda data:"id"))
            c.review.side_effect = [dict(approve=True,require_link=False)]
            self.assertNotIn("https",live.compose(c,article,dict(items=items),lambda data:"id")[0])

    def test_square_no_footer(self):
        import io, base64
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB",(1024,1024),"white").save(buf,"PNG")
        client = news.Cloudflare("a"*32,"test")
        with patch.object(client,"run",return_value={"image":base64.b64encode(buf.getvalue())}) as run:
            im = Image.open(io.BytesIO(client.illustration("Landscape")))
            self.assertEqual(im.size,(1024,1024))
            self.assertEqual(im.crop((0,986,1024,1024)).getextrema(),((255,255),)*3)
            self.assertIn("watermarks",run.call_args.args[1]["prompt"])

    def test_invalid_review(self):
        client = news.Cloudflare("a"*32,"test")
        with patch.object(client,"run",return_value={"response":'{"approve":"yes"}'}):
            with self.assertRaises(ValueError):
                client.review({},"draft",[])


if __name__ == "__main__":
    unittest.main()
