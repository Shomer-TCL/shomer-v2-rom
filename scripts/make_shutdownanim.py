#!/usr/bin/env python3
"""Makes the Shomer power-off animation from the approved boot animation's own frames, so both match exactly.

  make_shutdownanim.py <bootanimation.zip> <shutdownanimation.zip>      needs Pillow and numpy

The boot animation run backwards in feel: shield and name fade in, the name sinks away, the tick is un-drawn, the
shield shrinks to a point of light, the light goes out. 240x320, 20 fps, about 3 seconds: MtkShutdownThread turns the
backlight off 4 s after power off is chosen, so the last frame (plain black) must be reached before that.
Same input gives the same pixels (fixed zip dates); part1 is one black frame, held till the phone is off.
"""
import hashlib, io, sys, zipfile
import numpy as np
from PIL import Image

W, H, FPS = 240, 320, 20
BOOT_SHA = '255a83ef10247dd3ddf8e3cff618d1cff02416b4d3759b29ebe20ee9980bce51'
CX, CY = 119.5, 120.0          # centre of the shield
FADE_IN, HOLD = 5, 12          # frames
TEXT = 8                       # name sinks away
TICK = list(range(24, 11, -1)) # boot frames 24..12 backwards: the tick is un-drawn, 12 is the bare shield
SHRINK, GLOW = 13, 7
SPARK = np.array([74, 139, 255], float)

raw = open(sys.argv[1], 'rb').read()
if hashlib.sha256(raw).hexdigest() != BOOT_SHA: sys.exit('not the approved boot animation')
zin = zipfile.ZipFile(io.BytesIO(raw))
def boot(n): return np.asarray(Image.open(io.BytesIO(zin.read('part0/%05d.png' % n))).convert('RGB'), float)

BG = boot(0)[2, 2]
full, notext = boot(40), boot(25)
name = np.clip(full - notext, 0, None)
name[:165] = 0; name[210:] = 0          # the name's own light, without shield or loader dots
def smooth(t): t = min(max(t, 0.0), 1.0); return t * t * (3 - 2 * t)

def moved(a, scale=1.0, dy=0.0):
    """Light layer a, scaled about the shield's centre and moved down by dy (float, so slow moves stay smooth)."""
    out = []
    for c in range(3):
        im = Image.fromarray(a[:, :, c].astype('float32'), 'F')
        k = 1 / scale
        s = 4                            # 4x4 samples a pixel
        big = im.transform((W * s, H * s), Image.AFFINE,
                           (k / s, 0, CX + .5 - k * (CX + .5), 0, k / s, CY + .5 - k * (CY + .5 + dy)), Image.BILINEAR)
        out.append(np.asarray(big).reshape(H, s, W, s).mean((1, 3)))
    return np.stack(out, 2)

yy, xx = np.mgrid[0:H, 0:W]
dist = np.hypot(xx - CX, yy - CY)
def spark(r, glow, power):
    core = np.clip(r + .5 - dist, 0, 1)
    halo = np.exp(-(dist / glow) ** 2) * .8
    return (np.maximum(core, halo) * power)[:, :, None] * SPARK

frames = []
for i in range(FADE_IN): frames.append((notext + name) * smooth((i + 1) / FADE_IN))
frames += [notext + name] * HOLD
seq = [boot(n) for n in TICK]
for i in range(TEXT + len(seq) - 3):    # the tick starts to go just before the name is gone
    t = smooth((i + 1) / TEXT)
    j = i - (TEXT - 3)
    base = seq[j] if j >= 0 else notext
    frames.append(base + moved(name, 1.0, 6 * t) * (1 - t))
light = seq[-1] - BG                    # bare shield with its glow
for i in range(SHRINK):
    t = (i + 1) / SHRINK
    s = 1 + .06 * np.sin(np.pi * t / .3) if t < .3 else 1 - .93 * ((t - .3) / .7) ** 1.7
    k = smooth((t - .74) / .26)          # shield hands over to the point of light
    frames.append(BG * (1 - smooth((t - .4) / .6)) + moved(light, s) * (1 - k) + spark(4.5, 11, k))
for i in range(GLOW):
    t = (i + 1) / GLOW
    frames.append(spark(4.5 * (1 - smooth(t * 1.15)), 11 + 16 * t, (1 - t) ** 1.4))

def png(a):
    b = io.BytesIO(); Image.fromarray(np.clip(a + .5, 0, 255).astype('uint8'), 'RGB').save(b, 'PNG', optimize=True); return b.getvalue()
files = [('desc.txt', b'%d %d %d\np 1 0 part0\np 0 0 part1\n' % (W, H, FPS))]
files += [('part0/%05d.png' % i, png(f)) for i, f in enumerate(frames)]
files += [('part1/00000.png', png(np.zeros((H, W, 3))))]
with zipfile.ZipFile(sys.argv[2], 'w', zipfile.ZIP_STORED) as z:
    for n, b in files:
        zi = zipfile.ZipInfo(n, (2009, 1, 1, 0, 0, 0)); zi.external_attr = 0o644 << 16; z.writestr(zi, b)
out = open(sys.argv[2], 'rb').read()
print(len(frames), 'frames,', len(frames) / FPS, 's,', len(out), 'bytes, sha256', hashlib.sha256(out).hexdigest())
