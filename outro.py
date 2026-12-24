"""Follow outro (2026-12-24): the animated version again (logo pops in, name rises, a touch dot taps Follow and it
turns into Following), drawn simple and flat: plain pills, no glow or burst, only a soft click. 2.6 seconds.

usage: python outro.py <in.mp4> <out.mp4> <page: islam|motiv> <logo.png> [--trim SECONDS]
  --trim: the input is an already finished clip; keep only its first SECONDS (drops an older outro)
"""
import json
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SRC, DST, PAGE, LOGO = sys.argv[1:5]
TRIM = float(sys.argv[sys.argv.index('--trim') + 1]) if '--trim' in sys.argv else None
DUR = 2.6
NAME = {'islam': 'AI Muslimani', 'motiv': 'AI Motivuesi'}[PAGE]
HANDLE = {'islam': '@aimuslimani', 'motiv': '@aimotivuesi'}[PAGE]
ACCENT = {'islam': (255, 138, 36), 'motiv': (190, 242, 40)}[PAGE]


def probe(path):
    j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height,r_frame_rate,sample_rate',
                                   '-show_entries', 'format=duration', '-of', 'json', path], capture_output=True, text=True).stdout)
    v = next(s for s in j['streams'] if s['codec_type'] == 'video')
    a = next((s for s in j['streams'] if s['codec_type'] == 'audio'), {})
    n, d = map(int, v['r_frame_rate'].split('/'))
    return v['width'], v['height'], n / d, float(j['format']['duration']), int(a.get('sample_rate', 48000))


W, H, FPS, CLIPDUR, SR = probe(SRC)
FPS = round(FPS)
END = TRIM if TRIM else CLIPDUR
# background: the picture just before the clip's fade-out, blurred and dark
raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{max(0, END - 0.75):.3f}', '-i', SRC, '-frames:v', '1', '-f', 'rawvideo',
                      '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
