"""Prepare a render job: resolve furniture and finishes, dress the room, frame the shots."""
from __future__ import annotations

import io
import json
from math import asin, atan2, ceil, cos, degrees, hypot, pi, radians, sin, tan
from pathlib import Path
from typing import Any, Callable

from shapely.geometry import LineString, Point, Polygon, box as rect
from shapely.ops import unary_union

from . import cameras, geometry
from .geometry import Room, footprint, to_render

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
LIGHTING = ('DAYLIGHT', 'OVERCAST', 'GOLDEN_HOUR', 'EVENING', 'INTERIOR')
#            samples, noise threshold, scale of the requested size
QUALITY = {'DRAFT': (48, .10, .5), 'PREVIEW': (128, .04, 1.0), 'FINAL': (512, .015, 1.0), 'ULTRA': (2048, .006, 1.0)}
STILLS = ('STILL', 'CLAY'); PASSES = ('DEPTH', 'NORMAL', 'MATERIAL_ID'); MODES = (*STILLS, *PASSES, 'PANORAMA', 'WALKTHROUGH', 'DOLLHOUSE', 'TOP_PLAN', 'GLB')


def asset_id(item: dict[str, Any]) -> str | None:
    """Same mapping as the Studio's assetRegistry.localAssetFor, so both show the same product."""
    cid = str(item.get('catalogueAssetId') or '')
    if cid.startswith('builtin:') and (ASSETS / 'models' / f'{cid[8:]}.glb').exists(): return cid[8:]
    n = str(item.get('name') or '').lower(); t = str(item.get('type') or '').upper(); size = list(item.get('size') or [1, 1, 1]) + [1, 1, 1]; has = lambda *k: any(q in n for q in k)
    if t == 'SOFA': return 'sectional_sofa' if has('sectional', 'chaise', 'l-shape') else 'sofa'
    if t == 'CHAIR': return 'task_chair' if has('task', 'office') else 'bar_stool' if has('bar', 'stool') else 'dining_chair' if has('dining') else 'accent_chair' if has('accent') else 'chair'
    if t == 'BED': return 'bed_single' if has('single') or size[0] < 1.25 else 'bed_queen' if has('queen') else 'king_bed'
    if t == 'TV_UNIT': return 'tv_unit' if size[2] > .95 else 'media_console'
    if t == 'PLANT': return 'plant_snake' if has('snake', 'sansevieria') else 'plant_palm' if has('palm', 'areca', 'kentia') else 'plant'
    if t == 'LAMP': return 'pendant_light' if has('pendant') else 'table_lamp' if has('table', 'desk', 'bedside') or size[2] < .95 else 'lamp' if has('arc') or size[0] > .8 else 'floor_lamp'
    if t == 'TABLE': return 'desk' if has('desk', 'study') else 'side_table' if has('side', 'end table') else 'coffee_table' if has('coffee', 'low', 'centre', 'center') else 'round_dining_table' if has('round') else 'dining_table'
    if t == 'CABINET': return 'kitchen_island' if has('island') else 'fridge' if has('refriger', 'fridge') else ('wardrobe_2door' if size[0] < 1.3 else 'wardrobe') if has('wardrobe', 'closet', 'almirah') else 'kitchen_counter_short' if has('return counter', 'short counter') else 'kitchen_counter' if has('counter', 'base unit', 'kitchen') else 'console' if has('console') else 'vanity' if has('vanity', 'basin') else 'wardrobe' if size[2] > 1.6 else 'nightstand' if size[0] < .8 else 'console'
    if has('wc', 'toilet', 'commode'): return 'wc'
    if has('shower'): return 'shower'
    if has('tub', 'bath'): return 'freestanding_tub'
    if has('vanity', 'basin'): return 'vanity'
    return None


