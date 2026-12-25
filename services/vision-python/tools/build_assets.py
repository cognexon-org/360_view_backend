"""Model the furniture pack shared by Designer Studio and the server renderer.

    blender --background --python tools/build_assets.py -- OUT_DIR [--only sofa,plant]

Conventions: metres, Z up in Blender (Y up in the GLB), standing on the floor, front facing -Y
(+Z in the GLB). Every mesh is named after a material token (FABRIC_MAIN, WOOD, BRASS ...) that both
renderers map to the same PBR set, and UVs are in metres so texture scale is always physical.
"""
import argparse, json, math, os, random, sys
import bpy, bmesh
import numpy as np
from mathutils import Matrix, Vector, noise

PI = math.pi
PARTS = {}


def add(tok, bm, smooth=True, auto=None):
    if auto is None: auto = 40
    me = bpy.data.meshes.new(tok); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.normal_update()
    # Blender guesses wrong when a shape is closed but for a pinhole, and the piece then looks torn from the front.
    if sum(len(e.link_faces) < 2 for e in bm.edges) < len(bm.edges) * .02 and bm.calc_volume(signed=True) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces); bm.normal_update()
    for f in bm.faces: f.smooth = smooth
    if smooth:
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(auto): e.smooth = False
    bm.to_mesh(me); bm.free(); PARTS.setdefault(tok, []).append(me)


def xf(bm, loc=(0, 0, 0), rot=(0, 0, 0)):
    m = Matrix.Translation(loc) @ Matrix.Rotation(rot[2], 4, 'Z') @ Matrix.Rotation(rot[1], 4, 'Y') @ Matrix.Rotation(rot[0], 4, 'X')
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts); return bm


def box(tok, w, d, h, x=0, y=0, z=0, r=.004, seg=2, rot=(0, 0, 0)):
    """Hard-edged part. z is the underside."""
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1); bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
    r = min(r, w * .49, d * .49, h * .49)
    if r > .0005: bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=seg, profile=.5, affect='EDGES')
    add(tok, xf(bm, (x, y, z + h / 2), rot))


def soft(tok, w, d, h, x=0, y=0, z=0, r=.06, n=12, puff=(0, 0, .03), wrinkle=.004, seed=0, rot=(0, 0, 0), fn=None, seam=None):
    """Upholstered block: rounded, crowned on the chosen axes, lightly creased. z is the underside."""
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=2); bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=n, use_grid_fill=True)
    H = Vector((w / 2, d / 2, h / 2)); r = min(r, *(q * .98 for q in H)); I = Vector((H.x - r, H.y - r, H.z - r))
    for v in bm.verts:
        u = v.co.copy(); q = Vector((math.copysign(1 - (1 - abs(c)) ** 1.35, c) if abs(c) < 1 else c for c in u))
        p = Vector((q[i] * H[i] for i in range(3))); c = Vector((max(-I[i], min(I[i], p[i])) for i in range(3))); o = p - c
        if o.length > 1e-9: p = c + o.normalized() * r
        k = [1 - (p[i] / H[i]) ** 2 for i in range(3)]
        for i in range(3):
            a, b = [j for j in range(3) if j != i]; p[i] += math.copysign(1, u[i]) * puff[i] * max(0, k[a]) * max(0, k[b]) * min(1, abs(p[i]) / H[i])
        if wrinkle:
            e = 1 - min(1, max(k[0], 0) * max(k[1], 0) * 3); s = Vector((seed * 3.1, seed * 1.7, seed * .9))
            p += (p - c).normalized() * wrinkle * (noise.noise(p * 9 + s) * .8 + noise.noise(Vector((p.x * 24, p.y * 24, p.z * 7)) + s) * .5 * (.3 + e)) if (p - c).length else Vector((0, 0, wrinkle * noise.noise(p * 9 + s)))
        if fn: p = fn(p, H)
        v.co = p
    if seam is not None: # piped seam around the edge
        pts = []; R = r * .75
        for cx, cy, a0 in ((I.x, I.y, 0), (-I.x, I.y, PI / 2), (-I.x, -I.y, PI), (I.x, -I.y, 1.5 * PI)):
            for i in range(7): a = a0 + i / 6 * PI / 2; pts.append((cx + r * math.cos(a), cy + r * math.sin(a), seam))
        t = tube_bm(pts + [pts[0]], .0045, 6); add(tok, xf(t, (x, y, z + h / 2), rot), auto=80)
    add(tok, xf(bm, (x, y, z + h / 2), rot), auto=80)


def pillow(tok, w, h, x=0, y=0, z=0, t=.16, seed=0, rot=(0, 0, 0)):
    def f(u, v, s):
        a, b = u * 2 - 1, v * 2 - 1; e = max(0, (1 - a * a)) ** .42 * max(0, (1 - b * b)) ** .42; k = 1 - .055 * (1 - b * b) * abs(a) ** 6; q = 1 - .055 * (1 - a * a) * abs(b) ** 6; n = noise.noise(Vector((a * 2.2 + seed, b * 2.2, s))) * .10 + noise.noise(Vector((a * 7, b * 7 + seed, s))) * .035
        return Vector((a * w / 2 * k, s * t / 2 * e * (1 + n), b * h / 2 * q))
    bm = bmesh.new()
    for s in (-1, 1):
        n = 26; V = [[bm.verts.new(f(i / n, j / n, s)) for j in range(n + 1)] for i in range(n + 1)]
        for i in range(n):
            for j in range(n): bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1])[::-s]) # both sides face outwards
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.0006); add(tok, xf(bm, (x, y, z + h / 2), rot), auto=120)
    edge = [f(q, 0, 1) for q in np.linspace(0, 1, 24)] + [f(1, q, 1) for q in np.linspace(0, 1, 24)] + [f(1 - q, 1, 1) for q in np.linspace(0, 1, 24)] + [f(0, 1 - q, 1) for q in np.linspace(0, 1, 24)]; edge = [p for i, p in enumerate(edge) if i == 0 or (p - edge[i - 1]).length > 1e-5]; add(tok, xf(tube_bm(edge, .004, 6), (x, y, z + h / 2), rot), auto=120)


def tube_bm(pts, r, seg=12, cap=True):
    pts = [Vector(p) for p in pts]; bm = bmesh.new(); rings = []; up = Vector((0, 0, 1))
    closed = (pts[0] - pts[-1]).length < 1e-6
    for i, p in enumerate(pts):
        a = pts[i - 1] if i else (pts[-2] if closed else p); b = pts[i + 1] if i < len(pts) - 1 else (pts[1] if closed else p); t = (b - a).normalized()
        s = t.cross(up); s = s if s.length > .05 else t.cross(Vector((0, 1, 0))); s.normalize(); q = s.cross(t); R = r[i] if isinstance(r, (list, tuple)) else r
        if rings: # keep frames from flipping
            pr = rings[-1][1]; s = (pr - t * pr.dot(t)).normalized(); q = s.cross(t)
        rings.append(([bm.verts.new(p + (s * math.cos(k / seg * 2 * PI) + q * math.sin(k / seg * 2 * PI)) * R) for k in range(seg)], s))
    for i in range(len(rings) - 1):
        A, B = rings[i][0], rings[i + 1][0]
        for k in range(seg): bm.faces.new((A[k], A[(k + 1) % seg], B[(k + 1) % seg], B[k]))
    if cap and not closed: bm.faces.new(rings[0][0][::-1]); bm.faces.new(rings[-1][0])
    return bm


