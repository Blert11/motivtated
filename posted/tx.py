import json, subprocess, os
import numpy as np
from faster_whisper import WhisperModel
want = json.load(open('posted/want.json'))
assets = {}
for l in subprocess.check_output(['gh', 'api', 'repos/Blert11/motivtated/releases?per_page=100', '--paginate', '-q', '.[]|tojson']).decode().splitlines():
    r = json.loads(l)
    for l2 in subprocess.check_output(['gh', 'api', f"repos/Blert11/motivtated/releases/{r['id']}/assets?per_page=100", '--paginate', '-q', '.[]|tojson']).decode().splitlines():
        a = json.loads(l2); n = a['name'][:-4]
        if a['name'].endswith('.zip') and n in want and n not in assets: assets[n] = (r['tag_name'], a['name'])
m = WhisperModel('small.en', device='cpu', compute_type='int8')
out = json.load(open('posted/tx.json')) if os.path.exists('posted/tx.json') else {}
for n in want:
    if n in out and out[n]: continue
    if n not in assets: out[n] = None; continue
    tag, name = assets[n]
    subprocess.run(['gh', 'release', 'download', tag, '-p', name, '-O', 'z.zip', '--clobber'], check=True)
    subprocess.run(['unzip', '-o', '-q', 'z.zip', 'video.mp4'], check=True)
    a = np.frombuffer(subprocess.check_output(['ffmpeg', '-v', 'error', '-i', 'video.mp4', '-f', 's16le', '-ac', '1', '-ar', '16000', '-']), np.int16).astype(np.float32) / 32768
    segs, _ = m.transcribe(a, beam_size=1, vad_filter=True)
    out[n] = ' '.join(s.text.strip() for s in segs)
    print(n, out[n][:90], flush=True)
json.dump(out, open('posted/tx.json', 'w'), indent=0)