pic = np.frombuffer(raw[:W * H * 3], np.uint8).reshape(H, W, 3)
small = cv2.resize(pic, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
BG = (cv2.resize(cv2.GaussianBlur(small, (0, 0), 10), (W, H), interpolation=cv2.INTER_LINEAR).astype(np.float32) * 0.35).astype(np.uint8)

S = min(W, H) / 1080
CX, CY = W // 2, int(H * 0.45)
AV = int(200 * S)


def avatar():
    big = AV * 2
    im = Image.new('RGBA', (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, big - 1, big - 1), fill=(255, 255, 255, 235))
    r = int(big * 0.025)
    d.ellipse((r, r, big - 1 - r, big - 1 - r), fill=(16, 16, 18, 255))
    lg = Image.open(LOGO).convert('RGBA')
    lg.thumbnail((int(big * 0.55), int(big * 0.55)), Image.LANCZOS)
    im.alpha_composite(lg, ((big - lg.width) // 2, (big - lg.height) // 2))
    return im.resize((AV, AV), Image.LANCZOS)


AVATAR = avatar()
F_NAME = ImageFont.truetype('fonts/Poppins-Bold.ttf', int(54 * S))
F_HANDLE = ImageFont.truetype('fonts/Poppins-Medium.ttf', int(34 * S))
F_BTN = ImageFont.truetype('fonts/Poppins-Bold.ttf', int(36 * S))


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


BTN_W, BTN_H = int(250 * S), int(78 * S)
BTN_Y = CY + int(170 * S)
F_BTN2 = ImageFont.truetype('fonts/Poppins-SemiBold.ttf', int(32 * S))


def pop(x):
    """0 -> small overshoot -> 1"""
    x = min(max(x, 0.0), 1.0)
    return ease(x) * (1 + 0.08 * np.sin(np.pi * x))


TAP = 1.55


def frame(t):
    base = Image.fromarray((BG.astype(np.float32) * ease(t / 0.35)).astype(np.uint8)).convert('RGBA')   # up from black
    over = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    # avatar pops in
    a = pop((t - 0.15) / 0.4)
    if a > 0.01:
        sz = max(2, int(AV * a))
        over.alpha_composite(AVATAR.resize((sz, sz), Image.LANCZOS), (CX - sz // 2, CY - sz // 2 - int(120 * S)))
    # name + handle rise in
    k = ease((t - 0.4) / 0.35)
    if k > 0:
        dy = int((1 - k) * 24 * S)
        d.text((CX, CY + int(20 * S) + dy), NAME, font=F_NAME, fill=(255, 255, 255, int(255 * k)), anchor='mt')
        d.text((CX, CY + int(92 * S) + dy), HANDLE, font=F_HANDLE, fill=(200, 200, 205, int(255 * k)), anchor='mt')
    # follow button: plain flat pill; on the tap it turns into a dark Following pill (no glow, no burst)
    b = ease((t - 0.65) / 0.3)
    if b > 0:
        press = 1.0 - 0.06 * np.exp(-((t - TAP) / 0.05) ** 2)
        bw, bh = int(BTN_W * press), int(BTN_H * press)
        by = BTN_Y + int((1 - b) * 24 * S) + (BTN_H - bh) // 2
        x0 = CX - bw // 2
        al = int(255 * b)
        if t < TAP:
            d.rounded_rectangle((x0, by, x0 + bw, by + bh), radius=bh // 2, fill=ACCENT + (al,))
            d.text((CX, by + bh / 2), 'Follow', font=F_BTN, fill=(14, 14, 14, al), anchor='mm')
        else:
            d.rounded_rectangle((x0, by, x0 + bw, by + bh), radius=bh // 2, fill=(255, 255, 255, int(30 * b)),
                                outline=(255, 255, 255, int(150 * b)), width=max(2, int(2.5 * S)))
            d.text((CX, by + bh / 2), 'Following', font=F_BTN2, fill=(255, 255, 255, al), anchor='mm')
    # tap: a plain touch dot glides in, presses the button, fades away
    if 1.0 <= t <= 2.3:
        m = ease((t - 1.0) / 0.5)
        gone = ease((t - 1.85) / 0.35)
        fx0, fy0 = CX + int(300 * S), BTN_Y + int(460 * S)
        fx1, fy1 = CX + int(40 * S), BTN_Y + BTN_H // 2
        fx, fy = fx0 + (fx1 - fx0) * m, fy0 + (fy1 - fy0) * m
        r = int(34 * S * (1.0 - 0.2 * np.exp(-((t - TAP) / 0.07) ** 2)))
        al = min(1.0, (t - 1.0) / 0.2) * (1 - gone)
        d.ellipse((fx - r, fy - r, fx + r, fy + r), fill=(255, 255, 255, int(150 * al)))
    base.alpha_composite(over)
    return np.asarray(base.convert('RGB'))


if '--stills' in sys.argv:
    for t in (0.3, 0.7, 1.3, 1.6, 2.4):
        Image.fromarray(frame(t)).resize((W // 3, H // 3)).save(f'/tmp/st3_{t}.png')
    sys.exit()

# quiet outro audio (the clip's music already faded out)
aud = np.zeros(int(DUR * SR), np.float32)          # just a soft click on the tap
ci = int(TAP * SR); m = int(0.03 * SR)
aud[ci:ci + m] += np.exp(-np.arange(m) / (0.004 * SR)) * np.sin(2 * np.pi * 2200 * np.arange(m) / SR) * 0.25
open('/tmp/outro.raw', 'wb').write((np.repeat(aud[:, None], 2, 1) * 32767).astype('<i2').tobytes())
p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                      '-f', 's16le', '-ar', str(SR), '-ac', '2', '-i', '/tmp/outro.raw',
                      '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
                      '-shortest', '/tmp/outro.mp4'], stdin=subprocess.PIPE)
for i in range(int(DUR * FPS)):
    p.stdin.write(frame(i / FPS).tobytes())
p.stdin.close(); p.wait()

trim_v = f'trim=0:{TRIM:.3f},setpts=PTS-STARTPTS,' if TRIM else ''
trim_a = f'atrim=0:{TRIM:.3f},asetpts=PTS-STARTPTS,' if TRIM else ''
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', SRC, '-i', '/tmp/outro.mp4', '-filter_complex',
                f'[0:v]{trim_v}fps={FPS},setsar=1[v0];[1:v]fps={FPS},setsar=1[v1];[0:a]{trim_a}aresample={SR},aformat=channel_layouts=stereo[a0];'
                f'[1:a]aresample={SR},aformat=channel_layouts=stereo[a1];[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]',
                '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', DST], check=True)
print('ok', DST)
