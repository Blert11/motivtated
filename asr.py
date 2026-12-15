import sys, json, numpy as np
from faster_whisper import WhisperModel
s = sys.argv[1]
m = WhisperModel('medium', device='cpu', compute_type='int8')
a = np.fromfile(f'in/{s}.raw', np.int16).astype(np.float32) / 32768
segs, info = m.transcribe(a, word_timestamps=True, vad_filter=True, beam_size=5, language=(sys.argv[2] if len(sys.argv) > 2 else None))
out = [{'s': g.start, 'e': g.end, 't': g.text.strip(), 'w': [[w.start, w.end, w.word.strip()] for w in g.words]} for g in segs]
json.dump({'lang': info.language, 'prob': info.language_probability, 'segs': out}, open(f'{s}.json', 'w'))
print(s, info.language, len(out))
# batch 2026-12-15
