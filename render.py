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
CAP_Y = int(H * 0.75)                       # captions fixed: halfway between middle and bottom
FONTS = os.path.abspath('fonts')
OUT = 'out'

def sm(v): v = min(1, max(0, v)); return v * v * (3 - 2 * v)

# ---------------------------------------------------------------- captions (ASS)
def ts(t):
    t = max(0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f'{h}:{m:02d}:{s:05.2f}'

STY = {
    #        font                    size  bold col           outline           shadow/back      bord shad
    'redkey':  ('Montserrat ExtraBold', 78, 0, '&H00FFFFFF', '&H00000000', '&H90000000', 0, 3),
    'cinzel':  ('Cinzel SemiBold',      66, 0, '&H00E6EEF2', '&H00000000', '&HA0000000', 0, 2),
    'coolv':   ('Coolvetica',           86, 0, '&H00FFFFFF', '&H00000000', '&H70000000', 0, 3),
    'accent':  ('Coolvetica',           84, 0, '&H00FFFFFF', '&H00000000', '&H70000000', 0, 3),
    'boldital':('Helvetica Neue',       72, 1, '&H00FFFFFF', '&H00000000', '&H70000000', 0, 3),
    'bebas':   ('Bebas Neue',           112, 0, '&H00EDE6DC', '&H00000000', '&H90000000', 0, 2),
    'gold':    ('Playfair Display SemiBold', 80, 0, '&H006AC4E9', '&H00000000', '&H90000000', 0, 2),
    'hbox':    ('Montserrat',           58, 1, '&H00111111', '&H00FFFFFF', '&H00FFFFFF', 14, 0),
    'tiny':    ('Montserrat SemiBold',  46, 0, '&H00FFFFFF', '&H00000000', '&HA0000000', 0, 1),
    'mixed':   ('Montserrat Black',     76, 0, '&H00FFFFFF', '&H00000000', '&H80000000', 0, 3),
    'overlay': ('Montserrat Black',     190, 0, '&H00FFFFFF', '&H00000000', '&H00000000', 0, 0),
}
SMALL = set('e i a në të në me për nga që se si do ka ky kjo ai ajo ti ne ju ata unë u po jo mos as ose por edhe dhe tek te deri pa mbi nën prej the of'.split())

def width_guess(text, size, font):
    k = {'Bebas Neue': 0.42, 'Coolvetica': 0.5, 'Cinzel SemiBold': 0.72}.get(font, 0.6)
    return len(text) * size * k

import re
def arabic(body, font, sz):
    """sacred names keep their honorific and get the Arabic after them"""
    ar = int(sz * 0.8)
    body = re.sub(r'((?:ALLAH|Allah|allah)\w*(?:\{[^}]*\})*\s+(?:\{[^}]*\})*(?:XH\.SH\.|xh\.sh\.)(?:\{[^}]*\})*)', lambda m: m.group(1) + f' {{\\fnNoto Naskh Arabic\\fs{ar}\\i0}}الله{{\\fn{font}\\fs{sz}}}', body)
    body = re.sub(r'((?:MUHAMED|Muhamed|muhamed)\w*(?:\{[^}]*\})*\s+(?:\{[^}]*\})*(?:A\.S\.|a\.s\.)(?:\{[^}]*\})*)', lambda m: m.group(1) + f' {{\\fnNoto Naskh Arabic\\fs{ar}\\i0}}محمد ﷺ{{\\fn{font}\\fs{sz}}}', body)
    return body

def build_ass(units, style, path):
    font, size, bold, col, ocol, bcol, bord, shad = STY[style]
    maxw = 900
    ev = []
    for i, u in enumerate(units):
        t0, t1, text = u[0], u[1], u[2]
        key = u[3] if len(u) > 3 else None
        if style in ('cinzel', 'bebas', 'redkey', 'tiny', 'overlay'):
            disp = text.upper()
        elif style in ('coolv', 'accent', 'boldital'):
            disp = text.lower().replace('allahu', 'Allahu').replace('allah', 'Allah').replace('muhamed', 'Muhamed').replace('xh.sh.', 'xh.sh.')
        else:
            disp = text
        sz = size
        wg = width_guess(disp, size, font)
        if wg > maxw: sz = max(int(size * maxw / wg), int(size * 0.55))
        a = '\\fad(90,40)\\blur4\\t(0,140,\\blur0.6)'
        if style == 'redkey' and key:
            parts = [('{\\c&H2A23E8&}' + w + '{\\c' + col + '}') if w.lower().strip('.,!?') == key.lower() else w for w in disp.split(' ')]
            body = ' '.join(parts)
        elif style == 'accent':
            ws = disp.split(' ')
            dur = (t1 - t0) / max(1, len(ws))
            for k, w in enumerate(ws):
                body = ' '.join(('{\\c&H2B8AFF&}' + x + '{\\c&HFFFFFF&}') if j == k else x for j, x in enumerate(ws))
                ev.append((t0 + k * dur, t0 + (k + 1) * dur if k < len(ws) - 1 else t1, f'{{\\fs{sz}\\fad({90 if k == 0 else 0},0)}}' + arabic(body, font, sz)))
            continue
        elif style == 'boldital':
            body = ' '.join(('{\\i1}' + w + '{\\i0}') if (len(w) >= 5 and w.lower() not in SMALL) else w for w in disp.split(' '))
        elif style == 'mixed':
            body = ' '.join(('{\\fnPlayfair Display\\i1\\b0\\fs' + str(int(sz * 0.62)) + '}' + w + '{\\fnMontserrat Black\\i0\\fs' + str(sz) + '}') if w.lower() in SMALL else w.lower() for w in disp.split(' '))
        elif style == 'gold':
            body = '{\\i1}' + disp
        elif style == 'overlay':
            a = '\\fad(40,20)\\fscx112\\fscy112\\t(0,160,\\fscx100\\fscy100)'
            body = disp
        else:
            body = disp
        if style in ('bebas', 'redkey', 'coolv', 'mixed'):
            a += '\\fscx106\\fscy106\\t(0,160,\\fscx100\\fscy100)'
        ev.append((t0, t1, f'{{\\fs{sz}{a}}}' + arabic(body, font, sz)))
    pos = f'\\an5\\pos({W // 2},{CAP_Y if style != "overlay" else H // 2})'
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},{col},&H00FFFFFF,{ocol},{bcol},{bold},0,0,0,100,100,{4 if style in ('cinzel', 'tiny') else 0},0,{3 if style == 'hbox' else 1},{bord},{shad},5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f'Dialogue: 0,{ts(a0)},{ts(a1)},Default,,0,0,0,,{{{pos}}}{txt}' for a0, a1, txt in ev]
    open(path, 'w', encoding='utf-8').write(hdr + '\n'.join(lines) + '\n')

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
}
CLARITY = "unsharp=7:7:0.9:5:5:0.0,hqdn3d=1.2:1.2:3:3"

