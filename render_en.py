"""English caption versions for the @imanivated / @motivtated YouTube Shorts.

Same picture pipeline as render.py (frames, head lock, grade, b-roll, music, watermark), but the captions are the
English caption library used on those pages before: word-by-word and mixed-font styles, timed from the real word
timings (en_units in clips_en.json: [[t0, t1, text, key, [[wt0, wt1, word], ...]], ...]).
Captions sit fixed in the lower part of the frame (halfway between the middle and the bottom).
"""
import json, os, sys, re
from PIL import ImageFont
import render as R

FILES = {
    'Bebas Neue': 'BebasNeue-Regular.ttf', 'Montserrat ExtraBold': 'Montserrat-ExtraBold.ttf', 'Montserrat Black': 'Montserrat-Black.ttf',
    'Montserrat SemiBold': 'Montserrat-SemiBold.ttf', 'Cinzel SemiBold': 'Cinzel-SemiBold.ttf', 'Coolvetica': 'coolvetica rg.otf',
    'Helvetica Neue': 'HelveticaNeueBold.otf', 'Playfair Display SemiBold': 'PlayfairDisplay-SemiBold.ttf', 'Poppins Bold': 'Poppins-Bold.ttf',
}
#           font                         size bold primary         spacing case
STY = {
    'bebas':    ('Bebas Neue',                128, 0, '&H00EDE6DC', 2, 'upper'),   # one word at a time, big
    'build':    ('Montserrat ExtraBold',       74, 0, '&H00FFFFFF', 0, 'norm'),    # words appear one by one along the line
    'accent':   ('Coolvetica',                 86, 0, '&H00FFFFFF', 0, 'lower'),   # spoken word lights up orange
    'mixed':    ('Montserrat Black',           78, 0, '&H00FFFFFF', 0, 'lower'),   # heavy sans + small italic serif words
    'redkey':   ('Montserrat ExtraBold',       76, 0, '&H00FFFFFF', 0, 'upper'),   # red keyword
    'coolv':    ('Coolvetica',                 90, 0, '&H00FFFFFF', 0, 'lower'),
    'cinzel':   ('Cinzel SemiBold',            66, 0, '&H00E6EEF2', 4, 'upper'),
    'boldital': ('Helvetica Neue',             72, 1, '&H00FFFFFF', 0, 'norm'),    # long words in italic
    'gold':     ('Playfair Display SemiBold',  80, 0, '&H006AC4E9', 0, 'norm'),
    'tiny':     ('Montserrat SemiBold',        48, 0, '&H00FFFFFF', 4, 'upper'),
}
WPU = {'bebas': 1, 'build': 4, 'accent': 3, 'mixed': 3, 'redkey': 3, 'coolv': 2, 'cinzel': 3, 'boldital': 3, 'gold': 3, 'tiny': 4}
MAXC = {'bebas': 14, 'build': 24, 'accent': 20, 'mixed': 22, 'redkey': 20, 'coolv': 16, 'cinzel': 18, 'boldital': 22, 'gold': 20, 'tiny': 26}
SMALL = set('a an the of to in on at for and or but so is it i you we be my your me as if by with that this are was'.split())
RED, ORANGE = '&H2A23E8&', '&H2B8AFF&'

_F = {}
def tw(text, font, size, sp=0):
    k = (font, size)
    if k not in _F: _F[k] = ImageFont.truetype(f"fonts/{FILES[font]}", size)
    return _F[k].getlength(text) + sp * len(text)

def case(w, style, proper=0):
    c = STY[style][5]
    if c == 'upper': return w.upper()
    if c == 'lower':
        if proper or re.match(r"(?i)^(allah|musa|quran|islam|muhammad|ramadan|fajr|jannah|i|i'm|i'll|i've|i'd)\b", w): return w[:1].upper() + w[1:]
        lw = w.lower()
        return re.sub(r'\ballah\b', 'Allah', re.sub(r'^i$', 'I', lw))
    return w