def tube(tok, pts, r, seg=12): add(tok, tube_bm(pts, r, seg))


def spline(ctrl, n=24):
    P = [Vector(p) for p in ctrl]; P = [2 * P[0] - P[1]] + P + [2 * P[-1] - P[-2]]; out = []
    for i in range(1, len(P) - 2):
        for k in range(n):
            t = k / n; a, b, c, d = P[i - 1:i + 3]; out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return out + [P[-2]]


def lathe(tok, prof, x=0, y=0, z=0, seg=48, sx=1, sy=1, auto=35, rot=(0, 0, 0)):
    bm = bmesh.new(); R = []
    for r, h in prof: R.append([bm.verts.new((r * sx * math.cos(k / seg * 2 * PI), r * sy * math.sin(k / seg * 2 * PI), h)) for k in range(seg)] if r > 1e-6 else [bm.verts.new((0, 0, h))])
    for A, B in zip(R, R[1:]):
        for k in range(seg):
            f = [A[k % len(A)], A[(k + 1) % len(A)], B[(k + 1) % len(B)], B[k % len(B)]]; f = list(dict.fromkeys(f))
            if len(f) > 2: bm.faces.new(f)
    add(tok, xf(bm, (x, y, z), rot), auto=auto)


def cyl(tok, r, h, x=0, y=0, z=0, r2=None, b=.003, seg=40, sx=1, sy=1, rot=(0, 0, 0)):
    r2 = r if r2 is None else r2; b = min(b, r * .4, r2 * .4, h * .4)
    lathe(tok, [(0, 0), (r - b, 0), (r - b * .3, b * .3), (r, b), (r2, h - b), (r2 - b * .3, h - b * .3), (r2 - b, h), (0, h)], x, y, z, seg, sx, sy, rot=rot)


def slab(tok, pts, h, x=0, y=0, z=0, r=.006):
    bm = bmesh.new(); f = bm.faces.new([bm.verts.new((p[0], p[1], 0)) for p in pts]); e = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(0, 0, h), verts=[g for g in e['geom'] if isinstance(g, bmesh.types.BMVert)])
    es = [q for q in bm.edges if abs(q.verts[0].co.z - q.verts[1].co.z) < 1e-6]; bmesh.ops.bevel(bm, geom=es, offset=r, segments=3, profile=.5, affect='EDGES'); add(tok, xf(bm, (x, y, z)))


def oval(a, b, n=72, p=2.6): return [(a * math.copysign(abs(math.cos(t)) ** (2 / p), math.cos(t)), b * math.copysign(abs(math.sin(t)) ** (2 / p), math.sin(t))) for t in [i / n * 2 * PI for i in range(n)]]


def grid(tok, nu, nv, f, thick=0, auto=80):
    bm = bmesh.new(); V = [[bm.verts.new(f(i / nu, j / nv)) for j in range(nv + 1)] for i in range(nu + 1)]
    for i in range(nu):
        for j in range(nv): bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1]))
    if thick: # offset along smoothed normals; bmesh solidify explodes where draped corners pinch
        bm.normal_update(); Q = [[bm.verts.new(v.co - (v.normal if v.normal.length > .5 else Vector((0, 0, 1))) * thick) for v in c] for c in V]
        for i in range(nu):
            for j in range(nv): bm.faces.new((Q[i][j], Q[i][j + 1], Q[i + 1][j + 1], Q[i + 1][j]))
        rim = [(i, 0) for i in range(nu)] + [(nu, j) for j in range(nv)] + [(i, nv) for i in range(nu, 0, -1)] + [(0, j) for j in range(nv, 0, -1)]
        for (a, b), (c, d) in zip(rim, rim[1:] + rim[:1]): bm.faces.new((V[a][b], V[c][d], Q[c][d], Q[a][b]))
    add(tok, bm, auto=auto)


def handle(x, y, z, L, vertical=False, tok='BRASS'):
    if vertical: box(tok, .012, .012, L, x, y - .024, z - L / 2, .003); [box(tok, .010, .024, .010, x, y - .012, z + s * (L / 2 - .02) - .005, .001) for s in (-1, 1)]
    else: box(tok, L, .012, .012, x, y - .024, z - .006, .003); [box(tok, .010, .024, .010, x + s * (L / 2 - .02), y - .012, z - .005, .001) for s in (-1, 1)]


def book(x, y, z, w, d, h, tok, rz=0): box(tok, w, d, h, x, y, z, .0015, rot=(0, 0, rz)); box('PAPER', w - .008, d - .006, h - .006, x + .004 * math.cos(rz), y + .004 * math.sin(rz), z + .003, .0005, rot=(0, 0, rz))


