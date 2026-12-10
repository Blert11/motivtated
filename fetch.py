"""Materialise only the inputs one clip needs (partial clone + sparse checkout)."""
import json, os, subprocess, sys
cid = sys.argv[1]
c = next(x for x in json.load(open(os.environ.get('CLIPS', 'clips.json'))) if x['id'] == cid)
need = {f"in/{c['src']}", f"in/music/{c['music']}"}
need |= {f'in/broll/{b[2]}' for b in c.get('broll', [])}
need |= {f'in/{p}' for p in c.get('chapters', [])}
subprocess.run(['git', 'sparse-checkout', 'add', *['/' + p for p in sorted(need)]], check=True)
print('fetched', sorted(need))
