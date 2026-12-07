import sys,json
from faster_whisper import WhisperModel
s=sys.argv[1]
m=WhisperModel('small.en',device='cpu',compute_type='int8')
import subprocess,numpy as np
a=np.frombuffer(subprocess.run(['ffmpeg','-v','error','-i',f'in/{s}.ogg','-f','s16le','-ac','1','-ar','16000','-'],capture_output=True).stdout,np.int16).astype(np.float32)/32768
segs,_=m.transcribe(a,word_timestamps=True,vad_filter=True,beam_size=5)
out=[{'s':g.start,'e':g.end,'t':g.text.strip(),'w':[[w.start,w.end,w.word.strip()] for w in g.words]} for g in segs]
json.dump(out,open(f'{s}.json','w')); print(s,len(out))
