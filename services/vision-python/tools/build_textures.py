"""Generate the seamless PBR material library shared by Designer Studio and the renderer.

    python tools/build_textures.py OUT_DIR [--size 2048]

Everything is synthesised here, so the pack carries no third-party licence.
Each set has basecolor / normal / roughness maps; `ao` is kept for the Studio loader.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

N = 2048


def rng(seed): return np.random.default_rng(seed)


def fbm(seed, beta=2.0, sx=1.0, sy=1.0, lo=0.0, hi=1e9):
    """Tileable noise in 0..1 made in frequency space. sx/sy stretch features along x/y."""
    fy = np.fft.fftfreq(N)[:, None] * N * sy
    fx = np.fft.rfftfreq(N)[None, :] * N * sx
    f = np.hypot(fx, fy); f[0, 0] = 1
    amp = f ** (-beta / 2) * (f >= lo) * (f <= hi); amp[0, 0] = 0
    r = rng(seed); ph = r.uniform(0, 2 * np.pi, amp.shape)
    n = np.fft.irfft2(amp * np.exp(1j * ph), s=(N, N))
    a, b = np.percentile(n, [.5, 99.5]); return np.clip((n - a) / (b - a), 0, 1).astype(np.float32)


def warp(img, dx, dy):
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    return cv2.remap(img, (x + dx).astype(np.float32) % N, (y + dy).astype(np.float32) % N, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)


def ramp(t, stops):
    t = np.clip(t, 0, 1); xs = [s[0] for s in stops]
    cs = np.array([[int(s[1][i:i + 2], 16) for i in (1, 3, 5)] for s in stops], np.float32) / 255
    return np.stack([np.interp(t, xs, cs[:, c]) for c in range(3)], -1).astype(np.float32)


def normal(height, strength):
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    gy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    n = np.dstack([-gx, gy, np.ones_like(gx)]); n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * .5 + .5


def grain(seed, rings=9.0):
    """Wood figure running along x: growth rings bent by slow noise, plus pores and fibres."""
    y = np.arange(N, dtype=np.float32)[:, None] / N
    slow = fbm(seed, 2.6, sx=5.0, sy=1.0, hi=9) - .5
    mid = fbm(seed + 1, 2.0, sx=9.0, sy=1.0, hi=60) - .5
    ring = np.abs(np.sin(np.pi * (rings * (y + slow * .55) + mid * .55)))
    ring = ring ** 1.6
    fibre = fbm(seed + 2, .7, sx=55.0, sy=1.0, lo=20)
    pores = np.clip((fbm(seed + 3, .2, sx=26.0, sy=1.0, lo=60) - .74) * 5, 0, 1)
    return ring, fibre, pores, fbm(seed + 4, 2.4, sx=3, sy=1, hi=12)


def wood_colour(g, stops, ring_w=.17, fibre_w=.36, tone_w=.18):
    ring, fibre, pores, tone = g
    t = .5 + (ring - .5) * ring_w + (fibre - .5) * fibre_w + (tone - .5) * tone_w
    c = ramp(t, stops); return c * (1 - .30 * pores[..., None])


OAK = [(0, '#8a6540'), (.35, '#b08a5e'), (.65, '#c7a478'), (1, '#dcc09a')]
WAL = [(0, '#2c1a10'), (.35, '#4d3020'), (.65, '#6b4731'), (1, '#8b6448')]


def veneer(stops, seed):
    g = grain(seed); c = wood_colour(g, stops); h = -g[2] * .8 + g[1] * .25
    return c, h, .42 + .12 * g[1] + .15 * g[2], 1.6


def boards(stops, seed, rows=12):
    """Staggered floorboards; every board takes its own window of its own grain."""
    g = [grain(seed + 10 * k, 5 + k) for k in range(3)]; cols = [wood_colour(x, stops, .24, .34, .22) for x in g]
    hs = [-x[2] * .7 + x[1] * .2 for x in g]
    out = np.zeros((N, N, 3), np.float32); H = np.zeros((N, N), np.float32); r = rng(seed + 99); bh = N // rows; edges = np.linspace(0, N, rows + 1).astype(int)
    for j in range(rows):
        cuts = sorted([(j * 0.37 + r.uniform(-.05, .05)) % 1, (j * 0.37 + .5 + r.uniform(-.07, .07)) % 1]); y0 = edges[j]; bh = edges[j + 1] - y0
        for i in range(2):
            a, b = int(cuts[i] * N), int((cuts[(i + 1) % 2] + (1 if i else 0)) * N); xs = np.arange(a, b) % N
            k = r.integers(3); oy, ox = r.integers(N), r.integers(N); ys = (np.arange(bh) + oy) % N; xx = (xs + ox) % N
            tint = np.float32([1, 1, 1]) * r.uniform(.88, 1.07) * np.float32([1, r.uniform(.985, 1.0), r.uniform(.95, 1.0)])
            out[np.ix_(np.arange(y0, y0 + bh), xs)] = cols[k][np.ix_(ys, xx)] * tint
            hh = hs[k][np.ix_(ys, xx)] + r.uniform(-.15, .15)
            ed = np.minimum(np.arange(bh), np.arange(bh)[::-1])[:, None]; ex = np.minimum(np.arange(b - a), np.arange(b - a)[::-1])[None]
            m = np.clip(np.minimum(ed, ex) / 5.0, 0, 1); H[np.ix_(np.arange(y0, y0 + bh), xs)] = hh - (1 - m) ** 2 * 2.6
            out[np.ix_(np.arange(y0, y0 + bh), xs)] *= (.38 + .62 * np.clip(np.minimum(ed, ex) / 2.4, 0, 1))[..., None]
    return out, H, .40 + .14 * fbm(seed + 5, 1.8), 1.5


def herringbone(stops, seed):
    g = [grain(seed + 10 * k, 5) for k in range(3)]; cols = [wood_colour(x, stops, .22, .34, .2) for x in g]; r = rng(seed)
    # block w x 4w on a 45 degree lattice, laid square here and rotated by UV in use
    w = N // 16; L = 4 * w; out = np.zeros((N, N, 3), np.float32); H = np.zeros((N, N), np.float32)
    yy, xx = np.mgrid[0:N, 0:N]; cx, cy = xx // w, yy // w; d = (cx - cy) % 8; horiz = d < 4
    bx = np.where(horiz, cx - d, cx); by = np.where(horiz, cy, cy - (7 - d)); key = ((bx % 16) * 31 + (by % 16) * 977 + horiz * 7) % 997
    u = np.where(horiz, d * w + xx % w, (7 - d) * w + yy % w); v = np.where(horiz, yy % w, xx % w)
    tb = r.uniform(.88, 1.08, 997).astype(np.float32); oy = r.integers(0, N, 997); ox = r.integers(0, N, 997); kk = r.integers(0, 3, 997)
    for k in range(3):
        m = kk[key] == k; out[m] = cols[k][(v[m] * 1 + oy[key[m]]) % N, (u[m] + ox[key[m]]) % N]
    out *= tb[key][..., None]; e = np.minimum(np.minimum(u, L - 1 - u), np.minimum(v, w - 1 - v)); m = np.clip(e / 4.0, 0, 1)
    out *= (.42 + .58 * np.clip(e / 2.2, 0, 1))[..., None]; H = tb[key] * .4 - (1 - m) ** 2 * 2.4
    return out, H, .42 + .12 * fbm(seed + 5, 1.8), 1.4


def veins(seed, freq, sharp, w=1.0):
    a = fbm(seed, 2.9, hi=freq); y = np.arange(N, dtype=np.float32)[:, None] / N; x = y.T; a = np.abs(((x + 1 * y) * 1.0 + (a - .5) * 1.5) % 1 - .5) * 2; a = .5 + (a - .5) * .5; a = warp(a, (fbm(seed + 1, 2.9, hi=26) - .5) * 210, (fbm(seed + 2, 2.9, hi=26) - .5) * 210)
    v = np.exp(-np.abs(a - .5) * sharp); return v * np.clip(fbm(seed + 3, 2.2, hi=8) * 2.2 - .55, 0, 1) * w


def marble(seed, dark=False):
    cloud = fbm(seed + 20, 2.7, hi=40); big = veins(seed, 5, 42) ; fine = veins(seed + 7, 11, 95) * .7; gold = veins(seed + 13, 6, 60) * .6
    if dark:
        c = ramp(cloud, [(0, '#0d0d0f'), (.6, '#1a1a1d'), (1, '#2b2a2c')]); v = np.clip(big * .55 + fine * .8, 0, 1)[..., None]
        c = c * (1 - v) + np.float32([.80, .76, .70]) * v; g = (gold * .5)[..., None]; c = c * (1 - g) + np.float32([.62, .45, .24]) * g
    else:
        c = ramp(cloud, [(0, '#dcdad6'), (.45, '#edebe7'), (1, '#f7f5f2')]); v = np.clip(big * .62 + fine * .42, 0, .82)[..., None]
        c = c * (1 - v) + np.float32([.50, .49, .48]) * v; g = (gold * .28)[..., None]; c = c * (1 - g) + np.float32([.72, .60, .42]) * g
    return c, cloud * .02, .10 + .08 * cloud, .3


def tile(seed, base=('#c9c2b6', '#ddd7cc', '#e9e4da'), n=2, grout='#aaa296', rough=.32):
    c = ramp(fbm(seed, 2.4, hi=60) * .75 + fbm(seed + 1, 1.0) * .25, [(0, base[0]), (.5, base[1]), (1, base[2])]); s = N // n; r = rng(seed)
    yy, xx = np.mgrid[0:N, 0:N]; tint = r.uniform(.96, 1.03, (n, n))[yy // s, xx // s]; c = c * tint[..., None]
    e = np.minimum(np.minimum(xx % s, s - 1 - xx % s), np.minimum(yy % s, s - 1 - yy % s)).astype(np.float32); m = np.clip((e - 2.5) / 3, 0, 1)
    gc = np.float32([int(grout[i:i + 2], 16) / 255 for i in (1, 3, 5)]); c = c * m[..., None] + gc * (1 - m[..., None])
    return c, m * 2.2 + fbm(seed + 3, 1.6) * .10, rough + .1 * fbm(seed + 2, 2) + .4 * (1 - m), 1.1


def plaster(seed, lo='#e9e7e2', hi='#f6f5f2', mottled=.3, rough=.86):
    a = fbm(seed, 2.2, hi=50); b = fbm(seed + 1, 1.2, lo=30); return ramp(.5 + (a - .5) * mottled * 2 + (b - .5) * .2, [(0, lo), (1, hi)]), b * .7 + a * .3, np.full((N, N), rough, np.float32) + .06 * b, .9


def weave(seed, lo, hi, threads=128, slub=.5, twill=False):
    """Over/under yarns with uneven thickness and colour, so cloth reads as cloth up close."""
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32); p = N / threads
    dx = (fbm(seed, 1.6, sy=1, sx=1, lo=2, hi=90) - .5) * p * slub; dy = (fbm(seed + 1, 1.6, lo=2, hi=90) - .5) * p * slub
    u, v = (xx + dx) / p, (yy + dy) / p; iu, iv = np.floor(u).astype(int) % threads, np.floor(v).astype(int) % threads
    warpy = ((iu + iv * (1 if not twill else 1)) % (2 if not twill else 4)) < (1 if not twill else 2); fu, fv = u % 1 - .5, v % 1 - .5
    across = np.where(warpy, fu, fv); along = np.where(warpy, fv, fu)
    h = np.sqrt(np.clip(1 - (across * 2) ** 2, 0, 1)) * (.55 + .45 * np.cos(along * np.pi)); r = rng(seed)
    yarn = np.where(warpy, r.uniform(0, 1, threads)[iu], r.uniform(0, 1, threads)[iv]); fuzz = fbm(seed + 2, .4, lo=100)
    t = .22 + .5 * h + .25 * (yarn - .5) + .24 * (fuzz - .5) + .12 * (fbm(seed + 3, 2, hi=20) - .5)
    return ramp(t, [(0, lo), (1, hi)]), h + fuzz * .25, .84 + .1 * (1 - h), 2.6


def boucle(seed, lo, hi):
    a = fbm(seed, .6, lo=26, hi=90); b = fbm(seed + 1, .5, lo=26, hi=90); loops = np.sin(a * 21) * .5 + .5; loops = np.maximum(loops, np.sin(b * 21) * .5 + .5) * .7 + fbm(seed + 2, .3, lo=120) * .3
    return ramp(loops, [(0, lo), (.5, hi), (1, hi)]), loops * 2.2, np.full((N, N), .93, np.float32), 1.7


def rug(seed):
    c, h, r, _ = weave(seed, '#b3a894', '#e6decf', 170, .8); yy, xx = np.mgrid[0:N, 0:N].astype(np.float32); w = (fbm(seed + 8, 2, hi=50) - .5) * 22
    s = N / 4; a = np.abs(((xx + w) / s + (yy + w) / s) % 1 - .5); b = np.abs(((xx + w) / s - (yy + w) / s) % 1 - .5); ln = np.clip(1 - np.minimum(a, b) * s / 13, 0, 1) ** .6
    ln = ln * np.clip(fbm(seed + 9, .8, lo=20) * 1.6, .35, 1); k = np.float32([.33, .27, .22]); return c * (1 - .8 * ln[..., None]) + k * .8 * ln[..., None], h + ln * .5, r, 2.2


def metal(seed):
    s = fbm(seed, .5, sx=1, sy=60, lo=0); s = fbm(seed, .6, sx=70, sy=1); return ramp(s, [(0, '#c3c3c3'), (1, '#e2e2e2')]), s * .3, .26 + .14 * s, .7


def terrazzo(seed):
    r = rng(seed); im = np.full((N, N, 3), .88, np.float32) * (0.97 + .05 * fbm(seed, 2)[..., None]); pal = ['#b7a48c', '#8d8a84', '#d9cdbb', '#5e5b57', '#c98f6b', '#f7f4ee', '#a9b0a6']
    for _ in range(5200):
        x, y, s = r.uniform(0, N), r.uniform(0, N), r.uniform(6, 34); k = r.integers(5, 8); an = np.sort(r.uniform(0, 6.283, k)); pt = np.stack([np.cos(an), np.sin(an)], 1) * s * r.uniform(.6, 1, (k, 1))
        h = pal[r.integers(len(pal))]; c = [int(h[i:i + 2], 16) / 255 * r.uniform(.92, 1.05) for i in (1, 3, 5)]
        for ox in (-N, 0, N):
            for oy in (-N, 0, N):
                if -40 < x + ox < N + 40 and -40 < y + oy < N + 40: cv2.fillPoly(im, [np.int32(pt + [x + ox, y + oy])], c, cv2.LINE_AA)
    return im, fbm(seed + 1, 2) * .03, .16 + .06 * fbm(seed + 2, 2), .3


SETS = {
    'oak': lambda: boards(OAK, 11), 'walnut': lambda: boards(WAL, 41), 'herringbone': lambda: herringbone(OAK, 71),
    'oak_veneer': lambda: veneer(OAK, 101), 'walnut_veneer': lambda: veneer(WAL, 131),
    'marble': lambda: marble(203), 'marble_black': lambda: marble(233, True), 'tile': lambda: tile(261),
    'concrete': lambda: plaster(281, '#aaa49b', '#c0bbb2', .6, .68), 'plaster': lambda: plaster(301),
    'fabric_sand': lambda: weave(321, '#b9ac99', '#f3ede2'), 'fabric_charcoal': lambda: weave(341, '#1c1d1f', '#5b5d60'),
    'boucle': lambda: boucle(361, '#bdb3a4', '#f6f1e8'), 'rug': lambda: rug(381), 'brushed_metal': lambda: metal(401), 'terrazzo': lambda: terrazzo(421),
}


def save(path, img, size, q):
    im = np.clip(img * 255 + .5, 0, 255).astype(np.uint8)
    if size != N: im = cv2.resize(im, (size, size), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(path), im[..., ::-1] if im.ndim == 3 else im, [cv2.IMWRITE_WEBP_QUALITY, q])


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--size', type=int, default=2048); ap.add_argument('--web'); ap.add_argument('--only'); a = ap.parse_args()
    for name, fn in SETS.items():
        if a.only and name not in a.only.split(','): continue
        c, h, r, s = fn(); nm = normal(h, s)
        for root, size, q in [(a.out, a.size, 88)] + ([(a.web, 1024, 82)] if a.web else []):
            d = Path(root) / name; d.mkdir(parents=True, exist_ok=True)
            save(d / 'basecolor.webp', c, size, q); save(d / 'normal.webp', nm, size, q); save(d / 'roughness.webp', r, min(size, 1024), 78); save(d / 'ao.webp', np.ones((N, N), np.float32), 64, 60)
        print(name, flush=True)
