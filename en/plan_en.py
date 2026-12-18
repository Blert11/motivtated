"""clips_en.json: English-caption YouTube versions of the new batch for @imanivated / @motivtated."""
import json, re, random
from titles_en import TITLES, SKIP

SQ = json.load(open('/home/claude/en/sq_clips.json'))
WORDS = json.load(open('/home/claude/en/words.json'))
rng = random.Random(23)

WPU = {'bebas': 1, 'build': 4, 'accent': 3, 'mixed': 3, 'redkey': 3, 'coolv': 2, 'cinzel': 3, 'boldital': 3, 'gold': 3, 'tiny': 4}
MAXC = {'bebas': 14, 'build': 24, 'accent': 20, 'mixed': 22, 'redkey': 20, 'coolv': 16, 'cinzel': 18, 'boldital': 22, 'gold': 20, 'tiny': 26}
# word-by-word and mixed styles lead the rotation, the rest of the library fills in
ROT = ['cinzel', 'boldital', 'tiny']   # 2026-12-18: the three styles Blert liked (0010, 0012, 0014)
FRAMES = ['full', 'p34', 'full', 'p11', 'full']   # real 3:4 / 1:1 files, no blurred bars
STOP = set('the a an and or but so to of in on at for with from by as is are was were be been being it its this that these those i you he she we they me him her us them my your his our their not no do does did have has had will would can could should just like what when where who why how all any some very really then than there here about into out up down over again more most also only even still yeah okay right know going gonna'.split())
PROPER = {}
PROF = [(r'(?i)fuck', 'f*ck'), (r'(?i)shit', 'sh*t'), (r'(?i)bitch', 'b*tch')]

def clean(w):
    w = w.strip()
    if re.search(r'[\u0600-\u06FF]', w):
        return 'Alhamdulillah' if 'الحمد' in w else ''
    for a, b in PROF: w = re.sub(a, b, w)
    w = w.replace('“', '').replace('”', '').replace('"', '')
    w = re.sub(r'^-+|-+$', '', w)
    return w

def units_for(ws, style, dur):
    ws = [[a, b, clean(t)] for a, b, t in ws]
    ws = [w for w in ws if w[2]]
    # glue ASR fragments like "a .m." / "two -way" onto the previous word
    out = []
    for w in ws:
        if out and (w[2].startswith('.') or w[2].startswith("'")) and w[0] - out[-1][1] < 0.15:
            out[-1][1] = w[1]; out[-1][2] += w[2]
        else:
            out.append(list(w))
    ws = out
    PROPER.clear()
    for k, w in enumerate(ws):   # capitalised mid-sentence = a name (Musa, Allah, Quran ...): keep its case in lower-case styles
        prev = ws[k - 1][2] if k else '.'
        PROPER[id(w)] = w[2][:1].isupper() and w[2] != 'I' and not re.search(r'[.?!]$', prev)
    groups, cur = [], []
    for k, w in enumerate(ws):
        if cur:
            text = ' '.join(x[2] for x in cur + [w])
            gap = w[0] - cur[-1][1]
            end_punct = re.search(r'[.?!,;:]$', cur[-1][2])
            if len(cur) >= WPU[style] or len(text) > MAXC[style] or gap > 0.45 or (end_punct and len(cur) >= 1 and style != 'bebas'):
                groups.append(cur); cur = []
        cur.append(w)
    if cur: groups.append(cur)
    units = []
    for g in groups:
        disp = [[a, b, re.sub(r'[,;:]$', '', t).rstrip('.') if not t.endswith('...') else t] for a, b, t in g]
        disp = [d for d in disp if d[2]]
        if not disp: continue
        cand = [re.sub(r"[^\w']", '', d[2]) for d in disp]
        cand = [x for x in cand if x.lower() not in STOP and len(x) > 3]
        key = max(cand, key=len) if cand else None
        t0 = max(0.0, disp[0][0] - 0.04)
        units.append([round(t0, 3), round(disp[-1][1] + 0.22, 3), ' '.join(d[2] for d in disp), key, [[round(a, 3), round(b, 3), t, int(PROPER.get(id(d0), False))] for (a, b, t), d0 in zip(disp, g)]])
    for k in range(len(units) - 1):
        nx = units[k + 1][0]
        if nx < units[k][0] + 0.12: nx = units[k + 1][0] = round(units[k][0] + 0.12, 3)
        e = max(units[k][1], units[k][0] + 0.18)
        if e > nx or nx - e < 0.6: e = nx
        units[k][1] = round(e, 3)
    if units: units[-1][1] = round(min(dur - 0.05, units[-1][1] + 0.3), 3)
    return units

clips = []
n = {'islam': 0, 'motiv': 0}
for c in SQ:
    cid = c['id']
    if cid in SKIP: continue
    page = c['page']; i = n[page]; n[page] += 1
    e = dict(c)
    e['style'] = ROT[(i + (0 if page == 'islam' else 1)) % len(ROT)]
    fr = FRAMES[(i + (0 if page == 'islam' else 2)) % len(FRAMES)]
    e['frame'] = fr
    e['en_units'] = units_for(WORDS[cid], e['style'], c['dur'])
    e['units'] = []
    e['title'] = TITLES[cid]
    e['handle'] = '@imanivated' if page == 'islam' else '@motivtated'
    e['logo'] = 'IM-White.png' if page == 'islam' else 'MT-Snake.png'
    e['logo_h'] = 64 if page == 'islam' else 92
    e['outro'] = {'name': 'IMANIVATED', 'handle': '@imanivated', 'accent': '233,199,140'} if page == 'islam' else \
                 {'name': 'MOTIVTATED', 'handle': '@motivtated', 'accent': '86,224,160'}
    e['id'] = ('EI_' if page == 'islam' else 'EM_') + cid
    e['srcid'] = cid
    clips.append(e)

if __name__ == '__main__':
    json.dump(clips, open('/home/claude/sqw/clips_en.json', 'w'), ensure_ascii=False, indent=0)
    for c in clips:
        print(c['id'], c['page'], c['style'], c['frame'], c['dur'], len(c['en_units']), c['title'])
