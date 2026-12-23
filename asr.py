import sys, json, os, numpy as np
from faster_whisper import WhisperModel
s = sys.argv[1]
lang = sys.argv[2] if len(sys.argv) > 2 else None
model = os.environ.get('MODEL', 'medium')
off = float(os.environ.get('OFF', 0))
m = WhisperModel(model, device='cpu', compute_type='int8', cpu_threads=int(os.environ.get('THREADS', 4)))
a = np.fromfile(f'in/{s}.raw', np.int16).astype(np.float32) / 32768
segs, info = m.transcribe(a, word_timestamps=True, vad_filter=True, beam_size=5, language=lang)
out = [{'s': g.start + off, 'e': g.end + off, 't': g.text.strip(), 'w': [[w.start + off, w.end + off, w.word.strip()] for w in g.words]} for g in segs]
name = os.environ.get('NAME', s)
json.dump({'lang': info.language, 'prob': info.language_probability, 'segs': out}, open(f'{name}.json', 'w'))
print(name, info.language, len(out))