def build_ass_en(units, style, path):
    W, H = R.W, R.H
    font, size, bold, col, sp, _ = STY[style]
    maxw = 940
    x, y = W // 2, H // 2   # 2026-12-18: captions in the centre
    ev = []
    for u in units:
        t0, t1, text, key, wts = u
        words = [case(w[2], style, w[3] if len(w) > 3 else 0) for w in wts]
        disp = ' '.join(words)
        sz = size
        wg = tw(disp, font, size, sp)
        if wg > maxw: sz = max(int(size * maxw / wg), int(size * 0.55))
        a = '\\fad(90,40)\\blur4\\t(0,140,\\blur0.6)'
        iskey = lambda w: key and re.sub(r"[^\w']", '', w.lower()) == key.lower()
        if style == 'accent':
            for k, wt in enumerate(wts):
                a0 = t0 if k == 0 else wt[0]
                a1 = wts[k + 1][0] if k < len(wts) - 1 else t1
                if a1 <= a0: continue
                body = ' '.join(('{\\c' + ORANGE + '}' + w + '{\\c&HFFFFFF&}') if j == k else w for j, w in enumerate(words))
                ev.append((a0, a1, f'{{\\fs{sz}\\fad({90 if k == 0 else 0},0)}}' + body))
            continue
        if style == 'build':
            parts = []
            for k, (wt, w) in enumerate(zip(wts, words)):
                ms = max(0, int((wt[0] - t0) * 1000))
                parts.append(w if ms == 0 else f'{{\\alpha&HFF&\\t({ms},{ms + 90},\\alpha&H00&)}}' + w)
            ev.append((t0, t1, f'{{\\fs{sz}\\blur3\\t(0,120,\\blur0.6)}}' + ' '.join(parts)))
            continue
        if style == 'redkey':
            body = ' '.join(('{\\c' + RED + '}' + w + '{\\c' + col + '}') if iskey(w) else w for w in words)
        elif style == 'boldital':
            body = ' '.join(('{\\i1}' + w + '{\\i0}') if (len(w) >= 5 and w.lower() not in SMALL) else w for w in words)
        elif style == 'mixed':
            body = ' '.join(('{\\fnPlayfair Display\\i1\\b0\\fs' + str(int(sz * 0.62)) + '}' + w + '{\\fnMontserrat Black\\i0\\fs' + str(sz) + '}')
                            if w.lower() in SMALL else w for w in words)
        elif style == 'gold':
            body = '{\\i1}' + disp
        else:
            body = disp
        if style in ('bebas', 'redkey', 'coolv', 'mixed'):
            a += '\\fscx108\\fscy108\\t(0,160,\\fscx100\\fscy100)'
        ev.append((t0, t1, f'{{\\fs{sz}{a}}}' + body))
    pos = f'\\an5\\pos({x},{y})'
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},{col},&H00FFFFFF,&H00000000,&H90000000,{bold},0,0,0,100,100,{sp},0,1,0,3,5,0,0,0,1
Style: Handle,Montserrat SemiBold,{R.HANDLE_SZ},&H38FFFFFF,&H00FFFFFF,&H00000000,&HB0000000,0,0,0,0,100,100,1,0,1,0,2,4,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f'Dialogue: 1,{R.ts(a0)},{R.ts(a1)},Default,,0,0,0,,{{{pos}}}{txt}' for a0, a1, txt in ev]
    lines += R.HANDLE_EVENTS
    open(path, 'w', encoding='utf-8').write(hdr + '\n'.join(lines) + '\n')

def _patched(units, style, path):
    build_ass_en(CUR['en_units'], style, path)

CUR = {}
R.build_ass = _patched

if __name__ == '__main__':
    clips = json.load(open(os.environ.get('CLIPS', 'clips_en.json')))
    want = sys.argv[1:]
    for c in clips:
        if not want or c['id'] in want:
            CUR.clear(); CUR.update(c)
            print(R.render(c), flush=True)