def vase(x, y, z, k=1, tok='CERAMIC', stems=0, seed=3):
    lathe(tok, [(0, 0), (.045 * k, 0), (.075 * k, .035 * k), (.088 * k, .085 * k), (.072 * k, .14 * k), (.036 * k, .175 * k), (.034 * k, .19 * k), (.04 * k, .2 * k), (.035 * k, .2 * k), (.03 * k, .185 * k), (.031 * k, .17 * k), (0, .1 * k)], x, y, z, 40, auto=60)
    rd = random.Random(seed)
    for i in range(stems):
        a = i * 2.4 + rd.random(); s = .1 + .16 * rd.random(); h = .32 + .2 * rd.random(); top = Vector((x + math.cos(a) * s, y + math.sin(a) * s, z + .18 * k + h)); P = spline([(x, y, z + .1 * k), (x + math.cos(a) * s * .25, y + math.sin(a) * s * .25, z + .18 * k + h * .5), top], 8); tube('STEM', P, .0022, 5)
        for j in range(14): p = P[4 + (j * 11) // 13]; leaf('GREEN_LIGHT', p, a + j * 2.4, .35 + .5 * rd.random(), .06, .022, 2, 3)


def leaf(tok, p, yaw, pitch, L, W, nu=4, nv=7, bend=.5, cup=.25):
    cy, sy = math.cos(yaw), math.sin(yaw); p = Vector(p)
    def f(u, v):
        s = (u - .5) * 2; w = W * math.sin(PI * min(1, v ** .75 * 1.0)) ** .8 * (.92 if v < 1 else 0); a = pitch - bend * v * 1.4; r = L * v * (1 - .12 * bend * v); X = r * math.cos(a); Z = r * math.sin(a) + abs(s) * w * cup; Y = s * w * .5 * 2
        return p + Vector((X * cy - Y * sy, X * sy + Y * cy, Z))
    grid(tok, nu, nv, f)


# --------------------------------------------------------------------------- seating
def legs(tok, xs, ys, h, r=.014, r2=.02, splay=.03):
    for x in xs:
        for y in ys: tube(tok, [(x + math.copysign(splay, x), y + math.copysign(splay, y), 0), (x, y, h)], [r, r2], 16)


def sofa(W=2.24, D=.94, seats=3, chaise=0):
    ar = .17; leg = .11; seat = .43; H = .80; bk = .24; iw = W - 2 * ar; y0 = D / 2
    box('WOOD_DARK', W - .10, D - .12, .04, 0, 0, leg - .02, .006); legs('BLACK', [-W / 2 + .12, W / 2 - .12], [-D / 2 + .12, D / 2 - .12], leg, .012, .018, .015)
    soft('FABRIC_MAIN', W - .02, D - .03, .17, 0, 0, leg + .01, .035, 14, (0, 0, 0), .002)
    for s in (-1, 1): soft('FABRIC_MAIN', ar, D, .47, s * (W / 2 - ar / 2), 0, leg + .02, .06, 14, (.012, 0, .012), .003, s + 4)
    soft('FABRIC_MAIN', W - 2 * ar + .04, bk, H - leg - .06, 0, y0 - bk / 2, leg + .03, .07, 14, (0, .01, .012), .003, 9)
    sw = iw / seats
    for i in range(seats):
        x = -iw / 2 + sw * (i + .5)
        soft('FABRIC_MAIN', sw - .008, D - bk + .02, .17, x, -bk / 2 - .012, leg + .17, .055, 16, (0, .008, .032), .005, i + 1, seam=.028)
        soft('FABRIC_MAIN', sw - .02, .20, .45, x, y0 - bk - .075, seat + .01, .075, 16, (0, .045, .02), .008, i + 11, rot=(-.20, 0, 0))
    if chaise:
        cw = sw + ar * .55; x = W / 2 - ar - sw / 2; L = chaise
        soft('FABRIC_MAIN', sw - .008, L - D + .30, .17, x, -D / 2 - (L - D) / 2 + .12, leg + .01, .035, 14, (0, 0, 0), .002); soft('FABRIC_MAIN', sw - .008, L - D + .06, .17, x, -D / 2 - (L - D) / 2 + .035, leg + .17, .055, 16, (0, .006, .03), .005, 21, seam=.028)
        legs('BLACK', [x - sw / 2 + .08, x + sw / 2 - .08], [-D / 2 - (L - D) + .1], leg, .012, .018, 0)
    pillow('FABRIC_ACCENT', .50, .50, -iw / 2 + .24, y0 - bk - .25, seat + .02, .19, 31, (-.34, .10, .18)); pillow('FABRIC_LIGHT', .54, .38, iw / 2 - .29, y0 - bk - .25, seat + .02, .17, 33, (-.32, -.06, -.14))
    # throw over the arm
    if not chaise:
        ax = W / 2 - ar / 2; top = leg + .02 + .47 + .02
        def thr(u, v):
            s = (v - .5) * 1.05; w = ar / 2 + .012; y = -.12 + (u - .5) * .42 + .015 * math.sin(v * 9); f = .007 * math.sin(u * 26) + .004 * math.sin(u * 61)
            if abs(s) < w: return Vector((ax + s, y, top + f * .5 + .004 * math.cos(s / w * 1.5)))
            return Vector((ax + math.copysign(w + .006 + f, s), y + .01 * math.sin(s * 9), top - (abs(s) - w)))
        grid('FABRIC_THROW', 60, 40, thr, .006)


def lounge(W=.78, D=.80):
    legs('WOOD_DARK', [-.25, .25], [-.25, .25], .20, .013, .021, .045); n = 40
    def shell(u, v): # wrapped tub back
        a = PI * (-.12 + 1.24 * u); e = math.sin(max(0, min(PI, a))); top = .52 + .26 * max(0, e) ** .7; z = .20 + v * (top - .20); r = 1 + .10 * v; return Vector((math.cos(a) * .325 * r, math.sin(a) * .325 * r + .03 - .02, z))
    bm = bmesh.new(); V = [[bm.verts.new(shell(i / n, j / 10)) for j in range(11)] for i in range(n + 1)]
    for i in range(n):
        for j in range(10): bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=.085); es = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .9]; bmesh.ops.bevel(bm, geom=es, offset=.034, segments=5, profile=.5, affect='EDGES'); add('FABRIC_MAIN', bm, auto=70)
    lathe('FABRIC_MAIN', [(0, .19), (.30, .19), (.335, .215), (.335, .28), (0, .28)], 0, -.01, 0, 48, auto=60)
    lathe('FABRIC_MAIN', [(0, .27), (.27, .27), (.30, .295), (.312, .35), (.30, .405), (.27, .432), (.2, .445), (.1, .452), (0, .454)], 0, -.035, 0, 56, auto=80); pillow('FABRIC_LIGHT', .44, .30, 0, .16, .45, .14, 5, (-.22, 0, 0))


def accent_chair():
    t = 'WOOD'
    for s in (-1, 1):
        tube(t, spline([(s * .34, -.33, 0), (s * .335, -.31, .30), (s * .33, -.29, .555)], 10), .017, 16); tube(t, spline([(s * .33, .36, 0), (s * .33, .28, .32), (s * .33, .33, .62), (s * .33, .38, .80)], 10), .017, 16)
        tube(t, spline([(s * .335, -.34, .56), (s * .34, -.1, .585), (s * .335, .16, .575), (s * .33, .33, .60)], 10), [.021] * 31, 16)
    for y, z in ((-.30, .30), (.30, .28)): tube(t, [(-.33, y, z), (.33, y, z)], .015, 14)
    for z in (.44, .78): tube(t, [(-.33, .29 + (z - .44) * .22, z), (.33, .29 + (z - .44) * .22, z)], .013, 14)
    soft('FABRIC_MAIN', .62, .62, .13, 0, -.02, .30, .05, 16, (0, .008, .03), .005, 2, rot=(.07, 0, 0), seam=.02); soft('FABRIC_MAIN', .60, .14, .46, 0, .265, .42, .06, 16, (0, .035, .012), .006, 3, rot=(-.24, 0, 0))


def dining_chair():
    legs('WOOD', [-.18, .18], [-.18, .18], .44, .010, .017, .035); soft('FABRIC_MAIN', .46, .46, .075, 0, -.02, .425, .034, 14, (0, 0, .014), .002, 1)
    n = 30
    bm = bmesh.new(); V = [[bm.verts.new((math.cos(a) * .232, math.sin(a) * .205 + .005, .50 + j / 8 * (.31 + .03 * math.sin(a)))) for j in range(9)] for a in [PI * (.06 + .88 * i / n) for i in range(n + 1)]]
    for i in range(n):
        for j in range(8): bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1]))
    for c in V:
        for v in c: v.co.y += (v.co.z - .5) * .16
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=.036); es = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .9]; bmesh.ops.bevel(bm, geom=es, offset=.015, segments=4, profile=.5, affect='EDGES'); add('FABRIC_MAIN', bm, auto=70)
    for s in (-1, 1): tube('WOOD', [(s * .16, .17, .44), (s * .15, .215, .62)], .010, 12)


