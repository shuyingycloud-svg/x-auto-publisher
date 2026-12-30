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


if __name__ == "__main__":
    unittest.main()
