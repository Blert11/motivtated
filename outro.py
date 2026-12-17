"""Follow outro appended to a finished clip: the page's profile card pops in over a blurred last frame,
a finger taps the Follow button and it turns into Following.

usage: python outro.py <in.mp4> <out.mp4> <page: islam|motiv> <logo.png>
"""
import json
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SRC, DST, PAGE, LOGO = sys.argv[1:5]
DUR = 3.0
NAME = os.environ.get('OUTRO_NAME') or {'islam': 'AI Muslimani', 'motiv': 'AI Motivuesi'}[PAGE]
HANDLE = os.environ.get('OUTRO_HANDLE') or {'islam': '@aimuslimani', 'motiv': '@aimotivuesi'}[PAGE]
ACCENT = tuple(int(x) for x in os.environ['OUTRO_ACCENT'].split(',')) if os.environ.get('OUTRO_ACCENT') else {'islam': (255, 138, 36), 'motiv': (190, 242, 40)}[PAGE]
F_BOLD = 'fonts/Poppins-Bold.ttf'
F_SEMI = 'fonts/Poppins-Medium.ttf'


def probe(path):
    j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height,r_frame_rate,sample_rate,channels',
                                   '-show_entries', 'format=duration', '-of', 'json', path], capture_output=True, text=True).stdout)
    v = next(s for s in j['streams'] if s['codec_type'] == 'video')
    a = next((s for s in j['streams'] if s['codec_type'] == 'audio'), {})
    n, d = map(int, v['r_frame_rate'].split('/'))
    return v['width'], v['height'], n / d, float(j['format']['duration']), int(a.get('sample_rate', 48000))


W, H, FPS, CLIPDUR, SR = probe(SRC)
FPS = round(FPS)

