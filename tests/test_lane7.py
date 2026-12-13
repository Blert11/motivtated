import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from publisher import lane7


class FakeLedger:
    def __init__(self):
        self.data = {'organization_id': 'org'}

    def save(self):
        pass


class FakeBuffer:
    def __init__(self, waiting):
        self.waiting = waiting

    def pending(self, org, channel_ids):
        return [{'channelId': c} for c, n in self.waiting.items() for _ in range(n)]


CH = {'motivtated:tiktok': 't', 'motivtated:instagram': 'i', 'motivtated:facebook': 'f'}


class Lane7Tests(unittest.TestCase):
    def plan(self):
        return json.loads(Path('lane7-schedule.json').read_text(encoding='utf-8'))

    def test_plan_validates(self):
        rows = lane7.validate_plan(self.plan())
        for page in ('motivtated', 'imanivated'):
            mine = [r for r in rows if r['page'] == page]
            self.assertTrue(mine)
            days = {}
            for r in mine:
                days[r['due_at'][:10]] = days.get(r['due_at'][:10], 0) + 1
                self.assertEqual(r['platforms'], ['tiktok', 'instagram', 'facebook'])
            self.assertTrue(all(n <= 5 for n in days.values()))   # five a day per page
        self.assertEqual([r['clip_id'] for r in rows if r['page'] == 'imanivated'][0], 'SI0009')   # from post 9
        self.assertEqual([r['clip_id'] for r in rows if r['page'] == 'motivtated'][0], 'SM0009')

    def test_rejects_sixth_post_same_day(self):
        plan = self.plan()
        first = plan['rows'][0]
        extra = dict(first, key=first['page']+':SI0099', clip_id='SI0099', asset_name='SI0099.zip',
                     due_at=first['due_at'][:11]+'23:00:00+01:00')
        plan['rows'].insert(5, extra)
        with self.assertRaises(Exception):
            lane7.validate_plan(plan)

    def test_fill_respects_horizon_and_full_queue(self):
        plan = self.plan()
        rows = [r for r in plan['rows'] if r['page'] == 'motivtated']
        first = datetime.fromisoformat(rows[0]['due_at'])
        calls = []
        lane = lane7.Lane7(plan, 'motivtated', FakeLedger(), FakeBuffer({'t': 10, 'i': 3, 'f': 0}), None, None,
                           clock=lambda: first - timedelta(hours=2))
        lane.fill_row = lambda row, todo, counts: calls.append((row['clip_id'], [p for p, _, _ in todo]))
        lane.fill(CH)
        self.assertTrue(calls)
        self.assertTrue(all('tiktok' not in ps for _, ps in calls))   # TikTok queue is full
        horizon = first - timedelta(hours=2) + lane7.HORIZON
        due = {r['clip_id']: datetime.fromisoformat(r['due_at']) for r in rows}
        self.assertTrue(all(due[c] <= horizon for c, _ in calls))

    def test_missed_time_is_skipped(self):
        plan = self.plan()
        row = [r for r in plan['rows'] if r['page'] == 'motivtated'][0]
        first = datetime.fromisoformat(row['due_at'])
        lane = lane7.Lane7(plan, 'motivtated', FakeLedger(), FakeBuffer({}), None, None, clock=lambda: first)
        lane.fill_row = lambda *a: None
        lane.fill({'motivtated:tiktok': 't'})
        self.assertEqual(lane.records[row['key']+':tiktok']['state'], 'skipped_missed')


if __name__ == '__main__':
    unittest.main()