def task_chair():
    for i in range(5):
        a = i * 2 * PI / 5 + PI / 2; c, s = math.cos(a), math.sin(a); tube('METAL', [(0, 0, .085), (c * .13, s * .13, .08), (c * .26, s * .26, .062)], [.022, .018, .013], 12); cyl('BLACK', .026, .022, c * .262 - .011 * -s, s * .262 - .011 * c, .026, rot=(PI / 2, 0, a))
    cyl('METAL', .024, .34, 0, 0, .08); box('BLACK', .22, .24, .03, 0, .01, .41, .01); soft('FABRIC_MAIN', .47, .47, .075, 0, -.02, .435, .034, 14, (0, 0, .012), .002, 1)
    def back(u, v): x = (u - .5) * .44 * (1 - .12 * v ** 2); z = .60 + v * .46; return Vector((x, .235 + .10 * (v - .3) ** 2 - .34 * x * x + .03 * v, z))
    grid('MESH', 20, 20, back, .012); P = [back(.5 + .5 * math.copysign(min(1, abs(math.cos(t)) * 1.25), math.cos(t)), .5 + .5 * math.copysign(min(1, abs(math.sin(t)) * 1.25), math.sin(t))) for t in [i / 64 * 2 * PI for i in range(64)]]; tube('BLACK', P + [P[0]], .012, 10)
    tube('BLACK', spline([(0, .12, .42), (0, .27, .46), (0, .275, .62), (0, .25, .80)], 8), .018, 12)
    for s in (-1, 1): tube('BLACK', spline([(s * .10, .02, .425), (s * .255, .02, .44), (s * .262, .02, .60), (s * .262, -.02, .645)], 8), .011, 10); soft('BLACK', .065, .24, .028, s * .25, -.03, .645, .012, 8, (0, 0, 0), 0)


def bar_stool():
    for sx in (-1, 1):
        for sy in (-1, 1): tube('BLACK', [(sx * .20, sy * .19, 0), (sx * .145, sy * .14, .70)], .0095, 12)
    k = lambda z: (.20 - .055 * z / .7, .19 - .05 * z / .7); a, b = k(.24); tube('BRASS', [(-a, -b, .24), (a, -b, .24), (a, b, .24), (-a, b, .24), (-a, -b, .24)], .008, 10)
    lathe('FABRIC_MAIN', [(0, .695), (.17, .695), (.198, .715), (.203, .745), (.19, .772), (.15, .785), (0, .79)], 0, 0, 0, 48, auto=80); n = 30
    bm = bmesh.new(); V = [[bm.verts.new((math.cos(a) * .205, math.sin(a) * .19 + (j / 6) * .03, .80 + j / 6 * .20)) for j in range(7)] for a in [PI * (.1 + .8 * i / n) for i in range(n + 1)]]
    for i in range(n):
        for j in range(6): bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=.034); es = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .9]; bmesh.ops.bevel(bm, geom=es, offset=.014, segments=4, profile=.5, affect='EDGES'); add('FABRIC_MAIN', bm, auto=70)
    for s in (-1, 1): tube('BLACK', [(s * .15, .13, .70), (s * .15, .172, .86)], .008, 10)


# --------------------------------------------------------------------------- tables
def coffee_table():
    cyl('WOOD', .57, .035, 0, 0, .315, b=.008, seg=96); lathe('WOOD', [(0, 0), (.23, 0), (.235, .006), (.235, .315), (0, .315)], 0, 0, 0, 80)
    for i in range(40): a = i / 40 * 2 * PI; tube('WOOD', [(math.cos(a) * .236, math.sin(a) * .236, .004), (math.cos(a) * .236, math.sin(a) * .236, .314)], .0125, 8)
    book(.22, -.16, .35, .30, .22, .032, 'BOOK_A', .25); book(.225, -.155, .382, .25, .19, .026, 'BOOK_B', .12); lathe('BRASS', [(0, 0), (.03, 0), (.045, .012), (.05, .03), (.046, .03), (.04, .012), (0, .008)], .21, -.15, .408, 32)
    lathe('CERAMIC', [(0, 0), (.06, 0), (.12, .035), (.145, .06), (.14, .06), (.11, .035), (0, .012)], -.23, -.17, .35, 48); vase(-.08, .22, .35, .9, 'CERAMIC_DARK', 0)


def dining_table(W=1.8, D=.95):
    slab('WOOD', oval(W / 2, D / 2, 96, 5), .034, z=.706, r=.012)
    for s in (-1, 1):
        for q in (-1, 1): box('WOOD', .05, .30, .70, s * (W / 2 - .36), q * .12, .0, .012, 3, rot=(q * .22, 0, 0))
        box('WOOD', .07, .56, .04, s * (W / 2 - .36), 0, .665, .008)
    box('WOOD', W - .80, .06, .06, 0, 0, .30, .008); vase(0, 0, .74, .001) if 0 else None
    lathe('CERAMIC', [(0, 0), (.07, 0), (.15, .05), (.175, .085), (.168, .085), (.14, .05), (0, .014)], .0, 0, .74, 48)


def round_dining():
    cyl('MARBLE', .65, .028, 0, 0, .692, b=.008, seg=96); lathe('WOOD_DARK', [(0, 0), (.30, 0), (.305, .012), (.29, .03), (.18, .12), (.115, .28), (.105, .42), (.14, .58), (.26, .68), (.28, .692), (0, .692)], 0, 0, 0, 72, auto=50)


def side_table():
    cyl('MARBLE', .25, .022, 0, 0, .53, b=.005, seg=72); cyl('BRASS', .0125, .52, 0, 0, .012); cyl('BRASS', .16, .012, 0, 0, 0, b=.003, seg=64); lathe('BRASS', [(0, .505), (.03, .505), (.09, .528), (0, .53)], seg=40)


def desk(W=1.1, D=.55):
    box('WOOD', W, D, .026, 0, 0, .707, .005); box('WOOD', W - .06, D - .06, .085, 0, .01, .622, .004); legs('BLACK', [-W / 2 + .05, W / 2 - .05], [-D / 2 + .05, D / 2 - .05], .622, .011, .015, .006)
    for s in (-1, 1): box('WOOD', W / 2 - .045, .016, .078, s * (W / 4 - .01), -D / 2 + .032, .6255, .002); cyl('BRASS', .010, .018, s * (W / 4 - .01), -D / 2 + .026, .664, rot=(PI / 2, 0, 0))


def nightstand():
    W, D, H = .50, .42, .52
    box('WOOD', W, D, .022, 0, 0, H - .022, .004); box('WOOD', W, D, .02, 0, 0, .12, .004); [box('WOOD', .02, D, H - .16, s * (W / 2 - .01), 0, .14, .003) for s in (-1, 1)]; box('WOOD', W - .04, .012, H - .16, 0, D / 2 - .008, .14, .001)
    for i in range(2): z = .144 + i * .178; box('WOOD', W - .046, .018, .172, 0, -D / 2 + .012, z, .002); handle(0, -D / 2 + .003, z + .115, .13)
    box('WOOD', W - .05, D - .04, .01, 0, .01, .315, 0); legs('BRASS', [-W / 2 + .05, W / 2 - .05], [-D / 2 + .05, D / 2 - .05], .12, .008, .012, .006)


