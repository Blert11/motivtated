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
    # phrase captions (10-20 words), centred, wrapped on up to 3 balanced lines
    #        font                    size  bold col           outline           shadow/back      bord shad
    'redkey':  ('Montserrat ExtraBold', 58, 0, '&H00FFFFFF', '&H00000000', '&H90000000', 2, 3),
    'coolv':   ('Coolvetica',           68, 0, '&H00FFFFFF', '&H00000000', '&H80000000', 2, 3),
    'accent':  ('Coolvetica',           66, 0, '&H00FFFFFF', '&H00000000', '&H80000000', 2, 3),
    'boldital':('Helvetica Neue',       62, 1, '&H00FFFFFF', '&H00000000', '&H80000000', 2, 3),
    'bebas':   ('Bebas Neue',           86, 0, '&H00EDE6DC', '&H00000000', '&H90000000', 2, 2),
}
SMALL = set('e i a në të në me për nga që se si do ka ky kjo ai ajo ti ne ju ata unë u po jo mos as ose por edhe dhe tek te deri pa mbi nën prej the of'.split())

def width_guess(text, size, font):
    k = {'Bebas Neue': 0.27, 'Coolvetica': 0.44, 'Montserrat ExtraBold': 0.58, 'Montserrat SemiBold': 0.43, 'Helvetica Neue': 0.42}.get(font, 0.56)
    return len(text) * size * k

import re
def arabic(body, font, sz):
    """sacred names keep their honorific and get the Arabic after them"""
    ar = int(sz * 0.85)
    body = re.sub(r'((?:ALLAH|Allah|allah)\w*(?:\{[^}]*\})*\s+(?:\{[^}]*\})*(?:XH\.SH\.|xh\.sh\.)(?:\{[^}]*\})*)', lambda m: m.group(1) + f' {{\\fnNoto Naskh Arabic\\fs{ar}\\i0}}الله{{\\fn{font}\\fs{sz}}}', body)
    body = re.sub(r'((?:MUHAMED|Muhamed|muhamed)\w*(?:\{[^}]*\})*\s+(?:\{[^}]*\})*(?:A\.S\.|a\.s\.)(?:\{[^}]*\})*)', lambda m: m.group(1) + f' {{\\fnNoto Naskh Arabic\\fs{ar}\\i0}}محمد ﷺ{{\\fn{font}\\fs{sz}}}', body)
    return body

def breaks_for(words, sz, font, maxw):
    """indices after which to break: fewest lines that fit maxw, cut so the lines are as even as possible"""
    from itertools import combinations
    def ww(ws): return width_guess(' '.join(ws) + (' xxxx' if any(re.match(r'(xh\.sh|a\.s)\.', w, re.I) for w in ws) else ''), sz, font)
    n = len(words)
    if ww(words) <= maxw: return []
    best = None
    for L in range(2, 6):
        for cuts in combinations(range(n - 1), L - 1):
            segs = []; st = 0
            for c in list(cuts) + [n - 1]: segs.append(words[st:c + 1]); st = c + 1
            wd = [ww(sg) for sg in segs]
            if max(wd) > maxw: continue
            score = max(wd) - min(wd) * 0.6
            if best is None or score < best[0]: best = (score, list(cuts))
        if best: return best[1]
    return list(range(0, n - 1, 4))

def join(ws, cuts):
    out = ''
    for k, w in enumerate(ws):
        out += w + ('\\N' if k in cuts else (' ' if k < len(ws) - 1 else ''))
    return out

