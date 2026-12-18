"""Find Quran recitation inside Islamic clips and match it to the exact ayah text.
in:  q/cand.json {cid: [[t0, t1], ...]}  +  q/aud/<cid>.opus
out: q/quran.json {cid: [{t0, t1, key, score, asr, words: [[t0, t1, word], ...]}]}"""
import json, re, subprocess, urllib.request, numpy as np
from faster_whisper import WhisperModel
from rapidfuzz import fuzz

def get(ed):
    return json.loads(urllib.request.urlopen(f'https://api.alquran.cloud/v1/quran/{ed}', timeout=120).read())['data']['surahs']
clean, simple = get('quran-simple-clean'), get('quran-simple')
V = []
for sc, ss in zip(clean, simple):
    for ac, as_ in zip(sc['ayahs'], ss['ayahs']):
        V.append((f"{sc['number']}:{ac['numberInSurah']}", ac['text'], as_['text']))
json.dump(V, open('q/verses.json', 'w'), ensure_ascii=False)

def norm(t):
    t = re.sub(r'[\u064B-\u0652\u0670\u06D6-\u06ED\u0640]', '', t)
    t = re.sub('[إأآٱا]', 'ا', t).replace('ة', 'ه').replace('ى', 'ي').replace('ؤ', 'و').replace('ئ', 'ي')
    t = re.sub(r'[^\u0621-\u064A ]', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()
VN = [norm(v[1]) for v in V]

m = WhisperModel('medium', device='cpu', compute_type='int8')
cand = json.load(open('q/cand.json'))
out = {}
for cid, spans in cand.items():
    a = np.frombuffer(subprocess.check_output(['ffmpeg', '-v', 'error', '-i', f'q/aud/{cid}.opus', '-f', 's16le', '-ac', '1', '-ar', '16000', '-']), np.int16).astype(np.float32) / 32768
    res = []
    for t0, t1 in spans:
        s0, s1 = max(0, t0 - 0.4), min(len(a) / 16000, t1 + 0.4)
        segs, info = m.transcribe(a[int(s0 * 16000):int(s1 * 16000)], language='ar', beam_size=5, word_timestamps=True, vad_filter=False)
        ws = [[round(s0 + w.start, 2), round(s0 + w.end, 2), w.word.strip()] for s in segs for w in (s.words or [])]
        txt = norm(' '.join(w[2] for w in ws))
        if len(txt.replace(' ', '')) < 8: continue
        scores = sorted(((fuzz.partial_ratio(txt, VN[i] + ' ' + (VN[i + 1] if i + 1 < len(V) else '')), i) for i in range(len(V))), reverse=True)[:3]
        top = []
        for sc, i in scores:
            al = fuzz.partial_ratio_alignment(txt, VN[i] + ' ' + (VN[i + 1] if i + 1 < len(V) else ''))
            top.append({'key': V[i][0], 'idx': i, 'score': round(sc, 1), 'dest': [al.dest_start, al.dest_end]})
        print(cid, t0, t1, top[0]['key'], top[0]['score'], txt[:80], flush=True)
        res.append({'t0': t0, 't1': t1, 'asr': txt, 'top': top, 'words': ws})
    out[cid] = res
json.dump(out, open('q/quran.json', 'w'), ensure_ascii=False, indent=0)