def console(W=1.0, D=.36):
    box('WOOD', W, D, .03, 0, 0, .75, .006); box('WOOD', W - .04, D - .03, .10, 0, .005, .65, .004); box('WOOD', W - .10, D - .06, .018, 0, 0, .16, .003)
    for s in (-1, 1):
        for q in (-1, 1): box('BLACK', .022, .022, .65, s * (W / 2 - .03), q * (D / 2 - .03), 0, .002)
        box('WOOD', W / 2 - .03, .014, .09, s * (W / 4 - .005), -D / 2 + .014, .655, .002); cyl('BRASS', .009, .016, s * (W / 4), -D / 2 + .008, .70, rot=(PI / 2, 0, 0))
    book(-.3, 0, .178, .28, .21, .03, 'BOOK_A', .1); book(-.3, 0, .208, .25, .19, .028, 'BOOK_B', -.05); lathe('CERAMIC', [(0, 0), (.08, 0), (.13, .08), (.12, .19), (.07, .24), (.065, .24), (.11, .18), (0, .02)], .25, 0, .178, 48)


def media(W, tv):
    D = .42; H = .40; z0 = .12
    box('WOOD', W, D, .022, 0, 0, z0 + H, .004); box('WOOD', W, D, .02, 0, 0, z0, .004); [box('WOOD', .022, D, H, s * (W / 2 - .011), 0, z0 + .01, .003) for s in (-1, 1)]; box('BLACK', W - .05, .30, H - .03, 0, .04, z0 + .02, 0)
    n = int((W - .05) / .028); wd = (W - .05) / n # reeded sliding fronts
    for i in range(n): cyl('WOOD', wd * .5, H - .03, -W / 2 + .025 + wd * (i + .5), -D / 2 + .022, z0 + .023, b=.001, seg=12)
    legs('BRASS', [-W / 2 + .16, W / 2 - .16], [-D / 2 + .08, D / 2 - .08], z0, .009, .014, .02); t = z0 + H + .022
    if tv:
        sw = min(W * .72, 1.45); sh = sw * .5625; box('BLACK', sw, .028, sh, 0, .06, t + .07, .004); box('SCREEN', sw - .014, .003, sh - .014, 0, .0445, t + .077, 0); box('BLACK', .34, .20, .012, 0, .05, t, .004); box('BLACK', .06, .03, .09, 0, .07, t + .01, .003)
    else: vase(-W / 2 + .28, .02, t, .8, 'CERAMIC', 0); book(W / 2 - .34, 0, t, .27, .2, .03, 'BOOK_A', .1)


# --------------------------------------------------------------------------- beds
def bed(W, L=2.08, tall=1.12):
    m = W - .10; ML = L - .12; y0 = L / 2; top = .56
    soft('FABRIC_MAIN', W, L - .06, .24, 0, -.03, .09, .035, 14, (0, 0, 0), .002); legs('BLACK', [-W / 2 + .14, W / 2 - .14], [-L / 2 + .18, L / 2 - .18], .10, .018, .022, 0)
    n = max(5, round(W / .27)); pw = (W + .04) / n # channel-tufted headboard
    for i in range(n): soft('FABRIC_MAIN', pw - .003, .10, tall - .10, -(W + .04) / 2 + pw * (i + .5), y0 - .05, .10, .042, 10, (0, .012, .008), .002, i)
    soft('SHEET', m, ML, .24, 0, -.06, .31, .07, 14, (0, 0, .01), .002, 2)
    drop = .26; hw = m / 2 + .012; yf = -.06 - ML / 2 - .012; yb = .44 if L > 1.9 else .4
    def duv(u, v, lift=0, y1=yb, dr=drop, seed=0):
        s = (u - .5) * 2 * (hw + dr); t = y1 - v * (y1 - yf + dr * .92); ax = max(0, abs(s) - hw); ay = max(0, yf - t); x = math.copysign(min(abs(s), hw), s); y = max(t, yf); q = 1 - math.exp(-ax * 30); q2 = 1 - math.exp(-ay * 30)
        fold = .010 * math.sin(t * 13 + 2 * noise.noise(Vector((t * 3, 1, seed)))) + .009 * math.sin(t * 31); fold2 = .010 * math.sin(s * 12 + 1.5 * noise.noise(Vector((s * 3, 4, seed)))) + .008 * math.sin(s * 29)
        x += math.copysign(.02 * q + fold * min(1, ax * 7), s) if ax else 0; y -= (.02 * q2 + fold2 * min(1, ay * 7)) if ay else 0; e = min(1, (hw - abs(x)) * 9 if not ax else 0, (y - yf) * 9 if not ay else 0); e = max(0, e)
        z = top + .03 + lift - .035 * (1 - e) ** 2 - max(ax, ay) + e * (.024 * noise.noise(Vector((x * 2.6, t * 2.6, seed))) + .012 * noise.noise(Vector((x * 6, t * 6, seed + 3))) + .010 * abs(noise.noise(Vector((x * 4 + t * 3, t * 9, seed)))))
        return Vector((x, y, z))
    grid('DUVET', 110, 110, duv, .03)
    def turn(u, v): p = duv(u, v * .16, .036); p.z += .02 * math.sin(min(1, v * 1.0) * PI); return p
    grid('SHEET', 100, 14, turn, .022)
    def throw(u, v): p = duv(u, .66 + v * .22, .040, seed=0); p.z += .004 * math.sin(u * 90); return p
    grid('FABRIC_ACCENT', 110, 26, throw, .010)
    k = 2 if W > 1.3 else 1; w = m / k
    for i in range(k):
        x = -m / 2 + w * (i + .5)
        pillow('SHEET', min(.80, w - .04), .52, x, y0 - .25, top + .01, .24, i + 3, (-.40, 0, 0)); pillow('FABRIC_LIGHT', min(.70, w - .12), .46, x + .01, y0 - .44, top + .015, .22, i + 7, (-.50, 0, .03 - .06 * i))
    pillow('FABRIC_ACCENT', .56, .32, 0, y0 - .63, top + .03, .17, 17, (-.58, 0, .02))


# --------------------------------------------------------------------------- storage, kitchen
def wardrobe(W=1.86, D=.62, H=2.25):
    n = max(2, round(W / .47)); box('CABINET', W, D - .025, H - .08, 0, .012, .08, .003); box('BLACK', W - .04, D - .10, .08, 0, .03, 0, 0); dw = W / n
    for i in range(n):
        x = -W / 2 + dw * (i + .5); y = -D / 2 + .010; box('CABINET', dw - .004, .020, H - .086, x, y, .083, .002); s = 1 if i % 2 == 0 else -1; handle(x + s * (dw / 2 - .04), y - .010, 1.08, .42, True)
        # shaker frame
        for zz, hh in ((.083, .07), (H - .073, .07)): box('CABINET', dw - .004, .008, hh, x, y - .013, zz, .0015)
        for q in (-1, 1): box('CABINET', .07, .008, H - .226, x + q * (dw / 2 - .037), y - .013, .153, .0015)


def fronts(W, D, H0, H1, n, drawers=()):
    dw = W / n
    for i in range(n):
        x = -W / 2 + dw * (i + .5); y = -D / 2 + .010
        if i in drawers:
            h = (H1 - H0); z = H0
            for f in (.42, .33, .25): box('CABINET', dw - .004, .02, h * f - .004, x, y, z + .002, .002); handle(x, y - .010, z + h * f - .035, min(.32, dw * .6)); z += h * f
        else: box('CABINET', dw - .004, .02, H1 - H0 - .004, x, y, H0 + .002, .002); handle(x, y - .010, H1 - .035, min(.32, dw * .6))


