"""Video Shqip renderer: one 9:16 clip with Albanian captions.

clips.json entry:
  id, page ('islam' | 'motiv'), src (segment file in in/), dur, style, frame, grade,
  units [[t0, t1, text, key?], ...]  (Albanian display units, clip-relative seconds)
  music, music_t (start offset), zooms [t, ...], broll [[t, d, file, file_t], ...]
Islam clips show the speaker with a head-locked crop and a few mosque cutaways.
Motiv clips never show the speaker: the whole clip is dark luxury B-roll under the voice.
"""
import json, os, sys, subprocess, math
import numpy as np, cv2

W, H, FPS = 1080, 1920, 60
CAP_Y = H // 2                              # captions fixed in the centre
FONTS = os.path.abspath('fonts')
OUT = 'out'

def sm(v): v = min(1, max(0, v)); return v * v * (3 - 2 * v)

# ---------------------------------------------------------------- captions (ASS)
def ts(t):
    t = max(0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f'{h}:{m:02d}:{s:05.2f}'

STY = {
    # caption looks taken from the @muslimani.ideal references: geometric sans (Poppins), max 2 lines, centred.
    #          measure font file          em  case
    'ig':      ('SQ Inter Bold',     'SQInterBold.ttf',        44, 'norm',  None, None, 0),   # Instagram-style: small text, own box per line
    'box':     ('Poppins SemiBold',  'Poppins-SemiBold.ttf',   68, 'norm',  None, None, 0),   # clean white Poppins, whole caption fades + settles (Blert likes this one: STB2_1)
    'twotone': ('Poppins Bold',      'Poppins-Bold.ttf',       66, 'norm',  None, None, 0),   # line 1 medium, line 2 bold, red keyword
    'glitch':  ('Poppins Bold',      'Poppins-Bold.ttf',       66, 'norm',  None, None, 0),   # RGB split that settles, gold/red keyword
    'punch':   ('Montserrat Black',  'Montserrat-Black.ttf',   66, 'upper', None, None, 0),   # heavy caps, red keyword; short lines go big & red
    # 2026-12-23: animated serif captions (sentence case, whole phrase animates as one unit, max 2 lines)
    'srf_rise':   ('DM Serif Display', 'DMSerifDisplay-Italic.ttf', 70, 'norm', None, None, 0),         # italic serif rises out of a soft blur
    'srf_letter': ('Editorial Today', 'EditorialToday-Regular.otf', 74, 'norm', None, None, 0),         # letters blur in one after another
    'srf_two':    ('Gloock', 'Gloock-Regular.ttf', 72, 'norm', None, None, 0),                         # Gloock line + warm Fraunces italic line
    'srf_glow':   ('Cormorant Garamond SemiBold', 'CormorantGaramond-SemiBoldItalic.ttf', 98, 'norm', None, None, 0),  # big italic with a soft halo
    # 2026-12-24 (Blert): simple captions only. The whole phrase fades in softly, nothing slides, no letter-by-letter.
    'crimson':   ('Crimson Text', 'CrimsonText-Bold.ttf', 72, 'norm', None, None, 0),               # classic serif, bold (Blert picked it 2026-12-24)
    'srf_book':  ('Noto Serif Medium', 'NotoSerif-Medium.ttf', 60, 'norm', None, None, 0),            # small book serif + soft shadow (@deen9.2 ref)
    'sora':      ('SQ Sora SemiBold', 'SQSoraSemiBold.ttf', 64, 'norm', None, None, 0),            # clean geometric sans (Blert picked it 2026-12-24)
    'ital_gold': ('Poppins SemiBold', 'Poppins-SemiBoldItalic.ttf', 58, 'norm', None, None, 0),       # small yellow italic (@heartinverses19 ref)
    'mont':      ('Montserrat Medium', 'Montserrat-Medium.ttf', 58, 'norm', None, None, 3),           # small tracked Montserrat (@motivated_____ ref), sentence case
    # uppercase + small (Blert 2026-12-24: "some captions with uppercase and smaller text")
    'caps_mont': ('Montserrat Medium', 'Montserrat-Medium.ttf', 44, 'upper', None, None, 4),          # tiny tracked caps, like the @motivated_____ ref
    'caps_pop':  ('Poppins SemiBold', 'Poppins-SemiBold.ttf', 46, 'upper', None, None, 2),
    'caps_sora': ('SQ Sora SemiBold', 'SQSoraSemiBold.ttf', 44, 'upper', None, None, 3),
    'caps_crim': ('Crimson Text', 'CrimsonText-Bold.ttf', 52, 'upper', None, None, 3),
}
SIMPLE = ('crimson', 'srf_book', 'sora', 'ital_gold', 'mont', 'caps_mont', 'caps_pop', 'caps_sora', 'caps_crim')
GOLDY = '&H42D7F5&'
SERIF = ('srf_rise', 'srf_letter', 'srf_two', 'srf_glow')
CREAM, WARM = '&HDCEEF7&', '&H8CC8F2&'
IGC = 0
IG_SCHEMES = [   # (line-1 text, line-2 text, box)  ASS BGR colours; boxes ~88% opaque
    ('&H2AE0F5&', '&HFFFFFF&', '&H1E000000&'),   # yellow + white on black (the reference)
    ('&HFFFFFF&', '&HFFFFFF&', '&H1E000000&'),   # white on black
    ('&H111111&', '&H111111&', '&H10F4F4F4&'),   # black on white
    ('&HC8F0A0&', '&HFFFFFF&', '&H1E2A2A12&'),   # mint + white on deep teal
    ('&H111111&', '&H111111&', '&H1028D2F5&'),   # black on yellow
]
RED, GOLD, BOXC = '&H3B3BE8&', '&H4EC1F2&', '&H2E55F2&'
SMALL = set('e i a në të në me për nga që se si do ka ky kjo ai ajo ti ne ju ata unë u po jo mos as ose por edhe dhe tek te deri pa mbi nën prej the of'.split())

from PIL import ImageFont
_FC = {}
def text_w(text, size, style):
    f = STY[style][1]; sp = STY[style][6]
    if (f, size) not in _FC: _FC[(f, size)] = ImageFont.truetype(f'fonts/{f}', size)
    extra = 0.9 * size if re.search(r'(xh\.sh|a\.s)\.', text, re.I) else 0      # room for the Arabic name
    return _FC[(f, size)].getlength(text) * 1.03 + sp * len(text) + extra

_R = {}
def ass_size(sz, style):
    f = STY[style][1]
    if f not in _R:
        a, d = ImageFont.truetype(f'fonts/{f}', 100).getmetrics(); _R[f] = 100 / (a + d)
    return int(round(sz / _R[f]))

def width_guess(text, size, font):
    return len(text) * size * 0.43

import re
def arabic(body, font, sz, sp=0):
    """sacred names keep their honorific and get the Arabic after them (no tracking: it breaks Arabic joining)"""
    ar = int(sz * 0.85)
    body = re.sub(r'((?:ALLAH|Allah|allah)\w*(?:\{[^}]*\})*\s+(?:\{[^}]*\})*(?:XH\.SH\.|xh\.sh\.)(?:\{[^}]*\})*)', lambda m: m.group(1) + f' {{\\fnNoto Naskh Arabic\\fs{ar}\\fsp0\\i0}}الله{{\\fn{font}\\fs{sz}\\fsp{sp}}}', body)
    body = re.sub(r'((?:MUHAMED|Muhamed|muhamed)\w*(?:\{[^}]*\})*\s+(?:\{[^}]*\})*(?:A\.S\.|a\.s\.)(?:\{[^}]*\})*)', lambda m: m.group(1) + f' {{\\fnNoto Naskh Arabic\\fs{ar}\\fsp0\\i0}}محمد ﷺ{{\\fn{font}\\fs{sz}\\fsp{sp}}}', body)
    return body

def two_lines(words, sz, style, maxw):
    """None if it can't fit on 2 lines, else the break index list ([] = one line)"""
    if text_w(' '.join(words), sz, style) <= maxw: return []
    best = None
    for c in range(len(words) - 1):
        a, b = text_w(' '.join(words[:c + 1]), sz, style), text_w(' '.join(words[c + 1:]), sz, style)
        if max(a, b) <= maxw and (best is None or max(a, b) < best[0]): best = (max(a, b), c)
    return [best[1]] if best else None

def split_caption(t0, t1, words):
    """split one caption in two (at punctuation near the middle), timing by characters"""
    n = len(words); mid = n / 2
    cands = [i for i in range(max(1, n // 2 - 4), min(n - 2, n // 2 + 4) + 1) if re.search(r'[.,!?:;]$', words[i])]
    c = min(cands, key=lambda i: abs(i + 0.5 - mid)) if cands else n // 2 - 1
    la, lb = len(' '.join(words[:c + 1])), len(' '.join(words[c + 1:]))
    tm = t0 + (t1 - t0) * la / (la + lb)
    return [(t0, tm, words[:c + 1]), (tm, t1, words[c + 1:])]

def fit(t0, t1, words, size, style, maxw):
    """-> list of (t0, t1, words, size, cuts) each at most 2 lines"""
    for f in (1.0, 0.92, 0.85):
        sz = int(size * f); cuts = two_lines(words, sz, style, maxw)
        if cuts is not None: return [(t0, t1, words, sz, cuts)]
    if len(words) <= 1:                       # a single word that is too wide: just shrink it
        sz = int(size * min(1.0, maxw / max(1, text_w(words[0] if words else '', size, style))))
        return [(t0, t1, words, max(10, sz), [])]
    out = []
    for a, b, ws in split_caption(t0, t1, words): out += fit(a, b, ws, size, style, maxw)
    return out

def join(ws, cuts):
    out = ''
    for k, w in enumerate(ws):
        out += w + ('\\N' if k in cuts else (' ' if k < len(ws) - 1 else ''))
    return out

def split_lines(txt, lh):
    """one event per line, so the gap between the 2 lines is set by us (fonts like Poppins have a big built-in line gap)"""
    m = re.match(r'^(\{[^}]*\})', txt)
    head, rest = (m.group(1), txt[m.end():]) if m else ('', txt)
    parts = rest.split('\\N')
    if len(parts) == 1: return [txt]
    out = []
    for i, p in enumerate(parts):
        dy = (i - (len(parts) - 1) / 2) * lh
        h = re.sub(r'\\pos\(([-\d.]+),([-\d.]+)\)', lambda m: f'\\pos({m.group(1)},{float(m.group(2)) + dy:.1f})', head)
        h = re.sub(r'\\move\(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+)', lambda m: f'\\move({m.group(1)},{float(m.group(2)) + dy:.1f},{m.group(3)},{float(m.group(4)) + dy:.1f}', h)
        out.append(h + p)
    return out

def build_ass(units, style, path):
    font, ffile, size, case, _k, _c, sp = STY[style]
    land = W > H
    maxw = 1500 if land else 920
    if land: size = int(size * 0.95)
    ev = []
    x, y = W // 2, CAP_Y
    for i, u in enumerate(units):
        if len(u) > 4 and u[4] == 'ar':      # Quran recitation: the exact ayah text in Arabic
            aw = u[2].split()
            atx = u[2] if len(re.sub(r'[\u064B-\u065F\u0670\u06D6-\u06ED]', '', u[2])) <= 24 or len(aw) < 3 else ' '.join(aw[:(len(aw) + 1) // 2]) + '\\N' + ' '.join(aw[(len(aw) + 1) // 2:])
            ev.append((150, u[0], u[1], 1, 'Arab', f'{{\\pos({x},{y})\\fad(160,140)\\blur3\\t(0,220,\\blur0.6)}}' + atx))
            continue
        key = (u[3] if len(u) > 3 else None) or ''
        kk = ''          # no highlighted words: the whole caption is one unit
        text = u[2].upper() if case == 'upper' else u[2]
        words = text.split(' ')
        big = style == 'punch' and len(words) <= 3
        sz0 = int(size * 1.6) if big else size
        for t0, t1, ws, sz, cuts in fit(u[0], u[1], words, sz0, style, maxw):
            fs = ass_size(sz, style)
            lh = sz * (0.98 if case == 'upper' else 0.95)     # tight line spacing (Blert 2026-12-24: smaller; caps keep room for Ë/Ç marks)
            if style == 'ig': lh = fs + 2 * 10 + 2               # boxes sit just apart
            iskey = lambda w: kk and w.lower().strip('.,!?:;"') == kk
            if style == 'ig':             # small text, each line on its own box; the whole phrase fades in together
                c1, c2, bx = IG_SCHEMES[IGC % len(IG_SCHEMES)]
                if cuts:
                    body = '{\\c' + c1 + '}' + ' '.join(ws[:cuts[0] + 1]) + '\\N{\\c' + c2 + '}' + ' '.join(ws[cuts[0] + 1:])
                else:
                    body = '{\\c' + c1 + '}' + ' '.join(ws)
                intro = f'\\pos({x},{y})\\3c&H{bx[4:]}\\3a{bx[:4]}&\\fad(150,110)\\fscx103\\fscy103\\t(0,200,\\fscx100\\fscy100)'
                ev.append((lh, t0, t1, 1, 'IG', f'{{\\fs{fs}{intro}}}' + arabic(body, font, fs)))
                continue
            if style in SIMPLE:           # whole phrase fades in, no movement
                plain = join(ws, cuts)
                fade = f'\\pos({x},{y})\\fad(150,110)\\blur3\\t(0,200,\\blur0.6)'
                if style == 'crimson':
                    tag = '\\b1\\bord0.8\\shad2.2\\4a&H60&'
                elif style == 'sora':
                    tag = '\\bord0.8\\shad2\\4a&H70&'
                elif style == 'srf_book':
                    tag = '\\bord0.6\\shad2.4\\4a&H5A&'
                elif style == 'ital_gold':
                    tag = '\\i1\\c' + GOLDY + '\\bord0.8\\shad1.8\\4a&H70&'
                elif style == 'caps_crim':
                    tag = f'\\b1\\fsp{sp}\\bord0.6\\shad1.8\\4a&H68&'
                elif style.startswith('caps_'):
                    tag = f'\\fsp{sp}' + ('\\1a&H14&' if style == 'caps_mont' else '') + '\\bord0.6\\shad1.6\\4a&H70&'
                else:   # mont
                    tag = f'\\fsp{sp}\\1a&H18&\\bord0.6\\shad1.6\\4a&H78&'
                ev.append((lh, t0, t1, 1, 'Default', f'{{\\fs{fs}{fade}{tag}}}' + arabic(plain, font, fs, sp)))
                continue
            if style == 'box':            # whole caption fades/scales in together, no per-word lighting
                intro = f'\\pos({x},{y})\\fad(160,120)\\fscx106\\fscy106\\blur4\\t(0,240,\\fscx100\\fscy100\\blur0.8)'
                ev.append((lh, t0, t1, 1, 'Default', f'{{\\fs{fs}{intro}}}' + arabic(join(ws, cuts), font, fs)))
                continue
            if style == 'twotone':
                c2 = lambda w: ('{\\c' + RED + '}' + w + '{\\c&HFFFFFF&}') if iskey(w) else w
                if cuts:
                    l1, l2 = ws[:cuts[0] + 1], ws[cuts[0] + 1:]
                    body = '{\\fnPoppins Medium}' + ' '.join(map(c2, l1)) + '\\N{\\fnPoppins Bold\\fs' + str(int(fs * 1.06)) + '}' + ' '.join(map(c2, l2))
                else:
                    body = ' '.join(map(c2, ws))
                intro = f'\\pos({x},{y})\\fad(170,130)\\blur4\\t(0,240,\\blur0.8)'      # no slide
                ev.append((lh, t0, t1, 1, 'Default', f'{{\\fs{fs}{intro}}}' + arabic(body, 'Poppins Bold', fs)))
                continue
            if style == 'glitch':
                kc = GOLD if i % 2 else RED
                body = join([('{\\c' + kc + '}' + w + '{\\c&HFFFFFF&}') if iskey(w) else w for w in ws], cuts)
                plain = join(ws, cuts)
                for dx, col, lay in ((-1, '&H2020FF&', 0), (1, '&HFFFF20&', 0)):   # red / cyan ghosts that snap in
                    ghost = (f'{{\\move({x + dx * 16},{y},{x + dx * 3},{y},0,260)\\fs{fs}\\1c{col}\\1a&H70&\\bord0\\shad0\\blur1.5'
                             f'\\fad(90,120)}}' + arabic(plain, font, fs))
                    ev.append((lh, t0, t1, lay, 'Default', ghost))
                main = f'{{\\pos({x},{y})\\fs{fs}\\fad(90,120)\\blur3\\t(0,200,\\blur0.7)}}' + arabic(body, font, fs)
                ev.append((lh, t0, t1, 1, 'Default', main))
                continue
            if style in SERIF:
                plain = join(ws, cuts); sacred = bool(re.search(r'(xh\.sh|a\.s)\.', plain, re.I))
                if style == 'srf_letter' and not sacred:
                    body, k = '', 0
                    for ch in plain.replace('\\N', '\n'):
                        if ch == '\n': body += '\\N'; continue
                        d0 = 40 + k * 16; k += 1
                        body += ch if ch == ' ' else f'{{\\alpha&HFF&\\blur7\\t({d0},{d0 + 230},\\alpha&H00&\\blur0.5)}}{ch}'
                    intro = f'\\move({x},{y + 10},{x},{y},0,420)\\fad(0,130)\\shad1.6\\4a&H70&'
                    ev.append((lh, t0, t1, 1, 'Default', f'{{\\fs{fs}{intro}}}' + body))
                    continue
                if style == 'srf_two':
                    if cuts:
                        l1, l2 = ws[:cuts[0] + 1], ws[cuts[0] + 1:]
                        body = '{\\c' + CREAM + '}' + ' '.join(l1) + '\\N{\\fnFraunces 72pt SemiBold\\i1\\c' + WARM + '\\fs' + str(int(fs * 1.04)) + '}' + ' '.join(l2)
                    else:
                        body = '{\\c' + CREAM + '}' + plain
                    intro = f'\\pos({x},{y})\\fad(200,130)\\fscx107\\fscy107\\blur6\\t(0,300,0.7,\\fscx100\\fscy100\\blur0.6)'
                    ev.append((lh, t0, t1, 1, 'Default', f'{{\\fs{fs}{intro}}}' + arabic(body, font, fs)))
                    continue
                if style == 'srf_glow':     # soft halo underneath, sharp italic on top
                    halo = f'{{\\pos({x},{y})\\fs{fs}\\i1\\1a&HFF&\\3c&HE8F4FF&\\3a&HB4&\\bord7\\shad0\\blur14\\fad(380,160)}}' + arabic(plain, font, fs)
                    ev.append((lh, t0, t1, 0, 'Default', halo))
                    main = f'{{\\pos({x},{y})\\fs{fs}\\i1\\fad(300,140)\\blur9\\t(0,380,0.6,\\blur0.5)}}' + arabic(plain, font, fs)
                    ev.append((lh, t0, t1, 1, 'Default', main))
                    continue
                # srf_rise (and srf_letter captions that carry an Arabic name)
                ital = '\\i1' if style == 'srf_rise' else ''
                intro = f'\\move({x},{y + 26},{x},{y},0,330)\\fad(210,130){ital}\\blur7\\t(0,330,0.6,\\blur0.5)'
                ev.append((lh, t0, t1, 1, 'Default', f'{{\\fs{fs}{intro}}}' + arabic(plain, font, fs)))
                continue
            # punch
            if big:
                body = join(ws, cuts)
            else:
                body = join([('{\\c' + RED + '}' + w + '{\\c&HFFFFFF&}') if iskey(w) else w for w in ws], cuts)
            intro = f'\\pos({x},{y})\\fad(110,120)\\fscx125\\fscy125\\blur6\\t(0,200,0.6,\\fscx100\\fscy100\\blur0.8)'
            ev.append((lh, t0, t1, 1, 'Default', f'{{\\fs{fs}{intro}}}' + arabic(body, font, fs)))
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{ass_size(size, style)},&H00FFFFFF,&H00FFFFFF,&H70000000,&H96000000,0,0,0,0,100,100,0,0,1,1.4,2,5,0,0,0,1
Style: IG,{font},{ass_size(size, style)},&H00FFFFFF,&H00FFFFFF,&H1E000000,&HFF000000,0,0,0,0,100,100,0,0,3,10,0,5,0,0,0,1
Style: Box,{font},{ass_size(size, style)},&HFF000000,&HFF000000,{BOXC},&HFF000000,0,0,0,0,100,100,0,0,3,9,0,5,0,0,0,1
Style: Arab,Amiri,138,&H00FFFFFF,&H00FFFFFF,&H70000000,&H96000000,1,0,0,0,100,100,0,0,1,1.6,2,5,0,0,0,1
Style: Handle,Montserrat SemiBold,{HANDLE_SZ},&H38FFFFFF,&H00FFFFFF,&H00000000,&HB0000000,0,0,0,0,100,100,1,0,1,0,2,4,0,0,0,1
Style: Tag,Poppins SemiBold,44,&H00B8E4F5&,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,2,0,1,0,1,6,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for lh, a0, a1, lay, sty, txt in ev:
        for t in split_lines(txt, lh):
            lines.append(f'Dialogue: {lay},{ts(a0)},{ts(a1)},{sty},,0,0,0,,{t}')
    lines += HANDLE_EVENTS + TAG_EVENTS
    open(path, 'w', encoding='utf-8').write(hdr + '\n'.join(lines) + '\n')

TAG_EVENTS = []

# ---------------------------------------------------------------- animated watermark: logo + @handle that slides out and hides
HANDLE_SZ = 40
HANDLE_EVENTS = []
WM_T0, WM_P, WM_IN, WM_HOLD = 1.8, 9.0, 0.55, 3.4

def watermark(c, lw, ly, dur):
    """fills HANDLE_EVENTS; returns the logo's x-shift expression (pixels to the left while the handle is out)"""
    global HANDLE_SZ
    HANDLE_EVENTS.clear()
    handle = '@aimuslimani' if c['page'] == 'islam' else '@aimotivuesi'
    HANDLE_SZ = 34 if W > H else 40
    hf = ImageFont.truetype('fonts/Montserrat-SemiBold.ttf', 100); ha, hd = hf.getmetrics()
    em = HANDLE_SZ * 100 / (ha + hd)                       # what libass actually draws for \\fs HANDLE_SZ
    tw = int(ImageFont.truetype('fonts/Montserrat-SemiBold.ttf', max(1, int(round(em)))).getlength(handle) * 0.82 + len(handle) * 1)
    gap = 18
    total = lw + gap + tw
    left = W // 2 - total // 2          # logo's left edge while the handle is out
    tx = left + lw + gap
    y0, y1 = int(ly - HANDLE_SZ), int(ly + HANDLE_SZ)
    ms_in, ms_hold = int(WM_IN * 1000), int(WM_HOLD * 1000)
    t = WM_T0; wins = []
    while t + WM_IN * 2 + WM_HOLD < dur - 0.4:
        a0, a1 = t, t + WM_IN * 2 + WM_HOLD
        # text unrolls only once the logo has slid left, and rolls back before the logo returns
        txt = (f'{{\\an4\\pos({tx},{int(ly)})\\fad(200,150)\\clip({tx},{y0},{tx + 1},{y1})'
               f'\\t({int(ms_in * 0.55)},{ms_in + 220},0.8,\\clip({tx},{y0},{tx + tw + 40},{y1}))'
               f'\\t({ms_in + ms_hold - 260},{ms_in + ms_hold + int(ms_in * 0.4)},1.4,\\clip({tx},{y0},{tx + 1},{y1}))}}{handle}')
        HANDLE_EVENTS.append(f'Dialogue: 1,{ts(a0)},{ts(a1)},Handle,,0,0,0,,{txt}')
        wins.append(a0); t += WM_P
    shift = (W - lw) / 2 - left
    if not wins: return "(W-w)/2"
    # eased 0..1 for each window the handle is out
    s = '+'.join(f'(clip((t-{a:.2f})/{WM_IN},0,1)-clip((t-{a + WM_IN + WM_HOLD:.2f})/{WM_IN},0,1))' for a in wins)
    return f"(W-w)/2-{shift:.1f}*(1-cos(PI*({s})))/2"

# ---------------------------------------------------------------- frames / layouts
def layout(frame):
    """(window w, h, y-center, rounded radius)"""
    return {'full': (W, H, H // 2, 0), 'round': (1000, 1300, 860, 46), 'glow': (1000, 1300, 860, 40), 'r34': (1080, 1440, H // 2, 0),
            'sq': (1080, 1080, 820, 0), 'band': (1080, 760, 820, 0), 'land': (1920, 1080, 540, 0), 'landv': (608, 1080, 540, 0),
            'p34': (W, H, H // 2, 0), 'p11': (W, H, H // 2, 0)}[frame]

def round_mask(w, h, r):
    m = np.ones((h, w), np.float32)
    if r <= 0: return m[..., None]
    m[:] = 0
    cv2.rectangle(m, (r, 0), (w - r - 1, h - 1), 1, -1); cv2.rectangle(m, (0, r), (w - 1, h - r - 1), 1, -1)
    for cx, cy in ((r, r), (w - r - 1, r), (r, h - r - 1), (w - r - 1, h - r - 1)):
        cv2.circle(m, (cx, cy), r, 1, -1, lineType=cv2.LINE_AA)
    return cv2.GaussianBlur(m, (3, 3), 0)[..., None]

def glow_layer(x0, y0, fw, fh, r):
    """gold glowing border around the window (added on top of each frame)"""
    g = np.zeros((H, W, 3), np.float32)
    col = (58, 163, 232)          # BGR, warm gold-orange
    def rr(img, th, c):
        cv2.rectangle(img, (x0 + r, y0), (x0 + fw - r, y0 + fh), c, th, cv2.LINE_AA) if False else None
        for (ax, ay, sa) in ((x0 + r, y0 + r, 180), (x0 + fw - r, y0 + r, 270), (x0 + fw - r, y0 + fh - r, 0), (x0 + r, y0 + fh - r, 90)):
            cv2.ellipse(img, (ax, ay), (r, r), 0, sa, sa + 90, c, th, cv2.LINE_AA)
        cv2.line(img, (x0 + r, y0), (x0 + fw - r, y0), c, th, cv2.LINE_AA); cv2.line(img, (x0 + r, y0 + fh), (x0 + fw - r, y0 + fh), c, th, cv2.LINE_AA)
        cv2.line(img, (x0, y0 + r), (x0, y0 + fh - r), c, th, cv2.LINE_AA); cv2.line(img, (x0 + fw, y0 + r), (x0 + fw, y0 + fh - r), c, th, cv2.LINE_AA)
    soft = np.zeros_like(g); rr(soft, 14, col); soft = cv2.GaussianBlur(soft, (0, 0), 22) * 1.6
    sharp = np.zeros_like(g); rr(sharp, 3, (140, 210, 255)); sharp = cv2.GaussianBlur(sharp, (0, 0), 1.2)
    return np.clip(soft + sharp, 0, 255).astype(np.uint8)

def leak_frame(T, seed, strength=1.0):
    """orange film light leaks drifting along the edges (low-res, upscaled)"""
    w, h = W // 8, H // 8
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    out = np.zeros((h, w, 3), np.float32)
    rnd = np.random.RandomState(seed)
    for k in range(3):
        side = rnd.randint(2); ph = rnd.rand() * 6.28; sp = 0.25 + rnd.rand() * 0.35
        cx = (-0.08 if side == 0 else 1.08) * w + np.sin(T * sp + ph) * w * 0.08
        cy = (0.5 + 0.42 * np.sin(T * sp * 0.7 + ph * 2)) * h
        rad = (0.32 + 0.12 * np.sin(T * 0.9 + ph)) * w
        a = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * rad * rad)))
        inten = (0.55 + 0.45 * np.sin(T * 1.3 + ph * 3)) * strength
        col = np.array([(30, 110, 255), (20, 60, 235), (60, 160, 255)][k], np.float32)
        out += a[..., None] * col * inten
    return cv2.resize(np.clip(out, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR)

GRADES = {
    'moody': "eq=contrast=1.10:saturation=0.78:brightness=-0.035:gamma=0.95,curves=all='0/0.02 0.25/0.18 0.7/0.72 1/0.97',vignette=PI/5",
    'warm':  "eq=contrast=1.07:saturation=1.05:brightness=-0.01,colorbalance=rs=0.04:bs=-0.04:rh=0.03,vignette=PI/6",
    'bw':    "hue=s=0,eq=contrast=1.18:brightness=-0.03,curves=all='0/0 0.3/0.22 0.75/0.8 1/1',vignette=PI/5",
    'vivid': "eq=contrast=1.12:saturation=1.18:brightness=-0.01,vignette=PI/6",
    'night': "eq=contrast=1.12:saturation=0.85:brightness=-0.07:gamma=0.9,colorbalance=bs=0.05:bm=0.03,vignette=PI/4",
    'teal':  "eq=contrast=1.12:saturation=1.16:brightness=-0.015,colorbalance=rs=-0.07:gs=0.01:bs=0.09:rh=0.07:gh=0.02:bh=-0.07,vignette=PI/5",
    'golden':"eq=contrast=1.09:saturation=1.14:brightness=-0.01,colorbalance=rs=0.02:bs=-0.04:rm=0.06:gm=0.025:bm=-0.07:rh=0.04:bh=-0.05,vignette=PI/5",
    'emerald':"eq=contrast=1.13:saturation=1.10:brightness=-0.02,colorbalance=rs=-0.04:gs=0.05:bs=0.03:gm=0.025:rh=0.03,vignette=PI/5",
    'dusk':  "eq=contrast=1.11:saturation=1.12:brightness=-0.02,colorbalance=rs=0.03:bs=0.09:bm=0.03:rh=0.07:gh=0.01:bh=-0.04,vignette=PI/5",
    'rich':  "eq=contrast=1.15:saturation=1.28:brightness=-0.01:gamma=0.97,colorbalance=rm=0.03:bm=-0.02,vignette=PI/6",
}
DARKEN = "eq=brightness=-0.05:gamma=0.92,vignette=PI/4.2,"   # a bit darker so the captions read clearly
CLARITY = "unsharp=7:7:0.9:5:5:0.0,hqdn3d=1.2:1.2:3:3"

MINTERP = "minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"

def reader(path, t, d, grade, w=1280, h=720, interp=False):
    # interp: true 60 fps by motion interpolation (no doubled frames -> no judder)
    mot = f"{MINTERP}," if interp else ""
    dk = "eq=brightness=0.05:gamma=1.12," if grade == 'lift' else DARKEN
    g = GRADES['warm'] if grade == 'lift' else GRADES[grade]
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},{mot}{CLARITY},{g},{dk}fps={FPS}"
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', f'{t:.3f}', '-t', f'{d + 0.3:.3f}', '-i', path, '-vf', vf,
                             '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)

MINTERP_FAST = "minterpolate=fps=60:mi_mode=mci:mc_mode=obmc:me_mode=bidir"
# 2026-12-24 (Blert): more saturation + contrast on every clip. Grades that already push saturation get less,
# and teal/emerald/vivid/rich get a red-skin guard (he flagged skin going too red on teal and emerald).
POP_CURVE = "curves=all='0/0 0.22/0.185 0.78/0.83 1/1'"
POP_SAT = {'warm': 1.30, 'lift': 1.30, 'golden': 1.30, 'moody': 1.30, 'teal': 1.12, 'emerald': 1.12, 'vivid': 1.14, 'rich': 1.06}
POP_FIX = {'teal': "colorbalance=rh=-0.06:gh=0.01:bh=0.03", 'emerald': "colorbalance=rh=-0.04:rm=-0.02"}
POP_SKIN = "huesaturation=saturation=-0.18:colors=r:strength=2"
def pop_chain(grade):
    p = f"eq=contrast=1.12:saturation={POP_SAT.get(grade, 1.2)},{POP_CURVE}"
    if grade in POP_FIX: p += ',' + POP_FIX[grade]
    if grade in ('teal', 'emerald', 'vivid', 'rich'): p += ',' + POP_SKIN
    return p
VIG_RE = re.compile(r",?vignette=PI/([0-9.]+)")

def grade_cube(grade):
    """eq/colorbalance/curves of a grade (+ the caption darkening) baked into one 3D LUT; vignette is applied on the output frame."""
    dk = "eq=brightness=0.05:gamma=1.12" if grade == 'lift' else DARKEN.rstrip(',')
    g = GRADES['warm'] if grade == 'lift' else GRADES[grade]
    chain = VIG_RE.sub('', g + ',' + dk).strip(',') + ',' + pop_chain(grade)
    path = f"{OUT}/_lut_{grade}_pop.cube"
    if not os.path.exists(path):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'haldclutsrc=8', '-vf', chain, '-frames:v', '1',
                        '-pix_fmt', 'rgb24', f"{OUT}/_lut_{grade}_pop.png"], check=True)
        im = cv2.imread(f"{OUT}/_lut_{grade}_pop.png")[:, :, ::-1].reshape(-1, 3) / 255.0
        with open(path, 'w') as f:
            f.write("LUT_3D_SIZE 64\n"); f.write('\n'.join(f"{r:.5f} {g_:.5f} {b:.5f}" for r, g_, b in im)); f.write('\n')
    angs = [float(a) for a in VIG_RE.findall(g)] + ([] if grade == 'lift' else [4.2])
    return path, (math.pi / min(angs) if angs else None)

def vignette_mask(fw, fh, ang):
    yy, xx = np.mgrid[0:fh, 0:fw].astype(np.float32)
    d = np.sqrt((xx - fw / 2) ** 2 + (yy - fh / 2) ** 2) / math.sqrt((fw / 2) ** 2 + (fh / 2) ** 2)
    v = np.cos(np.clip(d * ang, 0, math.pi / 2)) ** 4
    return cv2.merge([np.clip(v * 255, 0, 255).astype(np.uint8)] * 3)

def fast_reader(path, t, d, grade, w, h, box):
    cube, _ = grade_cube(grade)
    bx, by, bw, bh = box
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},crop={bw}:{bh}:{bx}:{by},"
          f"hqdn3d=1.2:1.2:3:3,unsharp=5:5:0.9:5:5:0.0,lut3d=file={cube},{MINTERP_FAST},fps={FPS}")
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', f'{t:.3f}', '-t', f'{d + 0.3:.3f}', '-i', path, '-vf', vf,
                             '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)

def prerender(path, t, d, grade, w, h, parts):
    """Motion interpolation is single-threaded, so long 1080p sources are split into time chunks that are
    interpolated side by side (each chunk reads 0.6 s of extra context on both sides and is trimmed back to
    exact frame numbers, so the joined video has exactly the same frames and timing as one long pass)."""
    tot = d + 0.3; n_tot = int(round(tot * FPS)); step = int(math.ceil(n_tot / parts))
    dk = "eq=brightness=0.05:gamma=1.12," if grade == 'lift' else DARKEN
    g = GRADES['warm'] if grade == 'lift' else GRADES[grade]
    tmp = f"{OUT}/_pre_{abs(hash(path)) % 99999}"; os.makedirs(tmp, exist_ok=True)
    procs, files = [], []
    for k in range(parts):
        f0, f1 = k * step, min(n_tot, (k + 1) * step)
        if f0 >= f1: break
        a0 = max(0.0, f0 / FPS - 0.6); a0 = math.floor(a0 * 30) / 30      # stay on the 30 fps source grid
        s0 = int(round((f0 / FPS - a0) * FPS))
        vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},{MINTERP},{CLARITY},{g},{dk}fps={FPS},"
              f"trim=start_frame={s0}:end_frame={s0 + f1 - f0},setpts=PTS-STARTPTS")
        fn = f"{tmp}/p{k:02d}.mkv"; files.append(fn)
        procs.append(subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-ss', f'{t + a0:.4f}', '-t', f'{(f1 - f0) / FPS + 1.4:.3f}', '-i', path,
                                       '-vf', vf, '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '6', '-threads', '1', fn]))
    for p in procs: p.wait()
    with open(f"{tmp}/list.txt", 'w') as fo:
        for fn in files: fo.write(f"file '{os.path.abspath(fn)}'\n")
    return f"{tmp}/list.txt"

class Stream:
    def __init__(self, path, t, d, grade, w=1280, h=720, interp=False, parts=1, box=None):
        self.w, self.h = w, h; self.last = None
        if box is not None:
            self.w, self.h = box[2], box[3]
            self.p = fast_reader(path, t, d, grade, w, h, box)
        elif interp and parts > 1:
            lst = prerender(path, t, d, grade, w, h, parts)
            self.p = subprocess.Popen(['ffmpeg', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
        else:
            self.p = reader(path, t, d, grade, w, h, interp)
    def read(self):
        b = self.p.stdout.read(self.w * self.h * 3)
        if len(b) == self.w * self.h * 3: self.last = np.frombuffer(b, np.uint8).reshape(self.h, self.w, 3)
        return self.last
    def close(self):
        try: self.p.stdout.close(); self.p.kill(); self.p.wait()
        except Exception: pass

def cover(img, cx, cy, z, fw, fh):
    """crop img (any size) around (cx, cy) to the window aspect with zoom z, scaled to fw x fh"""
    H0, W0 = img.shape[:2]; asp = fw / fh
    ch = min(H0, W0 / asp) / z; cw = ch * asp
    cx = float(np.clip(cx, cw / 2, W0 - cw / 2)); cy = float(np.clip(cy, ch / 2, H0 - ch / 2))
    s = fw / cw
    M = np.array([[s, 0, -(cx - cw / 2) * s], [0, s, -(cy - ch / 2) * s]], np.float32)
    return cv2.warpAffine(img, M, (fw, fh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)

# ---------------------------------------------------------------- head lock
# 2026-12-18: real head lock. The face is found on every frame (15 Hz), outliers are dropped, gaps are
# filled, and the track is smoothed with a short centred window per shot (no lag, no jitter). The crop
# then follows the face exactly, so the head stays pinned in the same place on screen.
STATIC_LOCK = False
PARTS = int(os.environ.get('PARTS', '1'))
TRACK_HZ = 15
LOCKZ = 1.16          # extra zoom so the crop has room to follow the head without hitting the frame edge

def head_track(path, dur, crop_box, k=2.0):
    det = cv2.FaceDetectorYN.create('models/yunet.onnx', '', (640, 360), 0.6, 0.3, 50)
    casc = cv2.CascadeClassifier('haar/haarcascade_frontalface_default.xml')
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', path, '-vf', f'fps={TRACK_HZ},scale=640:360', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
    xs, ys, ok, hist = [], [], [], []
    prev = None
    while True:
        b = p.stdout.read(640 * 360 * 3)
        if len(b) < 640 * 360 * 3: break
        img = np.frombuffer(b, np.uint8).reshape(360, 640, 3)
        hsv = cv2.calcHist([cv2.cvtColor(img, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 8], [0, 180, 0, 256]); cv2.normalize(hsv, hsv)
        hist.append(hsv)
        _, f = det.detect(img)
        cand = []
        if f is not None and len(f):
            cand = [(r[0], r[1], r[2], r[3], r[-1]) for r in f]
        else:
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            cand = [(x, y, w, h, 0.5) for x, y, w, h in casc.detectMultiScale(g, 1.1, 8, minSize=(48, 48))]
        # only faces inside the picture area we keep (no logos, letterbox, posters on the wall), and big enough to be the speaker
        bx0, by0, bx1, by1 = [v / k for v in crop_box]
        minh = 0.11 * (by1 - by0)
        cand = [r for r in cand if bx0 <= r[0] + r[2] / 2 <= bx1 and by0 <= r[1] + r[3] / 2 <= by1 and r[3] >= minh]
        if cand:
            big = max(r[2] * r[3] for r in cand)
            cand = [r for r in cand if r[2] * r[3] >= 0.45 * big]
        if cand:
            if prev is not None:      # keep following the same face
                x, y, w, h, sc = min(cand, key=lambda r: abs(r[0] + r[2] / 2 - prev[0]) + abs(r[1] + r[3] / 2 - prev[1]) - r[2] * r[3] * 0.002)
            else:
                x, y, w, h, sc = max(cand, key=lambda r: r[2] * r[3])
            cx, cy = (x + w / 2) * k, (y + h / 2) * k; prev = (x + w / 2, y + h / 2)
            xs.append(cx); ys.append(cy); ok.append(True)
        else:
            xs.append(np.nan); ys.append(np.nan); ok.append(False)
    p.wait()
    n = len(xs)
    xs, ys = np.array(xs, float), np.array(ys, float)
    # shots: big colour-histogram change
    cuts = [0] + [i for i in range(1, n) if cv2.compareHist(hist[i - 1], hist[i], cv2.HISTCMP_BHATTACHARYYA) > 0.42] + [n]
    ox, oy = np.full(n, (crop_box[0] + crop_box[2]) / 2), np.full(n, (crop_box[1] + crop_box[3]) / 2 - 0.08 * (crop_box[3] - crop_box[1]))
    for a, b in zip(cuts, cuts[1:]):
        sx, sy = xs[a:b].copy(), ys[a:b].copy()
        good = ~np.isnan(sx)
        if good.sum() == 0:
            continue
        idx = np.arange(b - a)
        sx = np.interp(idx, idx[good], sx[good]); sy = np.interp(idx, idx[good], sy[good])
        # drop single-frame jumps (median of 5 = 1/3 s)
        def med(v, k=5):
            if len(v) <= k: return v
            pv = np.pad(v, k // 2, mode='edge'); return np.array([np.median(pv[i:i + k]) for i in range(len(v))])
        sx, sy = med(sx), med(sy)
        # centred gaussian (sigma 0.2 s): smooth, no lag
        sig = 0.2 * TRACK_HZ; r = int(3 * sig); ker = np.exp(-0.5 * (np.arange(-r, r + 1) / sig) ** 2); ker /= ker.sum()
        if len(sx) > 2:
            sx = np.convolve(np.pad(sx, r, mode='edge'), ker, 'valid'); sy = np.convolve(np.pad(sy, r, mode='edge'), ker, 'valid')
        ox[a:b], oy[a:b] = sx, sy
    return ox, oy

# ---------------------------------------------------------------- stars (light particles)
def star_layer(seed, w, h):
    rng = np.random.default_rng(seed)
    pts = [(rng.uniform(0, w), rng.uniform(0, h), rng.uniform(1.2, 3.2), rng.uniform(0.4, 1.6), rng.uniform(0, 6.3), rng.uniform(-28, -8)) for _ in range(70)]
    return pts

def draw_stars(canvas, pts, t, env, fy0):
    if env <= 0.01: return
    ov = np.zeros_like(canvas)
    for x, y, r, f, ph, vy in pts:
        a = env * (0.5 + 0.5 * math.sin(f * 6.283 * t + ph))
        yy = (y + vy * t) % (canvas.shape[0] - fy0) + fy0
        c = int(255 * a)
        cv2.circle(ov, (int(x), int(yy)), max(1, int(r * 0.6)), (c, c, c), -1, lineType=cv2.LINE_AA)
        if r > 2.4:
            cv2.line(ov, (int(x - r * 3), int(yy)), (int(x + r * 3), int(yy)), (c // 2, c // 2, c // 2), 1, cv2.LINE_AA)
            cv2.line(ov, (int(x), int(yy - r * 3)), (int(x), int(yy + r * 3)), (c // 2, c // 2, c // 2), 1, cv2.LINE_AA)
    ov = cv2.GaussianBlur(ov, (0, 0), 1.2)
    np.maximum(canvas, cv2.add(canvas, ov), out=canvas)

# ---------------------------------------------------------------- audio
def make_audio(c, path):
    dur = c['dur']
    voice = f"in/{c['src']}"
    music = f"in/music/{c['music']}"
    # voice ~ -15 LUFS, music bed ~9 dB under it (a bit lower than the old Islamic mixes)
    fc = (f"[0:a]aresample=48000,loudnorm=I=-15:TP=-1.5:LRA=9,atrim=0:{dur:.3f}[v];"
          f"[1:a]aresample=48000,loudnorm=I=-25.5:TP=-7:LRA=11,afade=t=in:d=1.2,afade=t=out:st={max(0, dur - 2):.2f}:d=2,atrim=0:{dur:.3f}[m];"
          f"[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', voice, '-stream_loop', '-1', '-ss', f"{c.get('music_t', 0):.2f}", '-i', music,
                    '-filter_complex', fc, '-map', '[a]', '-ar', '48000', '-ac', '2', path], check=True)

# ---------------------------------------------------------------- render
def render(c):
    global W, H, CAP_Y
    land = c.get('frame') in ('land', 'landv')
    W, H = (1920, 1080) if land else {'p34': (1080, 1440), 'p11': (1080, 1080)}.get(c.get('frame'), (1080, 1920))
    CAP_Y = H // 2
    global IGC
    IGC = c.get('igc', 0)
    cid = c['id']; os.makedirs(OUT, exist_ok=True)
    if c.get('ss') is not None:     # a part of a longer cut: cut it frame-accurately from the parent first
        part = f"_part_{cid}.mp4"
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f"{c['ss']:.3f}", '-t', f"{c['dur'] + 0.5:.3f}", '-i', f"in/{c['src']}",
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', f"in/{part}"], check=True)
        c = dict(c); c['src'] = part
    dur = c['dur']; N = int(round(dur * FPS))
    xexpr = "(W-w)/2"
    HANDLE_EVENTS.clear()
    if c.get('logo'):
        ly = int(H * (0.9 if land else {'p34': 0.88, 'p11': 0.89}.get(c.get('frame'), 0.865))); lh = (48 if land else 62) if 'Motivational' in c['logo'] else (74 if land else 96)
        lim = cv2.imread(f"logos/{c['logo']}", cv2.IMREAD_UNCHANGED)
        lw = int(round(lim.shape[1] * lh / lim.shape[0]))
        xexpr = watermark(c, lw, ly, dur)
    TAG_EVENTS.clear()
    if c.get('frame') == 'glow' and c.get('tag'):
        gx0 = (W - 1000) // 2; gy1 = 860 + 650
        TAG_EVENTS.append(f"Dialogue: 2,{ts(0.8)},{ts(dur - 0.5)},Tag,,0,0,0,,{{\\an6\\pos({gx0 + 1000 - 6},{gy1 + 40})\\fad(400,300)}}{{\\c&H3A9FF0&}}| {{\\c&HB8E4F5&}}{c['tag'].upper()}")
    build_ass(c['units'], c['style'], f'{OUT}/{cid}.ass')
    make_audio(c, f'{OUT}/{cid}.wav')
    fw, fh, fcy, rad = layout(c['frame'])
    y0 = fcy - fh // 2; x0 = (W - fw) // 2
    mask = round_mask(fw, fh, rad) if rad else None
    glow = glow_layer(x0, y0, fw, fh, rad) if c['frame'] == 'glow' else None
    leak_seed = abs(hash(cid)) % 9999 if c.get('leaks') else None
    zt = c.get('zooms', [])
    def zoom(T):
        z = 1.0
        for t in zt:  # ease in over 1.1 s landing on t, hold 1.5 s, ease back over 1 s
            if t - 1.1 <= T <= t + 2.6:
                if T < t: z = max(z, 1 + 0.085 * sm((T - (t - 1.1)) / 1.1))
                elif T < t + 1.5: z = max(z, 1.085)
                else: z = max(z, 1 + 0.085 * (1 - sm((T - t - 1.5) / 1.1)))
        return z
    page = c['page']
    brs = c.get('broll', [])
    stars = star_layer(abs(hash(cid)) % 999, fw, fh) if c.get('stars') else None
    sub = f"subtitles={OUT}/{cid}.ass:fontsdir={FONTS}"
    grain = "noise=alls=4:allf=t"
    if c['style'] == 'overlay':
        fc = (f"[0:v]{grain},format=gbrp[b];color=c=black:s={W}x{H}:r={FPS}:d={dur + 1:.2f},format=rgb24,{sub},"
              f"rgbashift=rh=-4:bh=4:edge=smear,format=gbrp[t];[b][t]blend=all_mode=difference:all_opacity=0.9,format=yuv420p[v]")
    else:
        fc = f"[0:v]{grain},{sub},format=yuv420p[v]"
    if c.get('logo'):
        fc = fc.replace('format=yuv420p[v]', 'format=yuv420p[v0]') + f";[2:v]scale=-1:{lh},format=rgba,colorchannelmixer=aa=0.78[lg];[v0][lg]overlay=x='{xexpr}':y={ly}-h/2:eval=frame:enable='gte(t,0.6)',format=yuv420p[v]"
    outp = f"{OUT}/{cid}.mp4"
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                            '-i', f'{OUT}/{cid}.wav'] + (['-i', f"logos/{c['logo']}"] if c.get('logo') else []) + ['-filter_complex', fc, '-map', '[v]', '-map', '1:a',
                            '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-maxrate', '14M', '-bufsize', '28M', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
                            '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', '-t', f'{dur:.3f}', outp], stdin=subprocess.PIPE)
    main = None; tx = ty = None; BOX = (0, 0, 0, 0); VIG = None
    if c['src'].endswith('.mp4'):     # speaker footage (Islamic clips, non-Tate motivation clips); otherwise b-roll only     # Islamic clips without speaker video run on calm b-roll
        SW, SH = c.get('srcwh', [1280, 720])
        tx, ty = head_track(f"in/{c['src']}", dur, c.get('crop', [0, 0, SW, SH]), SW / 640)
        # only the part of the picture the head-locked window can ever show goes through the (slow) filters
        bx0, by0, bx1, by1 = c.get('crop_land' if land else 'crop', [0, 0, SW, SH])
        ch1 = min(by1 - by0, (bx1 - bx0) / (fw / fh)) / c.get('lockz', 1.0 if land else LOCKZ); cw1 = ch1 * fw / fh
        cxs = np.clip(tx, bx0 + cw1 / 2, bx1 - cw1 / 2); cys = np.clip(ty + ch1 * 0.17, by0 + ch1 / 2, by1 - ch1 / 2)
        X0 = max(0, int(cxs.min() - cw1 / 2) - 12) // 2 * 2; X1 = min(SW, int(math.ceil(cxs.max() + cw1 / 2)) + 12)
        Y0 = max(0, int(cys.min() - ch1 / 2) - 12) // 2 * 2; Y1 = min(SH, int(math.ceil(cys.max() + ch1 / 2)) + 12)
        BOX = (X0, Y0, (X1 - X0) // 2 * 2, (Y1 - Y0) // 2 * 2)
        print('box', BOX, 'of', SW, SH, flush=True)
        main = Stream(f"in/{c['src']}", 0, dur, c['grade'], SW, SH, interp=True, box=BOX)
        _, vang = grade_cube(c['grade'])
        VIG = vignette_mask(fw, fh, vang) if vang else None
    cur_br = None; cur_key = None
    cuts = sorted({round(b[0], 3) for b in brs} | {round(b[0] + b[1], 3) for b in brs})
    bg_cache = None
    for i in range(N):
        T = i / FPS
        frame_src = None
        if main is not None:
            frame_src = main.read()
        b = next((b for b in brs if b[0] <= T < b[0] + b[1]), None)
        if b is None and main is None and brs:   # all-b-roll clip: bridge tiny rounding gaps / the tail
            b = max((x for x in brs if x[0] <= T), key=lambda x: x[0], default=brs[0])
        if b is not None:
            if cur_key != id(b):
                if cur_br: cur_br.close()
                cur_br = Stream(f"in/broll/{b[2]}", b[3], b[1], c['bgrade'] if c.get('bgrade') else c['grade'], fw - fw % 2, fh - fh % 2, interp=(page == 'islam')); cur_key = id(b)
            bimg = cur_br.read()
            p = (T - b[0]) / max(0.1, b[1])
            content = cover(bimg, bimg.shape[1] / 2 + (p - 0.5) * 40, bimg.shape[0] / 2, (1.06 + 0.07 * p) * zoom(T), fw, fh)
        else:
            if cur_br: cur_br.close(); cur_br = None; cur_key = None
            img = frame_src
            q = np.arange(len(tx)) / TRACK_HZ
            fx, fy = float(np.interp(T, q, tx)), float(np.interp(T, q, ty))   # sub-pixel, per frame
            # head locked at ~36% from the top of the window, inside the source's clean area
            # (no channel banners, logos or burned-in subtitles): c['crop'] = [x0, y0, x1, y1]
            bx0, by0, bx1, by1 = c.get('crop_land' if land else 'crop', [0, 0, SW, SH])
            bw, bh = bx1 - bx0, by1 - by0
            ch = (min(bh, bw / (fw / fh)) / c.get('lockz', 1.0 if land else LOCKZ)) / zoom(T)
            cw = ch * fw / fh
            cx = float(np.clip(fx, bx0 + cw / 2, bx1 - cw / 2)); cy = float(np.clip(fy + ch * 0.17, by0 + ch / 2, by1 - ch / 2))
            s = fw / cw
            M = np.array([[s, 0, -(cx - cw / 2 - BOX[0]) * s], [0, s, -(cy - ch / 2 - BOX[1]) * s]], np.float32)
            content = cv2.warpAffine(img, M, (fw, fh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
            if VIG is not None: content = cv2.multiply(content, VIG, scale=1 / 255)
        # whip blur around cuts
        for ct in (cuts if c.get('whip') else []):
            d = T - ct
            if abs(d) < 0.12:
                st = 1 - abs(d) / 0.12; k = int(3 + st * 70) | 1
                content = cv2.blur(content, (k, 1)); content = np.roll(content, int((1 if d < 0 else -1) * st * fw * 0.12), axis=1)
        # opening: blurred zoom-out
        if T < 0.55 and c.get('intro_zoom'):
            e = 1 - (1 - T / 0.55) ** 3; sc = 1.22 - 0.22 * e
            content = cv2.warpAffine(content, cv2.getRotationMatrix2D((fw / 2, fh / 2), 0, sc), (fw, fh), borderMode=cv2.BORDER_REFLECT)
            if (1 - e) * 10 > 0.5: content = cv2.GaussianBlur(content, (0, 0), (1 - e) * 10)
        if stars is not None:
            env = min(1, T / 1.0, (dur - T) / 1.0) * 0.7
            draw_stars(content, stars, T, env, 0)
        if c['frame'] in ('full', 'land', 'p34', 'p11'):
            canvas = content
        else:
            if bg_cache is None or i % 2 == 0:
                bg = cv2.resize(content, (W // 8, H // 8), interpolation=cv2.INTER_AREA)
                bg = cv2.GaussianBlur(bg, (0, 0), 6); bg = cv2.resize(bg, (W, H), interpolation=cv2.INTER_LINEAR)
                bg_cache = (bg.astype(np.float32) * 0.28).astype(np.uint8)
            canvas = bg_cache.copy()
            if mask is not None:
                reg = canvas[y0:y0 + fh, x0:x0 + fw].astype(np.float32)
                canvas[y0:y0 + fh, x0:x0 + fw] = (content.astype(np.float32) * mask + reg * (1 - mask)).astype(np.uint8)
            else:
                canvas[y0:y0 + fh, x0:x0 + fw] = content
        if glow is not None:
            canvas = cv2.add(canvas, glow)
        if leak_seed is not None:
            canvas = cv2.add(canvas, leak_frame(T, leak_seed, 0.85))
        if T > dur - 0.6:  # fade out
            canvas = (canvas.astype(np.float32) * max(0, (dur - T) / 0.6)).astype(np.uint8)
        enc.stdin.write(np.ascontiguousarray(canvas).tobytes())
    if cur_br: cur_br.close()
    if main: main.close()
    enc.stdin.close(); enc.wait()
    return outp

if __name__ == '__main__':
    clips = json.load(open(os.environ.get('CLIPS', 'clips.json')))
    want = sys.argv[1:]
    for c in clips:
        if not want or c['id'] in want:
            print(render(c), flush=True)
