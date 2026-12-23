"""Lane 9: English-caption clips as YouTube Shorts through Zernio (asked by Blert on 2026-12-17).

The 2026-12-15 batch re-made with English captions: Islamic clips go to the imanivated YouTube channel, motivation
clips to the motivtated channel (same Zernio accounts as lane 5). Clips whose moment was already posted on that
channel were left out before planning. Fixed times from lane9-schedule.json, five a day per channel at 11:00, 13:00,
15:00, 19:00 and 21:00 Europe/Budapest, so they never land on lane 5's even hours.

Packages are `EI####.zip` / `EM####.zip` assets of the `english-yt` release (video.mp4, caption.txt = the YouTube
description, metadata.json, manifest.json). Media go to the public `lane9-media` release and are deleted 2 h after
posting. Same safety rules as lane 5: a create is never retried after an unclear answer, every transition is saved
before the next call, one failing post never stops the others, a missed time is skipped (never posted late).
"""
import argparse
import json
import os
import re
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path

from . import lane2, lane5
import subprocess

from .bundles import MAX_VIDEO
from .common import Stop, env, now, require, sha256
from .github import GitHub, GitHubLedger

TZ = lane2.TZ
RELEASE = 'english-yt'
ID_RE = {'motivtated': r'EM\d{4}', 'imanivated': r'EI\d{4}'}
TAGS = {'motivtated': '#motivtated', 'imanivated': '#imanivated'}
SLOTS = [(11, 0), (13, 0), (15, 0), (19, 0), (21, 0)]
HORIZON = timedelta(hours=48)
LEAD = timedelta(minutes=20)
MAX_SECONDS = 180            # Shorts limit


class Lane9Ledger(GitHubLedger):
    PATH = 'lane9-state.json'


class Media(lane2.Media):
    TAG = 'lane9-media'

    def release(self):
        if not self._release:
            rel = self.gh.request('GET', f'/releases/tags/{self.TAG}', missing_ok=True)
            if not rel:
                rel = self.gh.request('POST', '/releases', {'tag_name': self.TAG, 'target_commitish': self.branch,
                                      'name': 'Lane 9 media (temporary)', 'body': 'English Shorts waiting to post; removed after posting.',
                                      'draft': False, 'prerelease': True})
            self._release = rel
        return self._release


SHAPES = {(1080, 1920), (1080, 1440), (1080, 1080), (1920, 1080)}   # 9:16, 3:4, square, and 16:9 for low-res sources


def probe(video, max_seconds=MAX_SECONDS):
    try:
        p = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(video)],
                           capture_output=True, text=True, encoding='utf-8', timeout=60, check=True)
        result = json.loads(p.stdout)
        v = next(s for s in result['streams'] if s['codec_type'] == 'video')
        a = next(s for s in result['streams'] if s['codec_type'] == 'audio')
        duration = float(result['format']['duration'])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, StopIteration):
        raise Stop('ffprobe failed or media lacks video/audio.') from None
    require(v['codec_name'] == 'h264' and a['codec_name'] == 'aac', 'Posting requires H.264 video and AAC audio.')
    require((v['width'], v['height']) in SHAPES, 'Expected a 1080x1920, 1080x1440, 1080x1080 or 1920x1080 export.')
    require(3 <= duration <= max_seconds, f'Expected clip duration between 3 and {max_seconds} seconds.')
    return {'duration_seconds': duration, 'width': v['width'], 'height': v['height']}