def wallpaper(style: dict[str, Any], folder: Path) -> str | None:
    if str(style.get('kind')) != 'WALLPAPER' or not style.get('pattern'): return None
    from PIL import Image, ImageDraw
    S = 1024; k = S / 256; im = Image.new('RGB', (S, S), geometry_hex(style.get('color') or '#e8dfd2')); over = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(over); p = str(style['pattern'])
    if p == 'LINEN_STRIPE':
        for i in range(9): x = i * S / 9 + 14; d.line([(x, 0), (x, S)], (95, 73, 51, 42), int(2.2 * k))
        for i in range(26): y = i * S / 26; d.line([(0, y), (S, y)], (255, 255, 255, 60), int(k))
    elif p == 'BOTANICAL':
        for i in range(4):
            x0 = i * S / 4 + S / 8; d.line([(x0 + 20 * k * .5 * sin(t / 40 * 2 * pi), t * S / 40) for t in range(41)], (66, 98, 72, 90), int(2 * k))
            for j in range(6):
                y = j * S / 6; x = x0 + 10 * k * sin(j / 6 * 2 * pi)
                for s in (-1, 1): d.polygon([(x + s * a * k, y + 14 * k * (s < 0) + b * k) for a, b in ((0, 8), (8, 1), (20, -5), (12, 6))], (66, 98, 72, 80))
    elif p == 'GEOMETRY':
        s = S / 8
        for i in range(-1, 9):
            for j in range(-1, 9): d.polygon([(i * s, j * s + s / 2), (i * s + s / 2, j * s), (i * s + s, j * s + s / 2), (i * s + s / 2, j * s + s)], outline=(132, 91, 55, 90), width=int(1.6 * k))
    else:
        for i in range(-12, 13): d.line([(i * S / 12, 0), (i * S / 12 + S, S)], (105, 88, 70, 44), int(2 * k))
    im.paste(over, (0, 0), over); f = folder / f"paper-{abs(hash(json.dumps(style, sort_keys=True)))}.png"; im.save(f); return str(f)


def geometry_hex(h: str) -> str: return h if h.startswith('#') else '#e8dfd2'


def studio_camera(c: dict[str, Any]) -> dict[str, Any] | None:
    """Studio view -> render camera. Studio sends its Three.js position (p*) and target (t*), Y up."""
    if all(k in c for k in ('px', 'py', 'pz', 'tx', 'ty', 'tz')):
        x, y, z = c['px'], -c['pz'], c['py']; dx, dy, dz = c['tx'] - c['px'], -(c['tz'] - c['pz']), c['ty'] - c['py']; L = max(1e-6, hypot(hypot(dx, dy), dz)); out = {'x': x, 'y': y, 'z': z, 'yaw': atan2(dy, dx), 'pitch': asin(max(-1, min(1, dz / L))), 'fov': float(c.get('fov') or 50), 'fovAxis': 'VERTICAL', 'shift': 0.0, 'clip': float(c.get('clip') or .05)}
        return out
    if all(k in c for k in ('x', 'y', 'z', 'yaw')): return {'pitch': 0.0, 'fov': 74.0, 'shift': 0.0, 'clip': .05, **{k: float(v) for k, v in c.items() if isinstance(v, (int, float))}}
    return None


