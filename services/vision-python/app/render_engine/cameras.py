"""The automatic photographer: picks interior viewpoints and plans walkthrough routes.

Views are scored the way an interiors photographer frames a room: from a corner or a doorway, camera
level so verticals stay vertical, furniture in the middle distance, nothing looming in the foreground.
"""
from __future__ import annotations

import heapq
from math import atan2, cos, degrees, hypot, pi, radians, sin, tan
from typing import Any

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from .geometry import Opening, Room, footprint

EYE = 1.28
HERO = {'SOFA': 3.2, 'BED': 3.6, 'TABLE': 1.6, 'TV_UNIT': 1.5, 'CABINET': 1.1, 'CHAIR': .8, 'PLANT': .5, 'LAMP': .5, 'RUG': .3, 'CUSTOM': 1.4}


def items(room: Room):
    for o in room.raw.get('objects') or []:
        if not isinstance(o, dict) or o.get('visible') is False or str(o.get('existingStatus')) == 'REMOVE': continue
        f = footprint(o)
        if f is None: continue
        yield o, f, float((o.get('size') or [0, 0, 0])[2]) + float(o.get('elevationM') or 0), float(o.get('elevationM') or 0)


def auto_views(room: Room, openings: list[Opening], aspect: float = 1.6, count: int = 1, fov: float | None = None, leaves: list[Polygon] | None = None) -> list[dict[str, Any]]:
    """Best `count` cameras for a room, most flattering first."""
    inner = room.inner or room.poly; things = list(items(room)); leaves = [f for f in leaves or [] if f.intersects(room.poly)]; small = min(inner.bounds[2] - inner.bounds[0], inner.bounds[3] - inner.bounds[1]) < 3.0; fov = fov or (86.0 if small else 76.0); half = radians(fov) / 2; vhalf = atan2(tan(half), aspect)
    tall = [f for o, f, top, base in things if top > .95 and base < 1.2] + leaves; low = [f for o, f, top, base in things if top > .3 and base < 1.2 and str(o.get('type')) != 'RUG']; doors = [LineString([o.a, o.b]) for o in openings if room.id in o.rooms]
    drop = tan(vhalf) + .16 * tan(half); floor_at = EYE / drop  # nearest floor the frame can show
    x0, y0, x1, y1 = inner.bounds; safe = inner.buffer(-.22); cands: list[tuple[float, float, float | None]] = []
    n = 13
    for i in range(n):
        for j in range(n):
            p = Point(x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * j / (n - 1)); q = p if safe.contains(p) else (safe.boundary.interpolate(safe.boundary.project(p)) if not safe.is_empty else inner.centroid)
            if not any(f.buffer(.16).contains(q) for f in low): cands.append((q.x, q.y, None))
    # stand back through the wall for tight rooms; the renderer clips the wall away (square-on views only)
    ring = list(inner.exterior.coords)
    if small or room.poly.area < 14 or not cands:
        for (ax, ay), (bx, by) in zip(ring, ring[1:]):
            L = hypot(bx - ax, by - ay)
            if L < 1.0: continue
            if any(o.kind == 'WINDOW' and LineString([(ax, ay), (bx, by)]).distance(Point(o.centre)) < .3 for o in openings if room.id in o.rooms): continue  # looking in through a window leaves its frame across the picture
            nx, ny = -(by - ay) / L, (bx - ax) / L; m = ((ax + bx) / 2, (ay + by) / 2)
            if not inner.contains(Point(m[0] + nx * .05, m[1] + ny * .05)): nx, ny = -nx, -ny
            for back in (.5, .95): cands += [(m[0] + (bx - ax) * t - nx * back, m[1] + (by - ay) * t - ny * back, atan2(ny, nx)) for t in (-.27, -.14, -.06, 0, .06, .14, .27)]
    seen = set(); scored = []
    for px, py, fixed in cands:
        key = (round(px, 1), round(py, 1), fixed)
        if key in seen: continue
        seen.add(key); p = Point(px, py); outside = fixed is not None
        for k in ([fixed] if outside else [i * pi / 18 for i in range(36)]):
            d = (cos(k), sin(k)); depth = _ray(inner, px, py, d, outside); score = 0.0
            if depth < 1.6: continue
            score += min(depth, 6.5) * .35
            for q in (-.92, -.6, -.3, .3, .6, .92): # open space across the whole frame, not a blank wall along one side
                a = k + q * half; w = _ray(inner, px, py, (cos(a), sin(a)), outside); score += .16 * min(w, 5) - (1.5 * (1 - w / 1.5) if w < 1.5 and not outside else 0)
            for o, f, top, base in things:
                c = f.centroid; vx, vy = c.x - px, c.y - py; r = hypot(vx, vy); wt = HERO.get(str(o.get('type')), .8) * min(1.4, .5 + f.area); near = p.distance(f); angs = [abs((atan2(y - py, x - px) - k + pi) % (2 * pi) - pi) for x, y in f.exterior.coords[:4]]; inside = sum(a < half * .98 for a in angs) / 4
                if min(angs) < half and near < 1.1 and top > .5 and not (outside and near < .3): score -= 4.0 * (1 - near / 1.1) * (1.7 if top > 1 else 1)
                if top > 1.2 and base < .5 and near < 2.4 and min(angs) < half: # a wardrobe or fridge must not fill the frame
                    a0 = [((atan2(y - py, x - px) - k + pi) % (2 * pi) - pi) for x, y in f.exterior.coords[:4]]; score -= 3.4 * max(0, (min(half, max(a0)) - max(-half, min(a0))) / (2 * half) - .22) * (4.8 if outside else 2.4)
                if not inside: continue
                if any(g is not f and LineString([(px, py), (c.x, c.y)]).crosses(g) for g in tall): wt *= .2
                if not outside and not inner.buffer(.02).contains(LineString([(px, py), (c.x, c.y)])): continue
                ahead = max(.05, r * cos(abs((atan2(vy, vx) - k + pi) % (2 * pi) - pi))); score += wt * inside ** 1.5 * min(1, ahead / (floor_at * (1 if top < 1 else .8))) ** 1.5
            for f in leaves:
                if any(abs((atan2(y - py, x - px) - k + pi) % (2 * pi) - pi) < half for x, y in f.exterior.coords[:4]): score -= 2.6 / max(.5, p.distance(f))
            for o in openings:
                if room.id not in o.rooms: continue
                cx, cy = o.centre; vx, vy = cx - px, cy - py; ang = abs((atan2(vy, vx) - k + pi) % (2 * pi) - pi)
                if ang < half * .9: score += 1.5 * edge_term(ang, half) if o.kind == 'WINDOW' else (.35 if o.kind != 'DOOR' else -.15)
            corner = min(hypot(px - cx, py - cy) for cx, cy in ring); score += .9 * max(0, 1 - corner / 1.4)
            off = min(abs((k - w + pi / 2) % pi - pi / 2) for w in _axes(ring)); score += .45 if off < .02 else (.55 if radians(20) < off else 0)
            if outside:
                score -= .2 if small else 1.5; t = p.distance(inner) + .05; qx, qy = px + d[0] * t, py + d[1] * t; a, b = _ray(inner, qx, qy, (-d[1], d[0])), _ray(inner, qx, qy, (d[1], -d[0]))
                score -= 1.6 * abs(a - b) / max(.2, a + b)  # stay near the middle unless something is in the way: close to one side, that wall fills the frame
            scored.append((score, px, py, k, outside, depth))
    scored.sort(key=lambda s: -s[0]); out: list[dict[str, Any]] = []
    for s, px, py, k, outside, depth in scored:
        if s < scored[0][0] - 2: break  # no second-best angle is better than a bad one
        if any(hypot(px - v['x'], py - v['y']) < 1.1 and abs((k - v['yaw'] + pi) % (2 * pi) - pi) < .9 for v in out): continue
        clip = .05
        if outside: # distance to the inner face straight ahead
            clip = max(.05, Point(px, py).distance(inner) + .03); fx, fy = px + cos(k) * (clip + .02), py + sin(k) * (clip + .02)
            side = min(_ray(inner, fx, fy, (-sin(k), cos(k))), _ray(inner, fx, fy, (sin(k), -cos(k)))); wide = min(fov, 2 * degrees(atan2(max(.3, side - .04), clip)))  # never wider than the opening it looks through
        out.append({'x': px, 'y': py, 'z': room.base + min(EYE, room.height * .5), 'yaw': k, 'pitch': 0.0, 'fov': wide if outside else fov, 'shift': -.08 if aspect > 1 else -.04, 'clip': clip, 'score': round(s, 2), 'room': room.id})
        if len(out) >= count: break
    if not out:
        c = inner.representative_point(); out = [{'x': c.x, 'y': c.y, 'z': room.base + EYE, 'yaw': 0.0, 'pitch': 0.0, 'fov': 90.0, 'shift': 0.0, 'clip': .05, 'score': 0.0, 'room': room.id}]
    return out