def unpack(bundle, expected_hash, directory, page):
    require(sha256(bundle) == expected_hash, 'Bundle SHA256 does not match the plan.')
    names = {'video.mp4', 'caption.txt', 'metadata.json', 'manifest.json'}
    with zipfile.ZipFile(bundle) as z:
        require(set(z.namelist()) == names and len(z.namelist()) == 4, 'Unexpected bundle members.')
        for info in z.infolist():
            require(info.file_size <= (MAX_VIDEO if info.filename == 'video.mp4' else 1 << 20), 'Member too large.')
            (directory/info.filename).write_bytes(z.read(info))
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    for name, exp in manifest['files'].items():
        p = directory/name
        require(p.stat().st_size == exp['size'] and sha256(p) == exp['sha256'], f'{name} hash mismatch.')
    caption = (directory/'caption.txt').read_text(encoding='utf-8').strip()
    require(caption == manifest['caption'] and TAGS[page] in caption, 'Bad description.')
    require(not re.search(r'\btate\b', caption, re.I), 'Forbidden name in the description.')
    probe(directory/'video.mp4', max_seconds=MAX_SECONDS)
    return manifest


def validate_plan(plan):
    require(plan.get('version') == 1 and plan.get('enabled') in (True, False), 'Unsupported lane-9 plan.')
    seen, last, per_day = set(), {}, {}
    for row in plan['rows']:
        page = row['page']
        require(page in ID_RE and re.fullmatch(ID_RE[page], row['clip_id']), 'Bad page/clip ID.')
        require(row['key'] == page+':'+row['clip_id'] and row['key'] not in seen, 'Duplicate or bad row key.')
        seen.add(row['key'])
        require(re.fullmatch(r'[0-9a-f]{64}', row['bundle_sha256']), 'Bad bundle digest.')
        require(row['asset_name'] == row['clip_id']+'.zip', 'Bad asset name.')
        require(row.get('platforms') == ['youtube'], 'YouTube only.')
        require(0 < len(row.get('title') or '') <= 100 and not re.search(r'\btate\b', row['title'], re.I), 'Bad title.')
        due = lane2.parse_time(row['due_at']).astimezone(TZ)
        require((due.hour, due.minute) in SLOTS and due.second == 0, 'Unexpected slot.')
        require(page not in last or due > last[page], 'Times must increase per page.')
        last[page] = due
        per_day[(page, due.date())] = per_day.get((page, due.date()), 0)+1
        require(per_day[(page, due.date())] <= len(SLOTS), 'Too many posts in one day for this page.')
    return plan['rows']


class Lane9(lane5.Lane5):
    def __init__(self, plan, ledger, zernio, media, gh, clock=None):
        super().__init__({'version': 1, 'enabled': True, 'slots': {'motivtated': ['11:00'], 'imanivated': ['11:00']}, 'rows': []},
                         ledger, zernio, media, gh, None, clock)
        self.plan, self.rows = plan, validate_plan(plan)

    def load(self, row, directory):
        bundle = directory/'input.zip'
        lane2.download_asset(self.gh, RELEASE, row['asset_name'], bundle, row['bundle_sha256'])
        content = directory/'content'
        content.mkdir()
        manifest = unpack(bundle, row['bundle_sha256'], content, row['page'])
        require(manifest['clip_id'] == row['clip_id'], 'Package clip ID differs from the plan.')
        return manifest, content

    def fill(self, accounts):
        new = 0
        for row in self.rows:
            if new >= 16:
                break
            page, key = row['page'], row['key']+':youtube'
            acc = accounts.get(page)
            if not acc:
                continue
            old = self.records.get(key)
            if old and not (old['state'] == 'failed_before_submit' and old.get('attempts', 1) < 3):
                continue
            due = lane2.parse_time(row['due_at'])
            if due <= self.clock()+LEAD:
                self.records[key] = {'row': row['key'], 'clip_id': row['clip_id'], 'page': page, 'platform': 'youtube',
                                     'channel_id': acc, 'due_at': row['due_at'], 'state': 'skipped_missed'}
                self.report['skipped_missed'].append(key)
                continue
            if due > self.clock()+HORIZON:
                continue
            try:
                self.fill_one(row, key, acc, due)
            except Exception as exc:
                msg = str(exc)[:300] if isinstance(exc, Stop) else type(exc).__name__
                prev = (old or {}).get('attempts', 0)
                self.records[key] = {'row': row['key'], 'clip_id': row['clip_id'], 'page': page, 'platform': 'youtube',
                                     'channel_id': acc, 'due_at': row['due_at'], 'state': 'failed_before_submit',
                                     'attempts': prev+1, 'error': msg, 'created_at': now()}
                if prev+1 >= 3:
                    self.records[key]['state'] = 'skipped'
                self.event(key, 'failed_before_submit')
                self.report['problems'].append(f"{row['key']}: {msg[:200]}")
            new += 1


