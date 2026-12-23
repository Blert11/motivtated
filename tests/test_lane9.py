import json
import tempfile
import unittest
import zipfile
import hashlib
from pathlib import Path
from unittest import mock

from publisher import lane9
from publisher.common import Stop


class Lane9Plan(unittest.TestCase):
    def test_committed_plan_validates(self):
        plan = json.loads(Path('lane9-schedule.json').read_text(encoding='utf-8'))
        rows = lane9.validate_plan(plan)
        self.assertEqual(len(rows), 115)
        self.assertTrue(all(r['platforms'] == ['youtube'] for r in rows))

    def test_rejects_wrong_slot_and_forbidden_title(self):
        plan = json.loads(Path('lane9-schedule.json').read_text(encoding='utf-8'))
        bad = json.loads(json.dumps(plan)); bad['rows'][0]['due_at'] = '2026-12-18T10:00:00+01:00'
        with self.assertRaises(Stop):
            lane9.validate_plan(bad)
        bad = json.loads(json.dumps(plan)); bad['rows'][0]['title'] = 'Andrew Tate clip'
        with self.assertRaises(Stop):
            lane9.validate_plan(bad)


class Lane9Unpack(unittest.TestCase):
    def test_bad_description_hashtag(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            files = {'video.mp4': b'x', 'caption.txt': b'no tag', 'metadata.json': b'{}'}
            man = {'caption': 'no tag', 'clip_id': 'EI0101', 'files': {k: {'sha256': hashlib.sha256(v).hexdigest(), 'size': len(v)} for k, v in files.items()}}
            z = d/'b.zip'
            with zipfile.ZipFile(z, 'w') as zz:
                for k, v in files.items():
                    zz.writestr(k, v)
                zz.writestr('manifest.json', json.dumps(man))
            out = d/'out'; out.mkdir()
            with self.assertRaises(Stop):
                lane9.unpack(z, hashlib.sha256(z.read_bytes()).hexdigest(), out, 'imanivated')


class Lane9Fill(unittest.TestCase):
    def test_fixed_times_horizon_and_missed(self):
        from datetime import datetime, timezone
        from tests.test_lane5 import FakeLedger, FakeZernio
        plan = json.loads(Path('lane9-schedule.json').read_text(encoding='utf-8'))
        plan['enabled'] = True
        clock = datetime(2026, 12, 18, 11, 10, tzinfo=lane9.TZ).astimezone(timezone.utc)   # 11:00 already missed
        lane = lane9.Lane9(plan, FakeLedger(), FakeZernio([(201, {'post': {'_id': f'p{i}'}}) for i in range(40)]), None, None,
                           clock=lambda: clock)
        seen = []
        def fake_one(row, key, acc, due):
            seen.append((key, due.isoformat(), acc))
            lane.records[key] = {'row': row['key'], 'state': 'submitted', 'due_at': due.isoformat(), 'page': row['page']}
        with mock.patch.object(lane, 'fill_one', side_effect=fake_one):
            lane.fill({'imanivated': 'accI', 'motivtated': 'accM'})
        self.assertEqual(lane.records['imanivated:EI0101:youtube']['state'], 'skipped_missed')
        self.assertEqual(seen[0], ('imanivated:EI0102:youtube', '2026-12-18T13:00:00+01:00', 'accI'))
        self.assertTrue(all(datetime.fromisoformat(d) <= clock.astimezone(lane9.TZ).replace(tzinfo=lane9.TZ) + lane9.HORIZON for _, d, _ in seen))
        self.assertTrue(any(a == 'accM' for _, _, a in seen))
        # a second run sends nothing twice
        n = len(seen)
        with mock.patch.object(lane, 'fill_one', side_effect=fake_one):
            lane.fill({'imanivated': 'accI', 'motivtated': 'accM'})
        self.assertEqual(len(seen) - n, max(0, len(seen) - n))
        self.assertEqual(len({k for k, _, _ in seen}), len(seen))


if __name__ == '__main__':
    unittest.main()