def counter(W, D=.62, sink=True, hob=True):
    box('CABINET', W, D - .04, .76, 0, .02, .10, .002); box('BLACK', W - .02, D - .12, .10, 0, .04, 0, 0); n = max(2, round(W / .6)); fronts(W, D - .02, .10, .855, n, {n - 1}); T = .87; o = .02
    if sink: # top cut around an undermount bowl
        cx, bw, bd = -W / 4, .50, .38; L = -W / 2 - o; R = W / 2 + o; a, b = cx - bw / 2, cx + bw / 2; f, k = -D / 2 - .01, D / 2
        box('STONE', a - L, k - f, .03, (a + L) / 2, (f + k) / 2, T, .003); box('STONE', R - b, k - f, .03, (b + R) / 2, (f + k) / 2, T, .003); box('STONE', bw + .004, -.17 - f, .03, cx, (f - .17) / 2, T, .003); box('STONE', bw + .004, k - .21, .03, cx, (k + .21) / 2, T, .003)
        for x, y, w, d in ((a, .02, .006, bd), (b, .02, .006, bd), (cx, -.17, bw, .006), (cx, .21, bw, .006)): box('METAL', w, d, .19, x, y, T - .185, 0)
        box('METAL', bw, bd, .006, cx, .02, T - .19, 0); cyl('BLACK', .022, .004, cx, .05, T - .184)
        cyl('BRASS', .023, .02, cx, .255, T + .03); tube('BRASS', spline([(cx, .255, T + .04), (cx, .255, T + .30), (cx, .20, T + .385), (cx, .11, T + .37), (cx, .08, T + .28)], 10), .0115, 14); tube('BRASS', [(cx + .02, .255, T + .075), (cx + .085, .255, T + .10)], .006, 10)
    else: box('STONE', W + 2 * o, D + .01, .03, 0, -.005, T, .003)
    if hob:
        x = W / 4; box('GLASS_BLACK', .58, .50, .007, x, 0, T + .03, .002)
        for dx, dy, r in ((-.15, .11, .09), (.15, .11, .075), (-.15, -.12, .075), (.15, -.12, .10)): lathe('METAL', [(r, 0), (r + .002, .0006), (r + .004, 0)], x + dx, dy, T + .0372, 48)
    box('STONE', W + 2 * o, .015, .06, 0, D / 2 - .0075, T + .03, .002) if 0 else None


def island():
    W, D = 1.88, .98; box('CABINET', W - .10, .60, .78, 0, .16, .10, .002); box('BLACK', W - .14, .52, .10, 0, .16, 0, 0)
    n = 46; wd = (W - .10) / n
    for i in range(n): cyl('WOOD', wd * .5, .76, -W / 2 + .05 + wd * (i + .5), -.142, .105, b=.001, seg=10)
    for s in (-1, 1): box('MARBLE', .04, D, .90, s * (W / 2 - .02), 0, 0, .003)
    box('MARBLE', W, D, .04, 0, 0, .895, .004)
    for i in range(3): x = -.59 + i * .59; box('CABINET', .586, .02, .76, x, .47, .102, .002); box('BRASS', .30, .012, .012, x, .494, .82, .003)
    lathe('CERAMIC', [(0, 0), (.08, 0), (.16, .05), (.185, .09), (.178, .09), (.15, .05), (0, .014)], .45, .05, .935, 48); [lathe('FRUIT', [(0, 0), (.02, .002), (.034, .018), (.038, .038), (.03, .06), (.012, .068), (0, .064)], .45 + .055 * math.cos(a), .05 + .055 * math.sin(a), .955, 20, auto=80) for a in (0, 1.6, 3.1, 4.7)]


def fridge():
    W, D, H = .72, .70, 1.84; box('METAL', W, D - .06, H - .03, 0, .03, .03, .006); box('BLACK', W - .06, D - .12, .03, 0, .04, 0, 0)
    for x in (-1, 1): box('METAL', W / 2 - .003, .055, 1.12, x * W / 4, -D / 2 + .028, .70, .008, 3); box('METAL', .018, .022, .74, x * .035, -D / 2 - .035, .88, .006, 3); [box('METAL', .014, .035, .018, x * .035, -D / 2 - .012, z, .002) for z in (.92, 1.56)]
    box('METAL', W - .003, .055, .655, 0, -D / 2 + .028, .035, .008, 3); box('METAL', .56, .022, .018, 0, -D / 2 - .035, .60, .006, 3); [box('METAL', .018, .035, .014, s * .24, -D / 2 - .012, .602, .002) for s in (-1, 1)]


# --------------------------------------------------------------------------- bathroom
def basin(x, y, z, a=.26, b=.19): lathe('CERAMIC', [(0, .0), (.5, 0), (.8, .02), (.96, .07), (1, .125), (.985, .13), (.95, .12), (.88, .07), (.6, .028), (0, .02)], x, y, z, 72, a, b, auto=60); cyl('METAL', .02, .004, x, y, z + .022)


def vanity():
    W, D = 1.2, .50; box('WOOD', W, D - .02, .40, 0, .06, .38, .003); y = -D / 2 + .06
    for i, s in enumerate((-1, 1)): [box('WOOD', W / 2 - .004, .018, .194, s * W / 4, y, .383 + k * .199, .002) or handle(s * W / 4, y - .009, .383 + k * .199 + .165, .22) for k in range(2)]
    box('STONE', W + .02, D + .02, .025, 0, .05, .78, .003); basin(0, .03, .805); cyl('BRASS', .02, .16, .0, .25, .805); tube('BRASS', [(0, .25, .955), (0, .12, .945)], .011, 12); tube('BRASS', [(0, .25, .965), (0, .25, 1.0)], .007, 10)
    lathe('MIRROR', [(0, 0), (.36, 0)], 0, .285, 1.36, 96, rot=(PI / 2, 0, 0)); lathe('BRASS', [(.36, -.012), (.372, -.012), (.372, .012), (.36, .012), (.36, -.012)], 0, .285, 1.36, 96, rot=(PI / 2, 0, 0)); lathe('BLACK', [(0, 0), (.355, 0)], 0, .297, 1.36, 60, rot=(PI / 2, 0, 0))
    for s in (-1, 1): cyl('EMISSIVE', .035, .16, s * .49, .22, 1.32, b=.012); cyl('BRASS', .037, .018, s * .49, .22, 1.305); tube('BRASS', [(s * .49, .22, 1.31), (s * .49, .295, 1.31)], .008, 10)
    cyl('CERAMIC', .032, .13, .42, .10, .805); cyl('BRASS', .012, .035, .42, .10, .935); soft('TOWEL', .24, .16, .05, -.42, .06, .805, .022, 10, (0, 0, .006), .002); soft('TOWEL', .24, .16, .05, -.42, .06, .853, .022, 10, (0, 0, .006), .002, 4)