def build_ass(units, style, path):
    font, size, bold, col, ocol, bcol, bord, shad = STY[style]
    land = W > H
    maxw = 1500 if land else 940
    ev = []
    for i, u in enumerate(units):
        t0, t1, text = u[0], u[1], u[2]
        key = u[3] if len(u) > 3 else None
        if style == 'coolv':
            disp = text.lower().replace('allahu', 'Allahu').replace('allah', 'Allah').replace('muhamed', 'Muhamed')
        else:
            disp = text
        sz = size
        ws = disp.split(' ')
        cuts = breaks_for(ws, sz, font, maxw)
        for f in (0.9, 0.8):   # prefer at most 3 lines: shrink a little instead
            if len(cuts) < 3: break
            sz = int(size * f); cuts = breaks_for(ws, sz, font, maxw)
        a = '\\fad(160,120)\\blur6\\t(0,220,\\blur0.6)\\fscx104\\fscy104\\t(0,260,\\fscx100\\fscy100)'
        if style == 'redkey' and key:
            body = join([('{\\c&H2A23E8&}' + w + '{\\c' + col + '}') if w.lower().strip('.,!?:') == key.lower() else w for w in ws], cuts)
        elif style == 'accent':
            dur = (t1 - t0) / max(1, len(ws))
            for k in range(len(ws)):
                body = join([('{\\c&H2B8AFF&}' + x + '{\\c&HFFFFFF&}') if j == k else x for j, x in enumerate(ws)], cuts)
                head = f'{{\\fs{sz}' + (a if k == 0 else '') + '}'
                ev.append((t0 + k * dur, t0 + (k + 1) * dur if k < len(ws) - 1 else t1, head + arabic(body, font, sz)))
            continue
        elif style == 'boldital':
            body = join([('{\\i1}' + w + '{\\i0}') if (len(w) >= 6 and w.lower() not in SMALL) else w for w in ws], cuts)
        elif style == 'bebas' and key:
            body = join([('{\\c&H5FC8F2&}' + w + '{\\c&HDCE6ED&}') if w.lower().strip('.,!?:') == key.lower() else w for w in ws], cuts)
        else:
            body = join(ws, cuts)
        ev.append((t0, t1, f'{{\\fs{sz}{a}}}' + arabic(body, font, sz)))
    pos = f'\\an5\\pos({W // 2},{CAP_Y})'
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},{col},&H00FFFFFF,{ocol},{bcol},{bold},0,0,0,100,100,{1 if style == 'bebas' else 0},0,1,{bord},{shad},5,0,0,0,1
Style: Handle,Montserrat SemiBold,{HANDLE_SZ},&H38FFFFFF,&H00FFFFFF,&H00000000,&HB0000000,0,0,0,0,100,100,1,0,1,0,2,4,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f'Dialogue: 0,{ts(a0)},{ts(a1)},Default,,0,0,0,,{{{pos}}}{txt}' for a0, a1, txt in ev]
    lines += HANDLE_EVENTS
    open(path, 'w', encoding='utf-8').write(hdr + '\n'.join(lines) + '\n')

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
    tw = int(width_guess(handle, HANDLE_SZ, 'Montserrat SemiBold') * 0.98)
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
               f'\\t({int(ms_in * 0.55)},{ms_in + 220},0.8,\\clip({tx},{y0},{tx + tw + 12},{y1}))'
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
    return {'full': (W, H, H // 2, 0), 'round': (1000, 1300, 860, 46), 'r34': (1080, 1440, H // 2, 0),
            'sq': (1080, 1080, 820, 0), 'band': (1080, 760, 820, 0), 'land': (1920, 1080, 540, 0), 'landv': (608, 1080, 540, 0)}[frame]

def round_mask(w, h, r):
    m = np.ones((h, w), np.float32)
    if r <= 0: return m[..., None]
    m[:] = 0
    cv2.rectangle(m, (r, 0), (w - r - 1, h - 1), 1, -1); cv2.rectangle(m, (0, r), (w - 1, h - r - 1), 1, -1)
    for cx, cy in ((r, r), (w - r - 1, r), (r, h - r - 1), (w - r - 1, h - r - 1)):
        cv2.circle(m, (cx, cy), r, 1, -1, lineType=cv2.LINE_AA)
    return cv2.GaussianBlur(m, (3, 3), 0)[..., None]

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
CLARITY = "unsharp=7:7:0.9:5:5:0.0,hqdn3d=1.2:1.2:3:3"

MINTERP = "minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"

def reader(path, t, d, grade, w=1280, h=720, interp=False):
    # interp: true 60 fps by motion interpolation (no doubled frames -> no judder)
    mot = f"{MINTERP}," if interp else ""
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},{mot}{CLARITY},{GRADES[grade]},fps={FPS}"
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', f'{t:.3f}', '-t', f'{d + 0.3:.3f}', '-i', path, '-vf', vf,
                             '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)

class Stream:
    def __init__(self, path, t, d, grade, w=1280, h=720, interp=False):
        self.w, self.h = w, h; self.p = reader(path, t, d, grade, w, h, interp); self.last = None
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

