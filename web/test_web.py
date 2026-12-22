"""The replay page must show what the model computes. Run from the repo root:
python -B -m unittest discover -s web
"""
import json
import re
import unittest

import build

PAGE = json.loads(re.search(r'const PAGE=(.*);\n', (build.WEB / 'index.html').read_text(encoding='utf-8')).group(1))
RUNS = {s['limit']: s['frames'] for s in PAGE['scenarios']}


class TestWeb(unittest.TestCase):
    def test_files_match_a_fresh_model_run(self):
        self.assertEqual(build.stale(build.build()), [])

    def test_automatic_control_keeps_each_limit(self):
        for limit, frames in RUNS.items():
            self.assertEqual(len(frames), 96)
            self.assertLessEqual(max(f[1] for f in frames), limit)
            self.assertGreater(max(f[0] for f in frames), limit)  # without control the day would break it

    def test_control_off_ignores_the_limit(self):
        self.assertEqual(len({tuple(f[0] for f in frames) for frames in RUNS.values()}), 1)

    def test_lower_limit_sheds_more(self):
        sheds = [sum(f[2] for f in RUNS[limit]) for limit in sorted(RUNS)]
        self.assertEqual(sheds, sorted(sheds, reverse=True))

    def test_over_limit_flags(self):
        for limit, frames in RUNS.items():
            for f in frames:
                self.assertEqual(f[3], (f[0] > limit) + 2 * (f[1] > limit))

    def test_page_is_offline_and_plain(self):
        for path in [build.WEB / 'index.html', *(build.WEB / 'src').glob('*'), build.ROOT / 'WEB-HANDOVER.md']:
            self.assertNotRegex(path.read_text(encoding='utf-8'), '[\u2013\u2014]', path.name)
        self.assertNotRegex((build.WEB / 'index.html').read_text(encoding='utf-8'), r'(src|href)="(https?:)?//')


if __name__ == '__main__':
    unittest.main()
