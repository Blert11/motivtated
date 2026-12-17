"""Deterministic lane-9 bundles: python build_bundles.py <bmeta.json> <video_dir> <out_dir> [expected.json]"""
import hashlib, json, sys, zipfile, os
bm = json.load(open(sys.argv[1])); vd, od = sys.argv[2], sys.argv[3]
os.makedirs(od, exist_ok=True)
out = {}
for b in bm:
    files = {'video.mp4': open(f"{vd}/{b['render_id']}.mp4", 'rb').read(), 'caption.txt': b['caption'].encode(),
             'metadata.json': b['metadata'].encode()}
    man = {'version': 1, 'clip_id': b['cid'], 'page': b['page'], 'caption': b['caption'],
           'files': {k: {'sha256': hashlib.sha256(v).hexdigest(), 'size': len(v)} for k, v in files.items()}}
    files['manifest.json'] = json.dumps(man, ensure_ascii=False).encode()
    p = f"{od}/{b['cid']}.zip"
    with zipfile.ZipFile(p, 'w', zipfile.ZIP_STORED) as z:
        for k in ('video.mp4', 'caption.txt', 'metadata.json', 'manifest.json'):
            zi = zipfile.ZipInfo(k, date_time=(2026, 12, 17, 0, 0, 0)); zi.external_attr = 0o644 << 16
            z.writestr(zi, files[k])
    h = hashlib.sha256(open(p, 'rb').read()).hexdigest(); out[b['cid'] + '.zip'] = h
if len(sys.argv) > 4:
    exp = json.load(open(sys.argv[4]))
    assert exp == out, [k for k in exp if exp[k] != out.get(k)]
    print('verified', len(out))
else:
    json.dump(out, open(os.environ.get('EXPECTED', 'expected.json'), 'w'), indent=1); print('wrote', len(out))