def prepare(model: dict[str, Any], settings: dict[str, Any], tmp: Path, modes: list[str], fetch: Callable[[str, dict[str, Any]], Path | None] = lambda k, r: None, resources: dict[str, Any] | None = None) -> dict[str, Any]:
    s = dict(settings); resources = resources or {}; only = {str(i) for i in s.get('roomIds') or []} or None; scene = geometry.build(model); rooms: list[Room] = scene['rooms']; openings = scene['openings']; by = {r.id: r for r in rooms}
    if only and not only & set(by): raise ValueError('The requested room is not in this design')
    if s.get('isolateRooms') and only: scene = geometry.build(model, only); rooms, openings = scene['rooms'], scene['openings']; by = {r.id: r for r in rooms}
    quality = str(s.get('quality') or 'PREVIEW').upper(); samples, noise, scale = QUALITY.get(quality, QUALITY['PREVIEW']); s['_samples'] = int(s.get('samples') or samples); s['_noise'] = noise; staging = s.get('staging', True) is not False
    focus = by.get(str(s.get('roomId') or '')) or max((r for r in rooms if not only or r.id in only), key=lambda r: (sum(cameras.HERO.get(str(o.get('type')), .5) for o, *_ in cameras.items(r)) + r.poly.area * .1)); mats = resources.get('materials') or {}; files: dict[str, Any] = {}

    def textures(mid: Any) -> dict[str, Any] | None: # catalogue material -> local files
        rec = mats.get(str(mid or ''))
        if not rec: return None
        if mid not in files:
            maps = {}
            for ours, names in (('basecolor', ('baseColor', 'basecolor', 'albedo', 'diffuse')), ('normal', ('normal',)), ('roughness', ('roughness',))):
                ref = next((rec['textureSet'][n] for n in names if (rec.get('textureSet') or {}).get(n)), None); p = fetch('texture', ref) if ref else None
                if p: maps[ours] = str(p)
            z = rec.get('realWorldSizeM') or {}; files[mid] = {'id': str(mid), 'maps': maps, 'size': [float(z.get('width') or 1), float(z.get('height') or z.get('depth') or z.get('width') or 1)]} if maps.get('basecolor') else None
        return files[mid]

    def style_of(raw: Any, mid: Any = None) -> dict[str, Any] | None:
        st = dict(raw) if isinstance(raw, dict) else {}; f = textures(mid)
        if f and not st.get('kind'): st['_files'] = f
        w = wallpaper(st, tmp) if st else None
        if w: st['_pattern'] = w
        return st or None

    parts = []
    for p in scene['parts']:
        r = by.get(p.get('room') or ''); q = dict(p); base = r.base if r else 0
        if base: q['z0'] += base; q['z1'] += base
        if p['tok'] == 'FLOOR' and r: q['style'] = style_of(r.raw.get('floorSurface')); q['finish'] = r.raw.get('floorId') or 'Engineered Oak'
        if p['tok'] == 'WALL' and r:
            w = next((w for w in r.raw.get('walls') or [] if str(w.get('id')) == p.get('wall')), {}); q['style'] = style_of(w.get('surface'), w.get('materialId')); q['finish'] = w.get('material') or 'Warm White'
        parts.append(q)

    furniture, skipped = [], []
    for r in rooms:
        for o, foot, top, elev in cameras.items(r):
            x, y = to_render(o['position']); it = {'id': str(o.get('id') or len(furniture)), 'type': str(o.get('type') or 'CUSTOM').upper(), 'name': o.get('name'), 'x': x, 'y': y, 'z': r.base + elev, 'rot': float(o.get('rotationY') or 0), 'size': [max(.02, float(v)) for v in list(o['size'])[:3]], 'material': (resources.get('materialNames') or {}).get(str(o.get('materialId')), o.get('material')), 'fit': o.get('assetFit'), '_files': textures(o.get('materialId'))}
            if it['type'] == 'LAMP' and (o.get('light') or {}).get('enabled') is not False: it['lamp'] = o.get('light') or {}
            if it['type'] == 'RUG': furniture.append(it); continue
            ext = (resources.get('objects') or {}).get(it['id']); path = fetch('model', ext) if ext else None
            if path: it['path'] = str(path)
            else:
                a = asset_id(o); lod = '_medium' if modes == ['GLB'] else ''
                if not a: skipped.append(str(o.get('name') or o.get('type'))); continue
                it['path'] = str(ASSETS / 'models' / f'{a}{lod}.glb'); it['bundled'] = True
                if it['type'] == 'LAMP' and a == 'pendant_light' and elev < .3: it['z'] = r.base + max(0, r.height - it['size'][2]) # hang it
                if a == 'pendant_light': it['ceiling'] = r.base + r.height
            furniture.append(it)

    windows, curtains, doors, art, lights = [], [], [], [], []
    for o in openings:
        r = by[o.room]; n = o.inward; u = ((o.b[0] - o.a[0]) / o.width, (o.b[1] - o.a[1]) / o.width); half = max(.03, r.poly.exterior.distance(Point(r.inner.exterior.coords[0])) if False else .05)
        if o.kind == 'WINDOW':
            windows.append({'at': [o.centre[0] - n[0] * .12, o.centre[1] - n[1] * .12], 'z': r.base + (o.bottom + o.top) / 2, 'w': o.width, 'h': o.top - o.bottom, 'n': list(n)})
            if staging and s.get('curtains', True) is not False and r.soft and o.width > .9:
                # hang from just below the ceiling; stop short of anything standing in front
                a = (o.a[0] + n[0] * half, o.a[1] + n[1] * half); b = (o.b[0] + n[0] * half, o.b[1] + n[1] * half); zone = LineString([a, b]).buffer(.24, cap_style=2); blocked = any(f.intersects(zone) and t > .5 for _, f, t, e in cameras.items(r)); room_l = LineString([(a[0] - u[0] * .35 + n[0] * .1, a[1] - u[1] * .35 + n[1] * .1), (b[0] + u[0] * .35 + n[0] * .1, b[1] + u[1] * .35 + n[1] * .1)])
                if r.inner.buffer(.02).contains(room_l): curtains.append({'a': a, 'b': b, 'n': n, 'top': r.base + min(r.height - .10, o.top + .28), 'bottom': r.base + (.02 if not blocked or o.bottom < .3 else max(.02, o.bottom - .12)), 'sheer': True})
        if o.kind == 'DOOR':
            if o.bottom > .1: continue
            right = 'RIGHT' in o.swing.upper(); hinge, d = (o.b, (-u[0], -u[1])) if right else (o.a, u); W = o.width - .07; opens = 0.0
            if not o.exterior or s.get('_openAll'):
                opens = radians(88 if 'WALKTHROUGH' in modes else 84); side = 1
                best = None
                for sg in (1, -1): # swing to whichever side has room for the leaf
                    a = atan2(d[1], d[0]) + sg * opens; tip = LineString([(hinge[0] + d[0] * .03, hinge[1] + d[1] * .03), (hinge[0] + cos(a) * W, hinge[1] + sin(a) * W)]).buffer(.05); hit = sum(f.intersection(tip).area for q in rooms for _, f, t, e in cameras.items(q) if t > .3); inside = max(q.poly.intersection(tip).area for q in rooms); narrow = any(k in max(rooms, key=lambda q: q.poly.intersection(tip).area).kind for k in ('hall', 'passage', 'corridor')); c = hit * 40 - inside * 3 + (.4 if narrow else 0)
                    if best is None or c < best[0]: best = (c, sg)
                opens *= best[1]
            doors.append({'hinge': [hinge[0] + d[0] * .035, hinge[1] + d[1] * .035], 'dir': list(d), 'normal': [-d[1], d[0]], 'width': W, 'height': o.top - .045, 'angle': opens, 'z': r.base})
    if 'WALKTHROUGH' in modes and str(s.get('walkStyle')).upper() == 'CONTINUOUS': doors = [d for d in doors if not d['angle']]  # nobody films through an open door leaf
    leaves = [LineString([d['hinge'], (d['hinge'][0] + cos(atan2(d['dir'][1], d['dir'][0]) + d['angle']) * d['width'], d['hinge'][1] + sin(atan2(d['dir'][1], d['dir'][0]) + d['angle']) * d['width'])]).buffer(.03, cap_style=2) for d in doors if d['angle']]
    for k, r in enumerate(rooms):
        if s.get('downlights', True) is not False:
            inner = r.inner.buffer(-.45); x0, y0, x1, y1 = r.inner.bounds; nx, ny = max(1, round((x1 - x0) / 1.55)), max(1, round((y1 - y0) / 1.55))
            pts = [(x0 + (x1 - x0) * (i + .5) / nx, y0 + (y1 - y0) * (j + .5) / ny) for i in range(nx) for j in range(ny)]; pts = [p for p in pts if inner.is_empty or r.inner.buffer(-.3).contains(Point(p))] or [tuple(r.inner.representative_point().coords[0])]; pend = [f.centroid for o, f, t, e in cameras.items(r) if asset_id(o) == 'pendant_light']; lights += [[x, y, r.base + r.height] for x, y in pts if not any(hypot(x - q.x, y - q.y) < .5 for q in pend)]
        if staging and s.get('art', True) is not False:
            for o, f, t, e in cameras.items(r): # a picture above the sofa or the dining side, never over a window
                if str(o.get('type')) not in ('SOFA', 'BED') and 'console' not in str(o.get('name')).lower(): continue
                x, y = to_render(o['position']); a = float(o.get('rotationY') or 0); back = (sin(a) * -1 * -1, 0); bx, by_ = -sin(-a) * -1, 0
                bd = (cos(a + pi / 2), sin(a + pi / 2)); hit = LineString([(x, y), (x + bd[0] * 9, y + bd[1] * 9)]).intersection(r.inner.exterior)
                if hit.is_empty: continue
                q = min(getattr(hit, 'geoms', [hit]), key=lambda g: Point(x, y).distance(g)); q = q if q.geom_type == 'Point' else q.centroid; d = float(o['size'][1]) / 2
                if Point(x, y).distance(q) > d + .4: continue
                W = min(1.25, float(o['size'][0]) * .5); H = W * .72; lo = max(1.32 if str(o.get('type')) != 'BED' else 1.40, t + .18 if t < 1.35 else 9); span = LineString([(q.x - bd[1] * W * .6, q.y + bd[0] * W * .6), (q.x + bd[1] * W * .6, q.y - bd[0] * W * .6)])
                if lo + H > r.height - .25 or any(LineString([w.a, w.b]).distance(span) < .12 for w in openings if r.id in w.rooms): continue
                art.append({'at': [q.x, q.y, r.base + lo + H / 2], 'n': [-bd[0], -bd[1]], 'w': W, 'h': H, 'seed': k})

    # sun: rake through the biggest window of the room in focus, about 40 degrees off square
    win = sorted((o for o in openings if o.kind == 'WINDOW' and o.exterior), key=lambda o: (focus.id not in o.rooms, -(o.width * (o.top - o.bottom)))); az = degrees(atan2(-win[0].inward[1], -win[0].inward[0])) + 42 if win else 210
    W, H = int(s.get('width') or 1600), int(s.get('height') or 1000)
    if quality == 'DRAFT': W, H = int(W * scale), int(H * scale)
    W, H = max(64, W // 2 * 2), max(64, H // 2 * 2); outs = []; given = studio_camera(s.get('camera') or {})
    if given and s.get('straighten', True) is not False and abs(given['pitch']) < .30: # architectural lens: level the camera, shift instead of tilting
        f = 2 * tan(radians(given['fov']) / 2) * H / W; given['shift'] = max(-.35, min(.35, tan(given['pitch']) / (2 * tan(radians(given['fov']) / 2)) * H / W)) if f else 0; given['pitch'] = 0.0
    x0, y0, x1, y1 = geometry.bounds(rooms if not only else [by[i] for i in only if i in by]); span = max(x1 - x0, y1 - y0); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for m in modes:
        if m in (*STILLS, *PASSES):
            cam = given or cameras.auto_views(focus, openings, W / H, count=max(1, int(s.get('viewIndex') or 0) + 1), fov=float(s['fovDeg']) if s.get('fovDeg') else None, leaves=leaves)[-1]; outs.append({'kind': 'STILL' if m in STILLS else m, 'width': W, 'height': H, 'camera': cam, 'label': f'Rendering {focus.name}'})
            if not given and len(modes) == 1: # a photographer swings a door out of the shot; one close to the lens would fill the edge of the frame
                eye = Point(cam['x'], cam['y']); half = radians(cam['fov']) / 2 + .08
                def blocks(d):
                    a = atan2(d['dir'][1], d['dir'][0]) + d['angle']
                    return any(eye.distance(Point(q)) < 2.4 and abs((atan2(q[1] - eye.y, q[0] - eye.x) - cam['yaw'] + pi) % (2 * pi) - pi) < half for q in ((d['hinge'][0] + cos(a) * d['width'] * t, d['hinge'][1] + sin(a) * d['width'] * t) for t in (.1, .55, 1)))
                doors = [d for d in doors if not (d['angle'] and blocks(d))]
        elif m == 'PANORAMA': px, py = cameras.panorama_spot(focus); c = cameras.auto_views(focus, openings)[0]; outs.append({'kind': m, 'width': W, 'height': W // 2, 'camera': {'x': px, 'y': py, 'z': focus.base + 1.5, 'yaw': c['yaw'], 'pitch': 0.0, 'fov': 90, 'shift': 0, 'clip': .02}, 'format': 'JPEG', 'label': f'360 view of {focus.name}'})
        elif m == 'WALKTHROUGH': fps = int(s.get('fps') or 24); chosen = [r for r in rooms if not only or r.id in only]; first = [focus.id] if s.get('roomId') else None; secs = float(s.get('maxSeconds') or 60); fr = cameras.plan_walk(chosen, openings, float(s.get('speedMps') or .8), fps, first, secs) if str(s.get('walkStyle')).upper() == 'CONTINUOUS' else cameras.plan_shots(chosen, openings, fps, first, secs); outs.append({'kind': m, 'width': W, 'height': H, 'frames': fr, 'fps': fps, 'label': 'Rendering the walkthrough'})
        elif m == 'DOLLHOUSE':
            a = radians(float(s.get('orbitDeg') or -58)); el = radians(50); fov = 34; hh = max(r.height for r in rooms); diag = hypot(x1 - x0, y1 - y0); vf = 2 * atan2(tan(radians(fov) / 2) * H, W); D = max((diag * .52 + .5) / tan(radians(fov) / 2), (diag * .5 * sin(el) + hh * .6) / tan(vf / 2)) + diag * .12; outs.append({'kind': m, 'width': W, 'height': H, 'camera': {'x': cx + cos(a) * cos(el) * D, 'y': cy + sin(a) * cos(el) * D, 'z': hh * .35 + sin(el) * D, 'yaw': a + pi, 'pitch': -el, 'fov': fov, 'shift': 0, 'clip': .1}, 'label': 'Rendering the dollhouse'})
        elif m == 'TOP_PLAN': outs.append({'kind': m, 'width': W, 'height': H, 'camera': {'x': cx, 'y': cy, 'z': 40, 'yaw': pi / 2, 'pitch': -pi / 2, 'fov': 40, 'ortho': max((x1 - x0) * 1.10, (y1 - y0) * 1.10 * W / H), 'clip': .1}, 'label': 'Rendering the furnished plan'})
        elif m == 'GLB': outs.append({'kind': m, 'width': 0, 'height': 0, 'label': 'Exporting the furnished model'})
        else: raise ValueError(f'Unknown render mode {m}')
    if modes == ['DOLLHOUSE']: # cut the near walls low and trim the rest so every room is visible
        a = radians(float(s.get('orbitDeg') or -58)); view = (cos(a), sin(a)); near = lambda n: -(n[0] * view[0] + n[1] * view[1]) > .15; low, high = .22, 2.35; keep = []
        for p in parts:
            if p['tok'] in ('FLOOR', 'CEILING') or p.get('roof') or not p.get('n'): keep.append(p); continue
            base = by[p['room']].base; cap = base + (low if near(p['n']) and p.get('skin') else 1.15 if near(p['n']) or near([-q for q in p['n']]) and not p.get('skin') else high)
            if p['tok'] in ('FRAME', 'PANE', 'SILL') and p['z1'] > cap + .01 and near(p['n']): continue
            if p['z0'] < cap - .01: keep.append({**p, 'z1': min(p['z1'], cap)})
        parts = keep; curtains = [c for c in curtains if not near(c['n'])]; art = [q for q in art if not near(q['n'])]; doors = []; lights = []
        for c in curtains: c['top'] = min(c['top'], 2.32)
    s['clay'] = bool(s.get('clay') or 'CLAY' in modes)
    return {'settings': s, 'pbrRoot': str(ASSETS / 'pbr'), 'parts': parts, 'furniture': furniture, 'windows': windows, 'curtains': curtains, 'doors': doors, 'art': art, 'downlights': lights, 'outputs': outs, 'sunAzimuthDeg': az, 'tmp': str(tmp), 'report': str(tmp / 'report.json'), 'depthFar': max(5.0, min(14.0, hypot(focus.poly.bounds[2] - focus.poly.bounds[0], focus.poly.bounds[3] - focus.poly.bounds[1]) * 1.1)), 'roomId': focus.id, 'roomName': focus.name, 'skipped': skipped}