def edge_term(a, h): return 1 - .3 * (a / h) ** 2


def _axes(ring): return {round(atan2(b[1] - a[1], b[0] - a[0]) % pi, 3) for a, b in zip(ring, ring[1:]) if hypot(b[0] - a[0], b[1] - a[1]) > .6} or {0.0}


def _ray(poly: Polygon, x, y, d, outside=False) -> float:
    hit = LineString([(x, y), (x + d[0] * 40, y + d[1] * 40)]).intersection(poly)
    if hit.is_empty: return 0.0
    g = hit if hit.geom_type == 'LineString' else (list(hit.geoms)[0] if hasattr(hit, 'geoms') else None); return g.length if g is not None and g.geom_type == 'LineString' else 0.0


def panorama_spot(room: Room) -> tuple[float, float]:
    """Clearest standing point near the middle of the room."""
    inner = room.inner or room.poly; blocks = [f for o, f, top, base in items(room) if base < 1.9 and str(o.get('type')) != 'RUG']; c = inner.centroid; best = None; x0, y0, x1, y1 = inner.bounds
    for i in range(25):
        for j in range(25):
            p = Point(x0 + (x1 - x0) * (i + .5) / 25, y0 + (y1 - y0) * (j + .5) / 25)
            if not inner.contains(p): continue
            d = min([p.distance(inner.exterior)] + [p.distance(f) for f in blocks]); s = min(d, .9) * 2.4 - .22 * p.distance(c)
            if best is None or s > best[0]: best = (s, p.x, p.y)
    return (best[1], best[2]) if best else (c.x, c.y)


