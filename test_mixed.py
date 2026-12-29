from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch
import mixed
import publisher as p

class MixedTest(unittest.TestCase):
    def test_clock(self):
        state = p.initial()
        cfg = p.load(p.CONFIG, {})
        for minutes in (70, 90):
            with patch.object(p.random, 'randint', return_value=minutes) as draw:
                p.confirmed(state, cfg, '1970-01-01T00:01:00Z')
                draw.assert_called_once_with(70, 90)
                self.assertEqual(state["next_at"], 60+minutes*60)

    def test_rotation(self):
        state = p.initial()
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            for kind in mixed.KINDS * 4:
                recent = p.recent_image_hashes(state)
                key, text, images, mode = mixed.options(state, {"goal":3000}, folder, recent)[0]
                self.assertEqual(kind, mode)
                self.assertNotIn(key, state["items"])
                self.assertEqual(len(text.split('\n\n')), 3)
                if kind == 'goal':
                    self.assertIn('Road to 3,000', text)
                path, h = images[0]
                self.assertNotIn(h, recent)
                self.assertLess(path.stat().st_size, 5000000)
                item = dict(file=mode, text=text, images=[path.name], image_hashes=[h], status="sent")
                state["items"][key] = item
                path.unlink()
                mixed.restore(item, folder)
                self.assertEqual(p.digest(path.read_bytes()), h)