# ---------------------------------------------------------------- head lock (islam)
def head_track(path, dur, crop_box):
    """face centre per 1/4 s, heavily smoothed -> steady head lock"""
    casc = cv2.CascadeClassifier('haar/haarcascade_frontalface_default.xml')
    prof = cv2.CascadeClassifier('haar/haarcascade_profileface.xml')
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', path, '-vf', 'fps=4,scale=640:360', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], stdout=subprocess.PIPE)
    xs, ys = [], []; lx, ly = 640, 300
    while True:
        b = p.stdout.read(640 * 360)
        if len(b) < 640 * 360: break
        g = np.frombuffer(b, np.uint8).reshape(360, 640)
        f = casc.detectMultiScale(g, 1.1, 5, minSize=(36, 36))
        if not len(f): f = prof.detectMultiScale(g, 1.1, 4, minSize=(36, 36))
        if not len(f): f = prof.detectMultiScale(cv2.flip(g, 1), 1.1, 4, minSize=(36, 36)); f = [(640 - x - w, y, w, h) for x, y, w, h in f]
        if len(f):
            x, y, w, h = max(f, key=lambda r: r[2] * r[3]); lx, ly = (x + w / 2) * 2, (y + h / 2) * 2
        xs.append(lx); ys.append(ly)
    p.wait()
    xs, ys = np.array(xs, float), np.array(ys, float)
    # robust: median over ~1.25 s removes detector jumps, then two box passes (~3 s) -> slow, steady drift only
    def med(a, k=5):
        if len(a) <= k: return a
        p = np.pad(a, k // 2, mode='edge'); return np.array([np.median(p[i:i + k]) for i in range(len(a))])
    xs, ys = med(xs), med(ys)
    k = 13
    for _ in range(2):
        if len(xs) > k:
            ker = np.ones(k) / k
            xs = np.convolve(np.pad(xs, k // 2, mode='edge'), ker, 'valid'); ys = np.convolve(np.pad(ys, k // 2, mode='edge'), ker, 'valid')
    return xs, ys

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
    W, H = (1920, 1080) if land else (1080, 1920)
    CAP_Y = H // 2
    cid = c['id']; os.makedirs(OUT, exist_ok=True)
    dur = c['dur']; N = int(round(dur * FPS))
    xexpr = "(W-w)/2"
    HANDLE_EVENTS.clear()
    if c.get('logo'):
        ly = int(H * (0.9 if land else 0.865)); lh = (48 if land else 62) if 'Motivational' in c['logo'] else (74 if land else 96)
        lim = cv2.imread(f"logos/{c['logo']}", cv2.IMREAD_UNCHANGED)
        lw = int(round(lim.shape[1] * lh / lim.shape[0]))
        xexpr = watermark(c, lw, ly, dur)
    build_ass(c['units'], c['style'], f'{OUT}/{cid}.ass')
    make_audio(c, f'{OUT}/{cid}.wav')
    fw, fh, fcy, rad = layout(c['frame'])
    y0 = fcy - fh // 2; x0 = (W - fw) // 2
    mask = round_mask(fw, fh, rad) if rad else None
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
    main = None; tx = ty = None
    if page == 'islam':
        main = Stream(f"in/{c['src']}", 0, dur, c['grade'], interp=True)
        tx, ty = head_track(f"in/{c['src']}", dur, None)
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
            q = np.arange(len(tx)) / 4.0 + 0.125      # sample centres (4 Hz)
            fx, fy = float(np.interp(T, q, tx)), float(np.interp(T, q, ty))   # sub-pixel, per frame: no stair-step jumps
            # head locked at ~36% from the top of the window, inside the source's clean area
            # (no channel banners, logos or burned-in subtitles): c['crop'] = [x0, y0, x1, y1]
            bx0, by0, bx1, by1 = c.get('crop_land' if land else 'crop', [0, 0, 1280, 720])
            bw, bh = bx1 - bx0, by1 - by0
            ch = (min(bh, bw / (fw / fh)) / (1.0 if land else 1.04)) / zoom(T)
            cw = ch * fw / fh
            cx = float(np.clip(fx, bx0 + cw / 2, bx1 - cw / 2)); cy = float(np.clip(fy + ch * 0.17, by0 + ch / 2, by1 - ch / 2))
            s = fw / cw
            M = np.array([[s, 0, -(cx - cw / 2) * s], [0, s, -(cy - ch / 2) * s]], np.float32)
            content = cv2.warpAffine(img, M, (fw, fh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        # whip blur around cuts
        for ct in cuts:
            d = T - ct
            if abs(d) < 0.12:
                st = 1 - abs(d) / 0.12; k = int(3 + st * 70) | 1
                content = cv2.blur(content, (k, 1)); content = np.roll(content, int((1 if d < 0 else -1) * st * fw * 0.12), axis=1)
        # opening: blurred zoom-out
        if T < 0.55:
            e = 1 - (1 - T / 0.55) ** 3; sc = 1.22 - 0.22 * e
            content = cv2.warpAffine(content, cv2.getRotationMatrix2D((fw / 2, fh / 2), 0, sc), (fw, fh), borderMode=cv2.BORDER_REFLECT)
            if (1 - e) * 10 > 0.5: content = cv2.GaussianBlur(content, (0, 0), (1 - e) * 10)
        if stars is not None:
            env = min(1, T / 1.0, (dur - T) / 1.0) * 0.7
            draw_stars(content, stars, T, env, 0)
        if c['frame'] in ('full', 'land'):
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