def wc():
    lathe('CERAMIC', [(0, 0), (.115, 0), (.125, .01), (.13, .12), (.165, .26), (.185, .36), (.19, .392), (.18, .40), (.15, .40), (.125, .33), (.07, .22), (0, .20)], 0, -.06, 0, 72, 1, 1.38, auto=50); lathe('CERAMIC', [(.105, 0), (.19, 0), (.196, .008), (.19, .018), (.12, .018), (.105, .008), (.105, 0)], 0, -.06, .402, 72, 1, 1.36, auto=60)
    lathe('CERAMIC', [(0, 0), (.19, 0), (.196, .008), (.188, .018), (0, .022)], 0, -.06, .421, 72, 1, 1.36, auto=60); soft('CERAMIC', .38, .17, .40, 0, .265, .39, .03, 12, (0, 0, 0), 0); soft('CERAMIC', .40, .185, .032, 0, .263, .79, .014, 10, (0, 0, 0), 0); box('CERAMIC', .24, .24, .39, 0, .22, 0, .04, 5); cyl('METAL', .022, .006, 0, .263, .822)


def shower():
    W = .90; box('CERAMIC', W, W, .045, 0, 0, 0, .008, 3); cyl('METAL', .04, .003, 0, 0, .045)
    box('GLASS', W - .02, .008, 1.94, 0, -W / 2 + .015, .046, .001); box('GLASS', .008, W - .02, 1.94, -W / 2 + .015, 0, .046, .001)
    for a, b, c, d in ((W, .022, 0, -W / 2 + .015), (.022, W, -W / 2 + .015, 0)): box('BLACK', a, b, .02, c, d, 1.98, .002); box('BLACK', a, b, .012, c, d, .043, .002)
    box('BLACK', .022, .022, 1.95, -W / 2 + .015, -W / 2 + .015, .045, .002); box('BRASS', .014, .03, .36, .12, -W / 2 - .02, .92, .004)
    tube('BRASS', spline([(.1, .43, 1.05), (.1, .43, 1.9), (.1, .36, 1.965), (.1, .12, 1.965), (.1, .1, 1.94)], 8), .010, 12); cyl('BRASS', .11, .012, .1, .1, 1.925, seg=56); box('BRASS', .22, .035, .04, .1, .43, 1.04, .008)


def tub():
    lathe('CERAMIC', [(0, .02), (.62, .0), (.70, .02), (.78, .14), (.86, .34), (.955, .52), (1, .565), (.99, .58), (.95, .575), (.88, .50), (.80, .32), (.70, .16), (.5, .12), (0, .115)], 0, 0, 0, 96, .84, .39, auto=60)
    cyl('METAL', .025, .004, -.25, 0, .118); x = .55; cyl('BRASS', .06, .01, x, .36, 0); tube('BRASS', spline([(x, .36, 0), (x, .36, .78), (x, .30, .88), (x, .18, .86), (x, .16, .80)], 10), .013, 14)


# --------------------------------------------------------------------------- plants, lights
def pot(r, h, tok='CERAMIC'): lathe(tok, [(0, 0), (r * .72, 0), (r * .78, .01), (r, h - .015), (r, h), (r - .014, h), (r - .02, h - .05), (0, h - .05)], seg=64, auto=50); lathe('SOIL', [(0, h - .035), (r - .02, h - .042)], seg=32)


def plant_fig():
    pot(.17, .32); rd = random.Random(4)
    for k in range(3):
        a = k * 2.1 + .3; top = (math.cos(a) * .11, math.sin(a) * .11, 1.02 + .22 * k); P = spline([(math.cos(a) * .03, math.sin(a) * .03, .28), (math.cos(a) * .04, math.sin(a) * .06, .7), top], 24); tube('STEM', P, [.012 - .007 * i / len(P) for i in range(len(P))], 8); n = 20 + 3 * k
        for i in range(n): p = P[int((.30 + .70 * i / n) * (len(P) - 1))]; t = i / n; leaf('GREEN', p, i * 2.4 + a, .25 + .85 * t, .16 + .10 * math.sin(PI * min(1, t + .2)), .062 + .03 * rd.random(), 4, 7, .55, .22)


def plant_palm():
    pot(.16, .28, 'BASKET'); rd = random.Random(8)
    for k in range(17):
        a = k * 2.4; r = .20 + .14 * rd.random(); h = .72 + .58 * rd.random(); P = spline([(math.cos(a) * .03, math.sin(a) * .03, .24), (math.cos(a) * r * .35, math.sin(a) * r * .35, .24 + h * .62), (math.cos(a) * r * 1.05, math.sin(a) * r * 1.05, .24 + h), (math.cos(a) * r * 1.5, math.sin(a) * r * 1.5, .20 + h * .86)], 12); tube('STEM', P, [.006 - .0045 * i / len(P) for i in range(len(P))], 6)
        for i in range(13, len(P) - 1):
            t = (i - 13) / (len(P) - 14)
            for s in (-1, 1): leaf('GREEN', P[i], a + s * (1.15 - .5 * t), .30 - .7 * t, .21 * (1 - .5 * t), .015, 2, 5, .6, .3)


def plant_snake():
    pot(.15, .26); rd = random.Random(2)
    for k in range(20):
        a = k * 2.4; r = .02 + .085 * (k / 20) ** .6; h = (.55 + .38 * rd.random()) * (1 - .3 * k / 20); lean = .05 + .10 * k / 20; tw = rd.random() * 1.2; x0, y0 = math.cos(a) * r, math.sin(a) * r; w = .030 + .012 * rd.random()
        def f(u, v): b = a + PI / 2 + tw * v; s = (u - .5) * 2 * w * (.55 + .9 * v - 1.35 * v ** 3 if v < .98 else .05); return Vector((x0 + math.cos(a) * lean * v * v * 2 + math.cos(b) * s, y0 + math.sin(a) * lean * v * v * 2 + math.sin(b) * s, .21 + h * v + abs(u - .5) * .02))
        grid('GREEN', 4, 14, f, .004)


def shade(z, r1, r2, h, x=0, y=0): lathe('FABRIC_SHADE', [(r1, 0), (r2, h), (r2 - .003, h), (r1 - .003, 0), (r1, 0)], x, y, z, 64); lathe('EMISSIVE', [(0, 0), (.022, .008), (.032, .035), (.02, .065), (0, .075)], x, y, z + h * .35, 24, auto=80)


def lamp_arc():
    cyl('MARBLE', .15, .06, -.40, 0, 0, b=.006, seg=64); P = spline([(-.40, 0, .05), (-.40, 0, 1.0), (-.30, 0, 1.55), (.02, 0, 1.80), (.30, 0, 1.66)], 14); tube('BRASS', P, .010, 14)
    lathe('BRASS', [(0, .125), (.03, .125), (.10, .10), (.155, .05), (.17, 0), (.167, 0), (.15, .048), (.095, .095), (0, .115)], .30, 0, 1.53, 64, auto=60); lathe('EMISSIVE', [(0, 0), (.03, .01), (.045, .045), (.03, .08), (0, .09)], .30, 0, 1.545, 24, auto=80)


