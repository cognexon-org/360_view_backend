"""Turn the canonical model into watertight, detailed architecture.

Pure Python + Shapely, no Blender, so it can be unit-tested. Output is a list of prisms and boxes in
render space: X right, Y = -canonical Z, Z up (metres). That mapping is a rotation, never a mirror, so
left stays left. Swapping the two floor axes instead (as the first renderer did) mirrors the flat.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import atan2, cos, hypot, pi, sin
from typing import Any

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

Vec = tuple[float, float]
SOFT_ROOMS = ('living', 'bed', 'master', 'lounge', 'dining', 'study', 'guest')
WET_ROOMS = ('bath', 'toilet', 'wc', 'powder', 'utility', 'shower')


def to_render(p) -> Vec: return float(p[0]), -float(p[1])


@dataclass
class Opening:
    kind: str; wall: str; room: str; a: Vec; b: Vec; bottom: float; top: float
    inward: Vec; exterior: bool = True; swing: str = ''; rooms: set[str] = field(default_factory=set); id: str = ''
    @property
    def centre(self) -> Vec: return (self.a[0] + self.b[0]) / 2, (self.a[1] + self.b[1]) / 2
    @property
    def width(self) -> float: return hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])


@dataclass
class Room:
    id: str; name: str; kind: str; poly: Polygon; pts: list[Vec]; height: float; raw: dict[str, Any]; inner: Polygon | None = None
    base: float = 0.0
    @property
    def wet(self) -> bool: return any(k in self.kind for k in WET_ROOMS)
    @property
    def soft(self) -> bool: return any(k in self.kind for k in SOFT_ROOMS)


def parse_rooms(model: dict[str, Any], only: set[str] | None = None) -> list[Room]:
    elevation = {str(f.get('id')): float(f.get('elevationM') or 0) for f in model.get('floors') or [] if isinstance(f, dict)}
    rooms = []
    for raw in model.get('rooms') or []:
        if only and str(raw.get('id')) not in only: continue
        pts = [to_render(p) for p in raw.get('floorPolygon') or []]
        if len(pts) > 1 and hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6: pts.pop()
        if len(pts) < 3: raise ValueError(f"Room {raw.get('name') or raw.get('id')} has no floor outline")
        poly = Polygon(pts)
        if not poly.is_valid or poly.area < .05: raise ValueError(f"Room {raw.get('name') or raw.get('id')} has an invalid floor outline")
        if poly.exterior.is_ccw is False: pts = pts[::-1]; poly = Polygon(pts)
        rooms.append(Room(str(raw['id']), str(raw.get('name') or raw['id']), f"{raw.get('roomType') or ''} {raw.get('name') or ''}".lower(), poly, pts, float(raw.get('heightM') or 2.8), raw, base=elevation.get(str(raw.get('floorId')), 0.0)))
    if not rooms: raise ValueError('The model has no rooms to render')
    return rooms


def _offset(pts: list[Vec], d: list[float]) -> list[Vec]:
    """Mitred inward offset of a CCW ring with a distance per edge (edge i joins point i to i+1)."""
    n = len(pts); lines = []
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]; L = hypot(x2 - x1, y2 - y1) or 1e-9; nx, ny = -(y2 - y1) / L, (x2 - x1) / L
        lines.append(((x1 + nx * d[i], y1 + ny * d[i]), ((x2 - x1) / L, (y2 - y1) / L)))
    out = []
    for i in range(n):
        (p, u), (q, v) = lines[i - 1], lines[i]; den = u[0] * v[1] - u[1] * v[0]
        if abs(den) < 1e-4: out.append(q); continue
        t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den; out.append((p[0] + u[0] * t, p[1] + u[1] * t))
    return out


def _match_wall(room: Room, i: int) -> dict[str, Any] | None:
    a, b = room.pts[i], room.pts[(i + 1) % len(room.pts)]; best = None
    for w in room.raw.get('walls') or []:
        if not w.get('start') or not w.get('end'): continue
        s, e = to_render(w['start']), to_render(w['end']); near = lambda p, q: hypot(p[0] - q[0], p[1] - q[1])
        for f, (p, q) in ((False, (s, e)), (True, (e, s))):
            c = near(a, p) + near(b, q)
            if best is None or c < best[0]: best = (c, w, f)
    return {'wall': best[1], 'flip': best[2]} if best and best[0] < .3 else None


def build(model: dict[str, Any], only: set[str] | None = None) -> dict[str, Any]:
    """Returns rooms, openings and `parts` (prisms) ready for the renderer."""
    rooms = parse_rooms(model, only); parts: list[dict[str, Any]] = []; edges = []
    for r in rooms:
        info = [_match_wall(r, i) for i in range(len(r.pts))]
        half = [max(.03, min(.4, float((m['wall'].get('thicknessM') if m else 0) or .12))) / 2 for m in info]
        r.inner = Polygon(_offset(r.pts, half))
        if not r.inner.is_valid or r.inner.area < r.poly.area * .4: half = [.02] * len(half); r.inner = Polygon(_offset(r.pts, half))
        edges.append((info, half))

    # 1. openings, in world space, merged between the two rooms that share them
    openings: list[Opening] = []
    for r, (info, half) in zip(rooms, edges):
        for i, m in enumerate(info):
            if not m: continue
            w = m['wall']; s, e = to_render(w['start']), to_render(w['end']); L = hypot(e[0] - s[0], e[1] - s[1])
            if L < .05: continue
            u = ((e[0] - s[0]) / L, (e[1] - s[1]) / L); a, b = r.pts[i], r.pts[(i + 1) % len(r.pts)]; l = hypot(b[0] - a[0], b[1] - a[1]) or 1e-9; n = (-(b[1] - a[1]) / l, (b[0] - a[0]) / l)
            for o in w.get('openings') or []:
                t0 = max(.02, float(o.get('offsetM') or 0)); t1 = min(L - .02, t0 + float(o.get('widthM') or .9))
                if t1 - t0 < .15: continue
                kind = str(o.get('type') or 'OPENING').upper(); lo = float(o.get('bottomM') if o.get('bottomM') is not None else (o.get('sillM') or 0)); lo = 0 if kind != 'WINDOW' and lo < .08 else lo
                hi = min(r.height - .04, lo + float(o.get('heightM') or 2.1))
                if hi - lo < .15: continue
                P = lambda t: (s[0] + u[0] * t, s[1] + u[1] * t); c = P((t0 + t1) / 2); probe = Point(c[0] - n[0] * (half[i] + .12), c[1] - n[1] * (half[i] + .12)); other = next((q for q in rooms if q is not r and abs(q.base - r.base) < .5 and q.poly.contains(probe)), None)
                twin = next((q for q in openings if hypot(q.centre[0] - c[0], q.centre[1] - c[1]) < .35 and (other and q.room == other.id or r.id in q.rooms)), None)
                if twin:
                    twin.rooms |= {r.id}
                    if kind == 'DOOR' and twin.kind == 'OPENING': twin.kind, twin.swing = 'DOOR', str(o.get('swing') or '')
                    twin.bottom, twin.top = min(twin.bottom, lo), max(twin.top, hi); continue
                openings.append(Opening(kind, str(w.get('id')), r.id, P(t0), P(t1), lo, hi, n, other is None, str(o.get('swing') or ''), {r.id} | ({other.id} if other else set()), str(o.get('id') or '')))

    def prism(tok, foot, z0, z1, **k):
        if z1 - z0 > 1e-4 and Polygon(foot).area > 1e-6: parts.append({'tok': tok, 'foot': [list(map(float, p)) for p in foot], 'z0': float(z0), 'z1': float(z1), **k})

    # 2. walls: each room owns the half up to the shared centreline; outside walls also get an outer half
    for r, (info, half) in zip(rooms, edges):
        n = len(r.pts); Q = _offset(r.pts, half); O = _offset(r.pts, [-h - .05 for h in half]); H = r.height
        others = [q for q in rooms if q is not r and abs(q.base - r.base) < .5]
        for i in range(n):
            a, b = r.pts[i], r.pts[(i + 1) % n]; L = hypot(b[0] - a[0], b[1] - a[1])
            if L < 1e-4: continue
            u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L); nx, ny = -u[1], u[0]; h = half[i]; qa, qb = Q[i], Q[(i + 1) % n]; along = lambda p: (p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1]
            wall = info[i]['wall'] if info[i] else {}; ref = {'room': r.id, 'wall': str(wall.get('id') or f'{r.id}-edge-{i}'), 'n': [nx, ny], 'skin': not shared_any(others, a, u, nx, ny, L, h)}
            cuts = []
            for o in openings:
                ta, tb = sorted((along(o.a), along(o.b))); d = abs((o.centre[0] - a[0]) * nx + (o.centre[1] - a[1]) * ny)
                if d < .16 and tb > .01 and ta < L - .01 and abs((o.b[0] - o.a[0]) * nx + (o.b[1] - o.a[1]) * ny) < .1 and r.id in o.rooms: cuts.append((max(ta, .01), min(tb, L - .01), o))
            cuts.sort(key=lambda c: c[0])
            at = lambda t, d: (a[0] + u[0] * t + nx * d, a[1] + u[1] * t + ny * d); sa, sb = along(qa), along(qb)
            def strip(t0, t1, z0, z1, tok='WALL', outer=False):
                if t1 - t0 < 1e-4: return
                if outer: prism('EXTERIOR', [at(t0, 0), at(t1, 0), at(t1, -h - .05), at(t0, -h - .05)], z0, z1, **ref); return
                f0 = qa if t0 <= 1e-6 else at(t0, h); f1 = qb if t1 >= L - 1e-6 else at(t1, h); prism(tok, [at(t0, 0), at(t1, 0), f1, f0], z0, z1, **ref)
            spans, t = [], 0.0
            for c0, c1, o in cuts: spans.append((t, max(t, c0), None)); spans.append((max(t, c0), c1, o)); t = max(t, c1)
            spans.append((t, L, None))
            shared = lambda tm: any(q.poly.contains(Point(at(tm, -h - .06))) for q in others)
            for t0, t1, o in spans:
                bands = [(0, H)] if o is None else [(0, o.bottom), (o.top, H)]
                for z0, z1 in bands: strip(t0, t1, z0, z1)
                step = max(1, int((t1 - t0) / .1)); run = None
                for k in range(step + 1): # outer skin only where no neighbour stands behind
                    tm = t0 + (t1 - t0) * (k + .5) / step; ext = k < step and not shared(tm)
                    if ext and run is None: run = t0 + (t1 - t0) * k / step
                    if not ext and run is not None:
                        free = lambda q: not any(o_.poly.buffer(-.002).intersects(Polygon([at(q - .09, -.01), at(q + .09, -.01), at(q + .09, -h - .05), at(q - .09, -h - .05)])) for o_ in others); e0 = run; e1 = t0 + (t1 - t0) * k / step; e1 += h + .05 if e1 > L - 1e-6 and free(L + .1) else 0
                        for z0, z1 in bands: strip(e0, e1, z0, z1 + (.2 if z1 == H else 0), outer=True)
                        run = None
                if o is None: # skirting
                    f0, f1 = max(t0, sa), min(t1, sb); f0 += .075 if t0 > 1e-6 else 0; f1 -= .075 if t1 < L - 1e-6 else 0
                    if not r.wet and f1 - f0 > .05: prism('TRIM', [at(f0, h - .002), at(f1, h - .002), at(f1, h + .013), at(f0, h + .013)], 0, .085, bevel=.004, **ref)
                elif o.kind != 'WINDOW' and o.bottom < .1: # casing around door and passage
                    for x0, x1 in ((t0 - .07, t0), (t1, t1 + .07)):
                        if x0 > sa - .01 and x1 < sb + .01: prism('TRIM', [at(x0, h - .002), at(x1, h - .002), at(x1, h + .016), at(x0, h + .016)], 0, o.top + .07, bevel=.003, **ref)
                    prism('TRIM', [at(t0, h - .002), at(t1, h - .002), at(t1, h + .016), at(t0, h + .016)], o.top, o.top + .07, bevel=.003, **ref)
        grow = r.poly.buffer(.0)
        prism('FLOOR', r.pts, -.05, 0, room=r.id); parts[-1]['long'] = _long_axis(r.poly)
        prism('CEILING', r.pts, H, H + .02, room=r.id); prism('EXTERIOR', list(r.poly.buffer(.11, join_style=2).exterior.coords)[:-1], H + .021, H + .2, room=r.id, roof=True)

    # 3. joinery
    for o in openings:
        ax, ay = o.a; L = o.width; ux, uy = (o.b[0] - ax) / L, (o.b[1] - ay) / L; nx, ny = o.inward; own = next(r for r in rooms if r.id == o.room); at = lambda t, d: (ax + ux * t + nx * d, ay + uy * t + ny * d); k = {'room': o.room, 'opening': o.id, 'n': list(o.inward), 'skin': o.exterior}
        def bar(tok, t0, t1, d0, d1, z0, z1, bevel=.002): prism(tok, [at(t0, d0), at(t1, d0), at(t1, d1), at(t0, d1)], z0, z1, bevel=bevel, **k)
        if o.kind == 'WINDOW':
            z0, z1, f = o.bottom, o.top, .045
            bar('FRAME', 0, f, -.05, .0, z0, z1); bar('FRAME', L - f, L, -.05, .0, z0, z1); bar('FRAME', 0, L, -.05, .0, z0, z0 + f); bar('FRAME', 0, L, -.05, .0, z1 - f, z1); m = max(1, round(L / .85))
            for j in range(1, m): bar('FRAME', L * j / m - .02, L * j / m + .02, -.046, -.004, z0 + f, z1 - f)
            if z1 - z0 > 1.7: bar('FRAME', f, L - f, -.044, -.006, z1 - .50, z1 - .465)
            bar('PANE', f, L - f, -.028, -.024, z0 + f, z1 - f, 0)
            if z0 > .15: bar('SILL', -.03, L + .03, -.02, .12, z0 - .028, z0, .004)
        elif o.kind == 'DOOR':
            for t0, t1, zz0, zz1 in ((0, .032, 0, o.top), (L - .032, L, 0, o.top), (0, L, o.top - .032, o.top)): bar('TRIM', t0, t1, -.055, .055, zz0, zz1)
    return {'rooms': rooms, 'openings': openings, 'parts': parts}


def shared_any(others, a, u, nx, ny, L, h) -> bool:
    return any(q.poly.contains(Point(a[0] + u[0] * L * t - nx * (h + .06), a[1] + u[1] * L * t - ny * (h + .06))) for q in others for t in (.1, .3, .5, .7, .9))


def _long_axis(poly: Polygon) -> bool:
    x0, y0, x1, y1 = poly.bounds; return (y1 - y0) > (x1 - x0)


def bounds(rooms: list[Room]): return unary_union([r.poly for r in rooms]).bounds


def footprint(obj: dict[str, Any], grow: float = 0.0) -> Polygon | None:
    try: x, y = to_render(obj.get('position') or [0, 0]); w, d = float(obj['size'][0]) / 2 + grow, float(obj['size'][1]) / 2 + grow; a = float(obj.get('rotationY') or 0)
    except (KeyError, TypeError, ValueError, IndexError): return None
    return Polygon([(x + cos(a) * p - sin(a) * q, y + sin(a) * p + cos(a) * q) for p, q in ((-w, -d), (w, -d), (w, d), (-w, d))])