# last frame of the clip, blurred and darkened: the outro sits on it
last = subprocess.run(['ffmpeg', '-v', 'error', '-sseof', '-0.15', '-i', SRC, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                      capture_output=True).stdout
bg_sharp = np.frombuffer(last[:W*H*3], np.uint8).reshape(H, W, 3)
small = cv2.resize(bg_sharp, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
bg_blur = cv2.resize(cv2.GaussianBlur(small, (0, 0), 9), (W, H), interpolation=cv2.INTER_LINEAR)
bg_blur = (bg_blur.astype(np.float32) * 0.42).astype(np.uint8)

S = W / 1080                       # layout scale (1080 wide in every frame)
CX, CY = W // 2, int(H * 0.44)
AV = int(250 * S)                  # avatar diameter


def font(path, size):
    return ImageFont.truetype(path, int(size * S))


def avatar():
    """round profile picture: dark disc with the page logo and an accent ring"""
    big = AV * 2
    im = Image.new('RGBA', (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, big - 1, big - 1), fill=ACCENT + (255,))
    r = int(big * 0.035)
    d.ellipse((r, r, big - 1 - r, big - 1 - r), fill=(14, 14, 16, 255))
    lg = Image.open(LOGO).convert('RGBA')
    lg.thumbnail((int(big * 0.56), int(big * 0.56)), Image.LANCZOS)
    im.alpha_composite(lg, ((big - lg.width) // 2, (big - lg.height) // 2))
    return im.resize((AV, AV), Image.LANCZOS)


AVATAR = avatar()
F_NAME, F_HANDLE, F_BTN = font(F_BOLD, 64), font(F_SEMI, 38), font(F_BOLD, 46)
BTN_W, BTN_H = int(380 * S), int(110 * S)


def touch(size, alpha):
    """touch indicator: soft white dot with a ring, like a screen-recording tap"""
    im = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=(255, 255, 255, int(70 * alpha)), outline=(255, 255, 255, int(230 * alpha)), width=max(2, size // 18))
    c = size * 0.3
    d.ellipse((c, c, size - c, size - c), fill=(255, 255, 255, int(235 * alpha)))
    return im





def ease(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def pop(x):
    """0 -> overshoot 1.1 -> 1"""
    x = min(max(x, 0.0), 1.0)
    return ease(x) * (1 + 0.12 * np.sin(np.pi * x))


def draw_text_center(layer, text, f, y, fill):
    d = ImageDraw.Draw(layer)
    w = d.textlength(text, font=f)
    d.text((CX - w / 2, y), text, font=f, fill=fill)


def frame(t):
    fade = ease(t / 0.35)
    base = (bg_sharp.astype(np.float32) * (1 - fade) + bg_blur.astype(np.float32) * fade).astype(np.uint8)
    im = Image.fromarray(base).convert('RGBA')
    over = Image.new('RGBA', (W, H), (0, 0, 0, 0))

    # avatar pop
    a = pop((t - 0.2) / 0.45)
    if a > 0.01:
        sz = max(2, int(AV * a))
        av = AVATAR.resize((sz, sz), Image.LANCZOS)
        over.alpha_composite(av, (CX - sz // 2, CY - sz // 2 - int(150 * S)))

    # name + handle
    k = ease((t - 0.5) / 0.35)
    if k > 0:
        txt = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        dy = int((1 - k) * 30 * S)
        draw_text_center(txt, NAME, F_NAME, CY + int(10 * S) + dy, (255, 255, 255, int(255 * k)))
        draw_text_center(txt, HANDLE, F_HANDLE, CY + int(92 * S) + dy, (205, 205, 210, int(255 * k)))
        over.alpha_composite(txt)

    # follow button
    b = ease((t - 0.75) / 0.35)
    tap = 1.75
    if b > 0:
        press = 1.0 - 0.08 * np.exp(-((t - tap) / 0.06) ** 2)
        bw, bh = int(BTN_W * press), int(BTN_H * press)
        by = CY + int(200 * S) + int((1 - b) * 40 * S)
        bx = CX - bw // 2
        btn = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(btn)
        followed = t >= tap
        fill = (60, 60, 66, int(255 * b)) if followed else ACCENT + (int(255 * b),)
        d.rounded_rectangle((bx, by, bx + bw, by + bh), radius=bh // 2, fill=fill)
        label = 'Following ✓' if followed else 'Follow'
        lf = F_BTN
        if followed:
            lf = ImageFont.truetype('fonts/Poppins-Bold.ttf', int(42 * S))
            label = 'Following'
        col = (255, 255, 255, int(255 * b)) if followed else (12, 12, 12, int(255 * b))
        lw = d.textlength(label, font=lf)
        extra = int(44 * S) if followed else 0
        tx = CX - (lw + extra) / 2
        d.text((tx, by + bh / 2), label, font=lf, fill=col, anchor='lm')
        if followed:                                    # tick
            x0, y0 = tx + lw + int(14 * S), by + bh / 2
            d.line([(x0, y0), (x0 + 10 * S, y0 + 10 * S), (x0 + 30 * S, y0 - 12 * S)], fill=col, width=max(3, int(6 * S)))
        # ring burst on tap
        if tap <= t <= tap + 0.45:
            r = (t - tap) / 0.45
            rr = int(BTN_W * 0.5 + r * 120 * S)
            d.ellipse((CX - rr, by + bh // 2 - rr * 0.45, CX + rr, by + bh // 2 + rr * 0.45),
                      outline=ACCENT + (int(200 * (1 - r)),), width=max(2, int(5 * S)))
        over.alpha_composite(btn)

        # tap: a touch dot glides in from the lower right, presses, then fades away
        if 1.05 <= t <= 2.6:
            m = ease((t - 1.05) / 0.55)
            gone = ease((t - 2.15) / 0.4)
            fx0, fy0 = CX + int(330 * S), by + int(520 * S)
            fx1, fy1 = CX + int(70 * S), by + bh // 2
            fx = fx0 + (fx1 - fx0) * m
            fy = fy0 + (fy1 - fy0) * m
            sz = int(96 * S * (1.0 - 0.25 * np.exp(-((t - tap) / 0.08) ** 2)))
            dot = touch(sz, min(1.0, (t - 1.05) / 0.2) * (1 - gone))
            over.alpha_composite(dot, (int(fx - sz / 2), int(fy - sz / 2)))

    im.alpha_composite(over)
    return np.asarray(im.convert('RGB'))


if os.environ.get('STILLS'):
    for t in (0.5, 1.0, 1.5, 1.8, 2.6):
        Image.fromarray(frame(t)).resize((W//3, H//3)).save(f'/tmp/st_{t}.png')
    sys.exit()

# outro audio: soft whoosh as the card comes in, a click on the tap, a small chime after
n = int(DUR * SR)
tt = np.arange(n) / SR
aud = np.zeros(n, np.float32)
rng = np.random.default_rng(3)
w = rng.standard_normal(n).astype(np.float32)
env = np.exp(-((tt - 0.4) / 0.18) ** 2) * 0.10
aud += np.convolve(w, np.ones(40) / 40, 'same') * env
ci = int(1.75 * SR)
click = np.exp(-np.arange(int(0.03 * SR)) / (0.004 * SR)) * np.sin(2 * np.pi * 2200 * np.arange(int(0.03 * SR)) / SR) * 0.35
aud[ci:ci + len(click)] += click
for f0, dt in ((880, 1.82), (1320, 1.92)):
    i0 = int(dt * SR); m = int(0.6 * SR)
    aud[i0:i0 + m] += (np.sin(2 * np.pi * f0 * np.arange(m) / SR) * np.exp(-np.arange(m) / (0.18 * SR)) * 0.12)[:len(aud) - i0]
aud = np.clip(aud, -1, 1)
pcm = (np.repeat(aud[:, None], 2, 1) * 32767).astype('<i2').tobytes()
open('/tmp/outro.raw', 'wb').write(pcm)

# outro video
p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                      '-f', 's16le', '-ar', str(SR), '-ac', '2', '-i', '/tmp/outro.raw',
                      '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
                      '-shortest', '/tmp/outro.mp4'], stdin=subprocess.PIPE)
for i in range(int(DUR * FPS)):
    p.stdin.write(frame(i / FPS).tobytes())
p.stdin.close(); p.wait()

# clip + outro
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', SRC, '-i', '/tmp/outro.mp4', '-filter_complex',
                f'[0:v]fps={FPS},setsar=1[v0];[1:v]fps={FPS},setsar=1[v1];[0:a]aresample={SR},aformat=channel_layouts=stereo[a0];'
                f'[1:a]aresample={SR},aformat=channel_layouts=stereo[a1];[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]',
                '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', DST], check=True)
print('ok', DST)