def plan_walk(rooms: list[Room], openings: list[Opening], speed: float = .75, fps: int = 24, order: list[str] | None = None, max_seconds: float = 60.0) -> list[dict[str, float]]:
    """Camera pose per frame for a walk through every connected room, going round furniture and through doors."""
    base = max(set(r.base for r in rooms), key=lambda b: sum(r.poly.area for r in rooms if r.base == b)); rooms = [r for r in rooms if abs(r.base - base) < .1]; by = {r.id: r for r in rooms}
    links = [o for o in openings if o.kind != 'WINDOW' and o.bottom < .25 and len(o.rooms & set(by)) > 1]; adj: dict[str, set[str]] = {r.id: set() for r in rooms}
    for o in links:
        a, b = list(o.rooms & set(by))[:2]; adj[a].add(b); adj[b].add(a)
    start = order[0] if order and order[0] in by else max(rooms, key=lambda r: (len(adj[r.id]) > 0, bool('living' in r.kind), r.poly.area)).id; seq: list[str] = []
    def visit(i, back):
        seq.append(i); back.add(i)
        for j in sorted(adj[i], key=lambda q: by[q].poly.area):
            if j not in back: visit(j, back); seq.append(i)
    visit(start, set())
    last = max((k for k in range(len(seq)) if seq[k] not in seq[:k]), default=0); seq = seq[:last + 1]  # do not walk back at the end
    cell = .09; solid = unary_union([f.buffer(.17) for r in rooms for o, f, top, b in items(r) if b < 1.9 and str(o.get('type')) != 'RUG'] or [Point(-999, -999)]); free = unary_union([(r.inner or r.poly).buffer(-.20) for r in rooms] + [LineString([o.a, o.b]).interpolate(.5, normalized=True).buffer(max(.14, o.width / 2 - .16)) for o in links])
    gates = unary_union([LineString([(o.centre[0] + o.inward[0] * s, o.centre[1] + o.inward[1] * s) for s in (-.45, .45)]).buffer(.13) for o in links] or [Point(-999, -999)]); zone = free.difference(solid).union(gates)
    if hasattr(zone, 'geoms'): zone = max(zone.geoms, key=lambda z: z.area)  # ignore pockets behind furniture
    x0, y0, x1, y1 = unary_union([r.poly for r in rooms]).bounds
    W, H = int((x1 - x0) / cell) + 2, int((y1 - y0) / cell) + 2; from shapely import contains_xy; import numpy as np
    gx, gy = np.meshgrid(x0 + (np.arange(W) + .5) * cell, y0 + (np.arange(H) + .5) * cell, indexing='ij'); ok = contains_xy(zone, gx, gy); core = contains_xy(zone.buffer(-.12), gx, gy)
    def snap(p):
        i, j = int((p[0] - x0) / cell), int((p[1] - y0) / cell); idx = np.argwhere(ok)
        if not len(idx): raise ValueError('No clear floor to walk on')
        return tuple(idx[np.argmin(((idx - [i, j]) ** 2).sum(1))])
    def route(a, b):
        a, b = snap(a), snap(b); q = [(0, a)]; cost = {a: 0.0}; prev = {}
        while q:
            _, c = heapq.heappop(q)
            if c == b: break
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    m = (c[0] + dx, c[1] + dy)
                    if (dx or dy) and 0 <= m[0] < W and 0 <= m[1] < H and ok[m]:
                        g = cost[c] + hypot(dx, dy) * (1 if core[m] else 2.6)
                        if g < cost.get(m, 1e9): cost[m] = g; prev[m] = c; heapq.heappush(q, (g + hypot(m[0] - b[0], m[1] - b[1]), m))
        if b not in prev and a != b: return None
        out = [b]
        while out[-1] != a: out.append(prev[out[-1]])
        return [(x0 + (i + .5) * cell, y0 + (j + .5) * cell) for i, j in out[::-1]]
    spots = {i: panorama_spot(by[i]) for i in set(seq)}; far = auto_views(by[seq[0]], openings)[0]; first = (far['x'], far['y']) if zone.buffer(.05).contains(Point(far['x'], far['y'])) else spots[seq[0]]; pts = [first]
    for i in seq[(1 if len(seq) > 1 else 0):] if len(seq) > 1 else [seq[0]]:
        leg = route(pts[-1], spots[i])
        if leg: pts += leg[1:]
    if len(pts) < 3: # single small room: a gentle push-in
        dx, dy = cos(far['yaw']), sin(far['yaw']); pts = [(first[0] + dx * .9 * t / 20, first[1] + dy * .9 * t / 20) for t in range(21)]
    P = np.array(pts); step = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]; keep = np.r_[True, np.diff(step) > 1e-9]; P, step = P[keep], step[keep]; T = step[-1]; seconds = min(max_seconds, max(3.0, T / speed)); N = max(8, int(seconds * fps)); t = np.linspace(0, 1, N); e = t * t * (3 - 2 * t) * .25 + t * .75
    dense = np.linspace(0, T, max(N, 400)); D = np.stack([np.interp(dense, step, P[:, k]) for k in (0, 1)], 1); w = max(3, int(.45 / (T / len(dense)))) | 1; pad = w // 2; kern = np.hanning(w + 2)[1:-1]; kern /= kern.sum(); S = np.stack([np.convolve(np.pad(D[:, k], pad, mode='edge'), kern, 'valid') for k in (0, 1)], 1)
    pos = np.stack([np.interp(e * T, dense, S[:, k]) for k in (0, 1)], 1); ahead = np.stack([np.interp(np.minimum(e * T + 1.15, T), dense, S[:, k]) for k in (0, 1)], 1) - pos; yaw = np.empty(N); yaw[0] = far['yaw']
    focus = {}
    for r in rooms: # what is worth looking at in each room; corridors have nothing, so there the eye follows the path
        w = [(HERO.get(str(o.get('type')), .5) * f.area ** .5, f.centroid) for o, f, top, b in items(r) if str(o.get('type')) != 'RUG']; t = sum(k for k, _ in w)
        if t > 1.2: focus[r.id] = (sum(k * c.x for k, c in w) / t, sum(k * c.y for k, c in w) / t)
    for i in range(1, N):
        v = ahead[i]; here = next((r.id for r in rooms if r.poly.contains(Point(*pos[i]))), None); L = hypot(*v) or 1; v = (v[0] / L * min(1, L / .5), v[1] / L * min(1, L / .5))
        if here in focus: g = (focus[here][0] - pos[i][0], focus[here][1] - pos[i][1]); G = hypot(*g) or 1; k = 1.5 * min(1, G / 1.2); v = (v[0] + g[0] / G * k, v[1] + g[1] / G * k)
        tgt = atan2(v[1], v[0]) if hypot(*v) > .35 else yaw[i - 1]; dlt = (tgt - yaw[i - 1] + pi) % (2 * pi) - pi; lim = radians(62) / fps; yaw[i] = yaw[i - 1] + max(-lim, min(lim, dlt * 3.2 / fps))
    ws = max(3, int(fps * .5)) | 1; ks = np.hanning(ws + 2)[1:-1]; ks /= ks.sum(); yaw = np.convolve(np.pad(yaw, ws // 2, mode='edge'), ks, 'valid')
    return [{'x': float(pos[i, 0]), 'y': float(pos[i, 1]), 'z': base + 1.5, 'yaw': float(yaw[i]), 'pitch': -.05, 'fov': 78.0, 'shift': 0.0, 'clip': .04} for i in range(N)]


def plan_shots(rooms: list[Room], openings: list[Opening], fps: int = 24, order: list[str] | None = None, max_seconds: float = 60.0) -> list[dict[str, Any]]:
    """A property film: one or two slow, composed camera moves per room, cut together.

    Dead-end rooms are why this is the default over a continuous walk: turning round in a small bathroom
    shows mostly blank wall, while a cut shows the room.
    """
    rank = {'living': 0, 'lounge': 0, 'dining': 1, 'kitchen': 2, 'hall': 3, 'master': 4, 'bed': 5}; seq = sorted(rooms, key=lambda r: ((order or []).index(r.id) if r.id in (order or []) else 99, min([v for k, v in rank.items() if k in r.kind] or [8]), -r.poly.area)); plan = []
    for r in seq:
        views = auto_views(r, openings, 16 / 9, count=2 if r.poly.area > 14 else 1); plan += [(r, v, i) for i, v in enumerate(views)]
    each = max(2.4, min(4.5, max_seconds / max(1, len(plan)))); out = []
    for shot, (r, v, i) in enumerate(plan):
        blocks = unary_union([f.buffer(.22) for o, f, top, base in items(r) if base < 1.2 and top > .45 and str(o.get('type')) != 'RUG'] or [Point(-999, -999)]); room = (r.inner or r.poly).buffer(-.16); d = (cos(v['yaw']), sin(v['yaw'])); side = (-d[1], d[0]); outside = v['clip'] > .06; best = None
        for (mx, my), swing, prefer in (((d[0], d[1]), 0, .1 if i == 0 else 0), (side, -.10, .05 if i else 0), ((-side[0], -side[1]), .10, .05 if i else 0), ((d[0] * .8 + side[0] * .6, d[1] * .8 + side[1] * .6), -.06, 0), ((d[0] * .8 - side[0] * .6, d[1] * .8 - side[1] * .6), .06, 0)):
            if outside and (swing or best): continue
            reach = min(.4, v['clip'] * .5) if outside else 0.0
            while not outside and reach < .8 and (room.contains(Point(v['x'] + mx * (reach + .05), v['y'] + my * (reach + .05))) and not blocks.contains(Point(v['x'] + mx * (reach + .05), v['y'] + my * (reach + .05)))): reach += .05
            if best is None or reach + prefer > best[0]: best = (reach + prefer, mx, my, swing, reach)
        _, mx, my, swing, reach = best; n = int(each * fps)
        for k in range(n):
            t = k / max(1, n - 1); e = t * .7 + .3 * t * t * (3 - 2 * t); out.append({**v, 'x': v['x'] + mx * reach * e, 'y': v['y'] + my * reach * e, 'yaw': v['yaw'] + swing * (e - .5) * min(1, reach / .4), 'clip': v['clip'] - reach * e if outside else v['clip'], 'shot': shot, 'room': r.id})
    return out