def cancel_all(lane):
    """Delete every scheduled Zernio post of this lane and its media (emergency stop); never creates anything."""
    report = {'cancelled': [], 'problems': []}
    for key, rec in lane.records.items():
        if rec.get('state') not in ('submitted', 'needs_attention', 'cancel_requested') or not rec.get('zernio_post_id'):
            continue
        pid = rec['zernio_post_id']
        code, answer = lane.zernio.call('DELETE', '/posts/'+pid)
        gone = code in (200, 202, 204, 404)
        if not gone:
            report['problems'].append(f'{key}: delete answered {code} {json.dumps(answer)[:200]}')
            continue
        check, after = lane.zernio.call('GET', '/posts/'+pid)
        status = (after.get('post', after) or {}).get('status') if isinstance(after, dict) else None
        rec['state'] = 'cancelled' if check == 404 or status in ('deleted', 'cancelled') else 'cancel_requested'
        rec['zernio_status_after_cancel'] = status
        rec['cancelled_at'] = now()
        report['cancelled'].append({'key': key, 'post': pid, 'delete': code, 'after': check, 'status': status})
        lane.ledger.save()
    for key, rec in lane.records.items():
        if rec.get('state', '').startswith('cancel') and rec.get('media') and not rec.get('media_deleted_at'):
            try:
                lane.media.delete(rec['media'])
                rec['media_deleted_at'] = now()
            except Exception as exc:
                report['problems'].append(f'{key}: media delete {type(exc).__name__}')
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--plan', type=Path, default=Path('lane9-schedule.json'))
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    plan = json.loads(args.plan.read_text(encoding='utf-8'))
    rows = validate_plan(plan)
    if args.dry_run:
        print(json.dumps({'validation': 'passed', 'rows': len(rows)}))
        return
    if not os.environ.get('ZERNIO_API_KEY'):
        print(json.dumps({'waiting': 'ZERNIO_API_KEY secret is not set; nothing done.'}))
        return
    gh = GitHub(env('GITHUB_REPOSITORY'), env('GITHUB_TOKEN'))
    ledger = Lane9Ledger(gh)
    ledger.initialize()
    media = Media(GitHub(env('MEDIA_GITHUB_REPOSITORY'), env('MEDIA_GITHUB_TOKEN')), env('MEDIA_PUBLIC_BASE_URL'))
    lane = Lane9(plan, ledger, lane5.Zernio(env('ZERNIO_API_KEY')), media, gh)
    if plan.get('cancel_all'):
        report = cancel_all(lane)
        ledger.data['last_run'] = {'at': now(), 'status': 'cancelled', 'report': report}
        ledger.save()
        print(json.dumps(report, ensure_ascii=False))
        return
    try:
        report = lane.run() if plan.get('enabled') else {'enabled': False}
        status = 'ok'
    except Exception as exc:
        report = {**lane.report, 'error': str(exc)[:600] if isinstance(exc, Stop) else type(exc).__name__}
        status = 'stopped'
    ledger.data['last_run'] = {'at': now(), 'status': status, 'report': report}
    ledger.save()
    print(json.dumps(report, ensure_ascii=False))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        Path(os.environ['GITHUB_STEP_SUMMARY']).write_text('Lane 9 (English Shorts via Zernio)\n\n```json\n'+json.dumps(report, indent=2, ensure_ascii=False)+'\n```\n')
    if status != 'ok':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
