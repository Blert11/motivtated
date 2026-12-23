"""Simple follow outro (2026-12-23): the last picture softly blurs and darkens, the page's round logo, name and
handle fade in with a plain Follow pill. No finger, no tap, no sound effects. 2 seconds.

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
DUR = 2.0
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


# the static card, drawn once
CARD = Image.new('RGBA', (W, H), (0, 0, 0, 0))
CARD.alpha_composite(AVATAR, (CX - AV // 2, CY - AV // 2 - int(120 * S)))
d = ImageDraw.Draw(CARD)
d.text((CX, CY + int(20 * S)), NAME, font=F_NAME, fill=(255, 255, 255, 255), anchor='mt')
d.text((CX, CY + int(92 * S)), HANDLE, font=F_HANDLE, fill=(200, 200, 205, 255), anchor='mt')
bw, bh = int(250 * S), int(78 * S); by = CY + int(170 * S)
d.rounded_rectangle((CX - bw // 2, by, CX + bw // 2, by + bh), radius=bh // 2, fill=ACCENT + (255,))
d.text((CX, by + bh / 2), 'Follow', font=F_BTN, fill=(14, 14, 14, 255), anchor='mm')
CARD = np.asarray(CARD).astype(np.float32)
CARD_RGB, CARD_A = CARD[..., :3], CARD[..., 3:] / 255.0


def frame(t):
    base = BG.astype(np.float32) * ease(t / 0.35)      # the clip already faded to black: come up from black
    a = ease((t - 0.2) / 0.45)
    if a > 0:
        dy = int((1 - a) * 18 * S)
        card_rgb = np.roll(CARD_RGB, dy, axis=0); card_a = np.roll(CARD_A, dy, axis=0) * a
        base = base * (1 - card_a) + card_rgb * card_a
    return np.clip(base, 0, 255).astype(np.uint8)


if '--stills' in sys.argv:
    for t in (0.2, 0.5, 1.0, 1.9):
        Image.fromarray(frame(t)).resize((W // 3, H // 3)).save(f'/tmp/st2_{t}.png')
    sys.exit()

# quiet outro audio (the clip's music already faded out)
open('/tmp/outro.raw', 'wb').write(np.zeros(int(DUR * SR) * 2, '<i2').tobytes())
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