def reader(path, t, d, grade, w=1280, h=720, extra=''):
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},{CLARITY},{GRADES[grade]},fps={FPS}{extra}"
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', f'{t:.3f}', '-t', f'{d + 0.3:.3f}', '-i', path, '-vf', vf,
                             '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)

class Stream:
    def __init__(self, path, t, d, grade, w=1280, h=720):
        self.w, self.h = w, h; self.p = reader(path, t, d, grade, w, h); self.last = None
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
    k = 9  # ~2.2 s window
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
    CAP_Y = int(H * (0.84 if land else 0.75))
    cid = c['id']; os.makedirs(OUT, exist_ok=True)
    dur = c['dur']; N = int(round(dur * FPS))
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
        ly = int(H * (0.9 if land else 0.865)); lh = (48 if land else 62) if 'Motivational' in c['logo'] else (74 if land else 96)
        fc = fc.replace('format=yuv420p[v]', 'format=yuv420p[v0]') + f";[2:v]scale=-1:{lh},format=rgba,colorchannelmixer=aa=0.72[lg];[v0][lg]overlay=(W-w)/2:{ly}-h/2:enable='gte(t,0.6)',format=yuv420p[v]"
    outp = f"{OUT}/{cid}.mp4"
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                            '-i', f'{OUT}/{cid}.wav'] + (['-i', f"logos/{c['logo']}"] if c.get('logo') else []) + ['-filter_complex', fc, '-map', '[v]', '-map', '1:a',
                            '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-maxrate', '14M', '-bufsize', '28M', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
                            '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', '-t', f'{dur:.3f}', outp], stdin=subprocess.PIPE)
    main = None; tx = ty = None
    if page == 'islam':
        main = Stream(f"in/{c['src']}", 0, dur, c['grade'])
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
                cur_br = Stream(f"in/broll/{b[2]}", b[3], b[1], c['bgrade'] if c.get('bgrade') else c['grade'], fw - fw % 2, fh - fh % 2); cur_key = id(b)
            bimg = cur_br.read()
            p = (T - b[0]) / max(0.1, b[1])
            content = cover(bimg, bimg.shape[1] / 2 + (p - 0.5) * 40, bimg.shape[0] / 2, (1.06 + 0.07 * p) * zoom(T), fw, fh)
        else:
            if cur_br: cur_br.close(); cur_br = None; cur_key = None
            img = frame_src
            k = min(int(T * 4), len(tx) - 1)
            fx, fy = tx[k], ty[k]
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
            if bg_cache is None or i % 6 == 0:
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