def lamp_floor(): cyl('BLACK', .14, .014, 0, 0, 0, b=.004, seg=64); cyl('BRASS', .009, 1.42, 0, 0, .01); shade(1.33, .21, .155, .28)
def lamp_table(): lathe('CERAMIC', [(0, 0), (.055, 0), (.085, .03), (.10, .09), (.085, .16), (.035, .21), (.018, .235), (0, .235)], seg=56, auto=70); cyl('BRASS', .008, .09, 0, 0, .23); shade(.285, .165, .115, .20)
def pendant(): cyl('BRASS', .05, .02, 0, 0, .955); cyl('BLACK', .003, .72, 0, 0, .24); lathe('METAL_DARK', [(0, .245), (.03, .245), (.035, .22), (.10, .185), (.20, .11), (.262, .015), (.265, 0), (.261, 0), (.195, .105), (.095, .178), (0, .20)], seg=80, auto=60); lathe('EMISSIVE', [(0, 0), (.035, .01), (.05, .05), (.03, .09), (0, .10)], 0, 0, .05, 24, auto=80)


ASSETS = {
    'sofa': lambda: sofa(), 'sectional_sofa': lambda: sofa(2.85, .94, 3, 1.52), 'chair': lounge, 'accent_chair': accent_chair, 'bar_stool': bar_stool, 'dining_chair': dining_chair, 'task_chair': task_chair,
    'coffee_table': coffee_table, 'dining_table': dining_table, 'round_dining_table': round_dining, 'side_table': side_table, 'desk': desk, 'bed': lambda: bed(1.94), 'king_bed': lambda: bed(1.94), 'bed_queen': lambda: bed(1.66), 'bed_single': lambda: bed(1.0),
    'wardrobe': wardrobe, 'wardrobe_2door': lambda: wardrobe(1.0, .62, 2.1), 'nightstand': nightstand, 'console': console, 'tv_unit': lambda: media(2.05, True), 'media_console': lambda: media(1.8, False),
    'kitchen_counter': lambda: counter(1.86), 'kitchen_counter_short': lambda: counter(1.26, sink=False, hob=False), 'kitchen_island': island, 'fridge': fridge, 'vanity': vanity, 'wc': wc, 'shower': shower, 'freestanding_tub': tub,
    'plant': plant_fig, 'plant_palm': plant_palm, 'plant_snake': plant_snake, 'lamp': lamp_arc, 'floor_lamp': lamp_floor, 'table_lamp': lamp_table, 'pendant_light': pendant,
}


def uv_metres(me):
    n = len(me.loops); uv = me.uv_layers.new(name='UVMap') if not me.uv_layers else me.uv_layers[0]; out = np.zeros(n * 2, np.float32)
    co = np.zeros(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3); a = me.attributes.get('origin_c')
    for p in me.polygons:
        N = p.normal; ax, ay, az = abs(N.x), abs(N.y), abs(N.z)
        for li in p.loop_indices:
            x, y, z = co[me.loops[li].vertex_index]; u, v = (x, y) if az >= ax and az >= ay else ((y, z) if ax >= ay else (x, z)); out[li * 2] = u; out[li * 2 + 1] = v
    uv.data.foreach_set('uv', out)


def grain_uv(me): # turn wood grain along the longest side of each part
    c = np.zeros(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', c); c = c.reshape(-1, 3); e = c.max(0) - c.min(0); L = int(np.argmax(e)); seed = float((c.min(0) * [3.1, 5.7, 7.3]).sum()) % 1
    uv = me.uv_layers[0]; d = np.zeros(len(me.loops) * 2, np.float32)
    for p in me.polygons:
        N = p.normal; A = [abs(N.x), abs(N.y), abs(N.z)]; k = int(np.argmax(A)); o = [i for i in range(3) if i != k]; ua = L if L in o else o[0]; va = [i for i in o if i != ua][0]
        for li in p.loop_indices: q = c[me.loops[li].vertex_index]; d[li * 2] = q[ua] + seed * 3; d[li * 2 + 1] = q[va] + seed * 7
    uv.data.foreach_set('uv', d)


def thin(me, ratio):
    """Lighter copy of one part. Parts are thinned one at a time and keep at least 420 triangles: thinned
    together, a cushion lying against a sofa lost so many that it looked torn."""
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.triangulate(bm, faces=bm.faces); bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5); bm.to_mesh(me); bm.free(); n = len(me.polygons)
    if n <= 420: return me
    ob = bpy.data.objects.new('thin', me); bpy.context.scene.collection.objects.link(ob); d = ob.modifiers.new('d', 'DECIMATE'); d.ratio = max(ratio, 420 / n); bpy.context.view_layer.objects.active = ob; ob.select_set(True); bpy.ops.object.modifier_apply(modifier='d'); out = ob.data.copy(); bpy.data.objects.remove(ob); return out


def build(name, out, ratio=1.0, suffix=''):
    bpy.ops.wm.read_factory_settings(use_empty=True); PARTS.clear(); random.seed(1); ASSETS[name](); objs = []; tris = 0
    for tok, ms in PARTS.items():
        if ratio < 1: ms = [thin(m, ratio) for m in ms]
        for m in ms: uv_metres(m); grain_uv(m) if tok.startswith(('WOOD', 'CABINET')) else None
        bm = bmesh.new(); [bm.from_mesh(m) for m in ms]; bmesh.ops.triangulate(bm, faces=bm.faces); me = bpy.data.meshes.new(tok); bm.to_mesh(me); bm.free(); mat = bpy.data.materials.new(tok); mat.use_nodes = True; me.materials.append(mat); ob = bpy.data.objects.new(tok, me); bpy.context.scene.collection.objects.link(ob); objs.append(ob)
        tris += len(ob.data.polygons)
    P = np.concatenate([np.array([tuple(v.co) for v in o.data.vertices]) for o in objs]); lo, hi = P.min(0), P.max(0); off = Vector((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
    for o in objs: o.data.transform(Matrix.Translation(off))
    f = os.path.join(out, name + suffix + '.glb'); bpy.ops.export_scene.gltf(filepath=f, export_format='GLB', export_yup=True, export_apply=True, export_materials='EXPORT', export_normals=True, export_texcoords=True, export_meshopt_compression_enable=False) if False else bpy.ops.export_scene.gltf(filepath=f, export_format='GLB', export_yup=True, export_materials='EXPORT')
    e = hi - lo; return {'width': round(float(e[0]), 4), 'depth': round(float(e[1]), 4), 'height': round(float(e[2]), 4), 'triangles': tris, 'bytes': os.path.getsize(f)}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--only'); ap.add_argument('--lods', action='store_true', help='rebuild only the lighter copies'); a = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    os.makedirs(a.out, exist_ok=True); mf = os.path.join(a.out, 'pack.json'); pack = json.load(open(mf)) if os.path.exists(mf) else {}
    for n in (a.only.split(',') if a.only else ASSETS):
        hi = pack[n] if a.lods else build(n, a.out); hi['lods'] = {}
        for s, target in (('_medium', 14000), ('_low', 4500)): r = min(1, target / hi['triangles']); l = build(n, a.out, r, s); hi['lods'][s[1:]] = {'triangles': l['triangles'], 'bytes': l['bytes']}
        pack[n] = hi; print('ASSET', n, hi['width'], hi['depth'], hi['height'], hi['triangles'], hi['bytes'] // 1024, 'KB', flush=True)
    json.dump(pack, open(mf, 'w'), indent=1)
