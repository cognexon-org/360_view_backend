"""Runs inside Blender: builds the scene from a prepared job file and path-traces it with Cycles.

    blender --background --python scene.py -- job.json

No generative AI is involved. Light is simulated, geometry is the measured model, and the same job
always gives the same picture. Works with Blender 4.2 and newer.
"""
import json, math, os, sys, time
import bpy, bmesh
import numpy as np
from mathutils import Matrix, Vector

JOB = json.load(open(sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else os.environ['PT360_JOB']))
SET = JOB['settings']; PBR = JOB['pbrRoot']; MATS = {}
SIZE = {'oak': 2.2, 'walnut': 2.2, 'herringbone': 1.45, 'oak_veneer': 1.3, 'walnut_veneer': 1.3, 'marble': 2.2, 'marble_black': 2.0, 'tile': 1.2, 'concrete': 2.6, 'plaster': 2.2, 'fabric_sand': .32, 'fabric_charcoal': .32, 'boucle': .42, 'rug': .95, 'brushed_metal': .5, 'terrazzo': 1.1}


def log(*a): print('PT360', *a, flush=True)
def progress(v, note=''):
    f = JOB.get('progressFile')
    if f:
        with open(f + '.tmp', 'w') as h: json.dump({'progress': round(float(v), 4), 'note': note, 'at': time.time()}, h)
        os.replace(f + '.tmp', f)


# ------------------------------------------------------------------ materials
def lin(h):
    if isinstance(h, (list, tuple)): return tuple(h)
    h = h.lstrip('#'); h = ''.join(c * 2 for c in h) if len(h) == 3 else h; c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c)


def image(path, data=False):
    im = bpy.data.images.load(path, check_existing=True)
    if data: im.colorspace_settings.name = 'Non-Color'
    return im


MEAN = {}
def mean(s):
    if s not in MEAN:
        im = image(f'{PBR}/{s}/basecolor.webp'); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); a = a.reshape(-1, 4)[::37, :3]; MEAN[s] = tuple(np.where(a <= .04045, a / 12.92, ((a + .055) / 1.055) ** 2.4).mean(0))
    return MEAN[s]


def mat(key, tex=None, color=None, tint=None, rough=None, metal=0.0, spec=.5, bump=1.0, coat=0.0, sheen=0.0, trans=0.0, ior=1.45, emit=None, strength=0.0, size=None, rot=0.0, files=None, alpha=None, translucent=0.0, sss=0.0):
    """Principled material. `tint` recolours a textured set to an absolute colour, keeping its detail."""
    if key in MATS: return MATS[key]
    m = bpy.data.materials.new(key); m.use_nodes = True; nt = m.node_tree; N = nt.nodes; L = nt.links; N.clear(); out = N.new('ShaderNodeOutputMaterial'); b = N.new('ShaderNodeBsdfPrincipled'); L.new(b.outputs[0], out.inputs[0]); I = b.inputs
    I['Metallic'].default_value = metal; I['Specular IOR Level'].default_value = spec; I['IOR'].default_value = ior; I['Roughness'].default_value = .5 if rough is None else rough; I['Coat Weight'].default_value = coat; I['Coat Roughness'].default_value = .08; I['Sheen Weight'].default_value = sheen; I['Sheen Roughness'].default_value = .45; I['Transmission Weight'].default_value = trans
    if color: I['Base Color'].default_value = (*lin(color), 1)
    if emit: I['Emission Color'].default_value = (*lin(emit), 1); I['Emission Strength'].default_value = strength
    src = None
    if tex or files:
        f = files or {k: f'{PBR}/{tex}/{k}.webp' for k in ('basecolor', 'normal', 'roughness')}; sz = size or SIZE.get(tex, 1); sx, sy = sz if isinstance(sz, (list, tuple)) else (sz, sz); uv = N.new('ShaderNodeUVMap'); mp = N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / sx, 1 / sy, 1); mp.inputs['Rotation'].default_value = (0, 0, rot); L.new(uv.outputs[0], mp.inputs[0])
        def T(k, data):
            t = N.new('ShaderNodeTexImage'); t.image = image(f[k], data); L.new(mp.outputs[0], t.inputs[0]); return t.outputs[0]
        if f.get('basecolor'):
            src = T('basecolor', False)
            if tint:
                q = lin(tint); a = mean(tex) if tex else (.5, .5, .5); mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.clamp_result = False; mx.inputs[0].default_value = 1; L.new(src, mx.inputs[6]); mx.inputs[7].default_value = (*[min(8, q[i] / max(a[i], .01)) for i in range(3)], 1); src = mx.outputs[2]
            L.new(src, I['Base Color'])
        if f.get('roughness'):
            r = T('roughness', True)
            if rough is not None: # keep the variation, move the average
                g = N.new('ShaderNodeMapRange'); g.inputs[1].default_value = .2; g.inputs[2].default_value = .9; g.inputs[3].default_value = max(.02, rough - .12); g.inputs[4].default_value = min(1, rough + .12); L.new(r, g.inputs[0]); r = g.outputs[0]
            L.new(r, I['Roughness'])
        if f.get('normal'): n = N.new('ShaderNodeNormalMap'); n.inputs['Strength'].default_value = bump; L.new(T('normal', True), n.inputs['Color']); L.new(n.outputs[0], I['Normal'])
    if translucent:
        t = N.new('ShaderNodeBsdfTranslucent'); t.inputs[0].default_value = (*lin(color or '#ffffff'), 1); x = N.new('ShaderNodeMixShader'); x.inputs[0].default_value = translucent; L.new(b.outputs[0], x.inputs[1]); L.new(t.outputs[0], x.inputs[2]); last = x
        if alpha is not None: tr = N.new('ShaderNodeBsdfTransparent'); y = N.new('ShaderNodeMixShader'); y.inputs[0].default_value = alpha; L.new(tr.outputs[0], y.inputs[1]); L.new(x.outputs[0], y.inputs[2]); last = y
        L.new(last.outputs[0], out.inputs[0])
    if emit and key in ('dl-lens', 'shade', 'bulb'): # real lamps sit in front of these; sampling every lens as a light only costs time
        try: m.cycles.emission_sampling = 'NONE'
        except Exception: pass
    MATS[key] = m; return m


def pane():
    """Thin architectural glass: reflects, but lets daylight straight through instead of refracting it."""
    if 'PANE' in MATS: return MATS['PANE']
    m = bpy.data.materials.new('PANE'); m.use_nodes = True; nt = m.node_tree; N = nt.nodes; L = nt.links; N.clear(); o = N.new('ShaderNodeOutputMaterial'); g = N.new('ShaderNodeBsdfGlossy'); g.inputs['Roughness'].default_value = 0; t = N.new('ShaderNodeBsdfTransparent'); t.inputs[0].default_value = (.96, .985, .975, 1); f = N.new('ShaderNodeFresnel'); f.inputs[0].default_value = 1.45; lp = N.new('ShaderNodeLightPath'); mu = N.new('ShaderNodeMath'); mu.operation = 'MULTIPLY'; x = N.new('ShaderNodeMixShader')
    L.new(f.outputs[0], mu.inputs[0]); L.new(lp.outputs['Is Camera Ray'], mu.inputs[1]); L.new(mu.outputs[0], x.inputs[0]); L.new(t.outputs[0], x.inputs[1]); L.new(g.outputs[0], x.inputs[2]); L.new(x.outputs[0], o.inputs[0]); MATS['PANE'] = m; return m


def colour_of(name, explicit=None): # same vocabulary as the Studio's colourValue()
    c = str(explicit or name or '').strip()
    if c.startswith('#') and len(c) in (4, 7): return c
    n = str(name or '').lower()
    for k, h in (('sage', '#aebba6'), ('terracotta', '#b9694a'), ('clay', '#b9694a'), ('charcoal', '#3d4449'), ('slate', '#58636d'), ('ink', '#48647a'), ('blue', '#48647a'), ('walnut', '#6b4731'), ('oak', '#c0996a'), ('sand', '#d3c3aa'), ('linen', '#e4d9c8'), ('blush', '#e0c4bb'), ('olive', '#7d8259'), ('metal', '#a9b0b4'), ('glass', '#bde7f1'), ('marble', '#f0eee8'), ('chalk', '#f1efea'), ('neutral', '#cfc4b4'), ('concrete', '#b9b1a6'), ('white', '#eeeae2')):
        if k in n: return h
    return '#eeeae2'


def fabric(name, key='', light=0.0):
    n = str(name or '').lower(); h = colour_of(name)
    if any(k in n for k in ('charcoal', 'slate')): return mat('fab-char' + key, 'fabric_charcoal', tint=h, sheen=.25, bump=.8)
    tex = 'boucle' if 'boucle' in n or 'weave' in n else 'fabric_sand'; return mat(f'fab-{tex}-{h}{key}', tex, tint=h, sheen=.18, bump=.8)


def token(tok, item):
    """Furniture mesh name -> material, honouring the finish chosen in the Studio."""
    t = tok.upper().split('.')[0]; own = item.get('material'); f = item.get('_files'); low = str(own or '').lower(); warm = SET.get('lampColor', '#ffd3a0')
    if f and t in ('FABRIC_MAIN', 'WOOD', 'CABINET', 'MARBLE', 'STONE'): return mat('custom-' + f['id'], files=f['maps'], size=f.get('size') or 1.0, rough=f.get('rough'))
    if t.startswith('FABRIC_SHADE'): return mat('shade', color='#f3e6d0', rough=.9, translucent=.55, emit=warm if SET['_lamps'] > .02 else None, strength=.9 * SET['_lamps'])
    if t.startswith('FABRIC_LIGHT'): return fabric('Warm Linen')
    if t.startswith('FABRIC_THROW'): return fabric('Terracotta' if not any(k in low for k in ('terra', 'clay')) else 'Warm Linen')
    if t.startswith('FABRIC_ACCENT'): return fabric('Charcoal' if any(k in low for k in ('terra', 'clay')) else 'Terracotta')
    if t.startswith(('SHEET', 'TOWEL')): return mat('sheet', 'fabric_sand', tint='#f4f2ee', size=.22, sheen=.1, bump=.25)
    if t.startswith('DUVET'): return mat('duvet', 'fabric_sand', tint='#ebe5db', size=.26, sheen=.12, bump=.35)
    if t.startswith('FABRIC'): return fabric(own if own and not any(k in low for k in ('wood', 'oak', 'walnut', 'marble', 'metal')) else 'Warm Linen')
    if t.startswith('MESH'): return mat('mesh', 'fabric_charcoal', bump=1, size=.2)
    if t.startswith('GLASS_BLACK') or t.startswith('SCREEN'): return mat('blackglass', color='#060607', rough=.06, coat=1)
    if t.startswith('GLASS'): return pane()
    if t.startswith('MIRROR'): return mat('mirror', color='#f4f6f5', metal=1, rough=.01)
    if t.startswith('CERAMIC_DARK'): return mat('ceramicd', color='#2c2a28', rough=.45)
    if t.startswith('CERAMIC'): return mat('ceramic', color='#f3f1ec', rough=.12, coat=.6)
    if t.startswith('MARBLE'): return mat('marble', 'marble', rough=.14, coat=.3)
    if t.startswith('STONE'): return mat('blackstone', 'marble_black', rough=.16, coat=.2) if any(k in low for k in ('charcoal', 'walnut', 'granite', 'dark')) else mat('marble', 'marble', rough=.14, coat=.3)
    if t.startswith('METAL_DARK') or t == 'BLACK': return mat('black', color='#191919', metal=.6, rough=.38)
    if t.startswith('METAL'): return mat('metal', 'brushed_metal', metal=1, bump=.35)
    if t.startswith('BRASS'): return mat('brass', color='#c9a063', metal=1, rough=.24)
    if t.startswith('EMISSIVE'): return mat('bulb', color='#fff3e0', emit=warm, strength=.4 + 26 * SET['_lamps'])
    if t.startswith('GREEN_LIGHT'): return mat('leaf2', color='#8a9a72', rough=.6, translucent=.3)
    if t.startswith('GREEN'): return mat('leaf', color='#3f5f34', rough=.42, translucent=.22)
    if t.startswith('STEM'): return mat('stem', color='#6b5a3c', rough=.8)
    if t.startswith('SOIL'): return mat('soil', color='#2e241c', rough=1)
    if t.startswith('BASKET'): return mat('basket', 'boucle', tint='#b08e62', size=.25, bump=1.6)
    if t.startswith('TERRACOTTA'): return mat('terra', 'plaster', tint='#b5633d', rough=.85)
    if t.startswith('BOOK_A'): return mat('booka', color='#7c3f2b', rough=.7)
    if t.startswith('BOOK_B'): return mat('bookb', color='#d8cdbb', rough=.7)
    if t.startswith('PAPER'): return mat('paper', color='#efe9dc', rough=.9)
    if t.startswith('FRUIT'): return mat('fruit', color='#7f9a3a', rough=.35)
    if t.startswith('WOOD_DARK'): return mat('walnutv', 'walnut_veneer', rough=.42, coat=.05)
    if t.startswith(('WOOD', 'CABINET')):
        if 'walnut' in low or 'dark wood' in low: return mat('walnutv', 'walnut_veneer', rough=.42, coat=.05)
        if not low or any(k in low for k in ('oak', 'wood', 'timber', 'marble', 'metal', 'weave', 'fabric')): return mat('oakv', 'oak_veneer', rough=.45, coat=.04)
        h = colour_of(own); return mat('lacquer-' + h, 'plaster', tint=h, rough=.36, bump=.12)
    h = colour_of(own); return mat('plain-' + h, 'plaster', tint=h, rough=.5)


def surface(style, name, kind):
    """Wall / floor finish from a SurfaceStyle, a finish name, or resolved catalogue textures."""
    style = style or {}; n = f"{style.get('name') or ''} {name or ''} {style.get('kind') or ''}".lower(); c = style.get('color'); rough = style.get('roughness'); rot = math.radians(style.get('rotationDeg') or 0); key = json.dumps([style, name, kind], sort_keys=True); k = 'surf-' + key[:180]
    if style.get('_files'): f = style['_files']; return mat(k, files=f['maps'], size=f.get('size') or 1.2, rough=rough, rot=rot)
    if kind == 'floor':
        for w, t, r, ct in (('herringbone', 'herringbone', .38, .06), ('chevron', 'herringbone', .38, .06), ('terraz', 'terrazzo', .16, .35), ('black marble', 'marble_black', .1, .4), ('marble', 'marble', .10, .4), ('granite', 'marble_black', .16, .3), ('concrete', 'concrete', .5, 0), ('carpet', 'boucle', .95, 0), ('tile', 'tile', .24, .2), ('vitrified', 'tile', .14, .4), ('walnut', 'walnut', .36, .08)):
            if w in n: return mat(k, t, tint=c if c and w == 'carpet' else ('#b9a58e' if w == 'carpet' else None), rough=r, coat=ct, rot=rot, bump=.7)
        return mat(k, 'oak', rough=.36, coat=.08, rot=rot, bump=.7)
    if style.get('_pattern'): return mat(k, files={'basecolor': style['_pattern']}, size=1.1, rough=.9, rot=rot)
    for w, t, r in (('marble', 'marble', .12), ('tile', 'tile', .22), ('walnut', 'walnut_veneer', .45), ('oak', 'oak_veneer', .45), ('wood', 'oak_veneer', .45), ('concrete', 'concrete', .7)):
        if w in n: return mat(k, t, rough=r, bump=.6, rot=rot)
    return mat(k, 'plaster', tint=colour_of(name, c), rough=rough or .86, bump=.35)


# ------------------------------------------------------------------ geometry
def mesh_object(name, bm, material, coll=None, smooth=False):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(material); ob = bpy.data.objects.new(name, me); (coll or bpy.context.scene.collection).objects.link(ob); return ob


def world_uv(bm, turn=False):
    uv = bm.loops.layers.uv.verify(); bm.normal_update()
    for f in bm.faces:
        n = f.normal; ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for l in f.loops: # walls: u along the wall, v up
            c = l.vert.co; u, v = ((c.y, c.x) if turn else (c.x, c.y)) if az > .7 else ((c.x * -n.y + c.y * n.x), c.z); l[uv].uv = (u, v)


def prism(p, material):
    bm = bmesh.new(); lo = [bm.verts.new((x, y, p['z0'])) for x, y in p['foot']]; hi = [bm.verts.new((x, y, p['z1'])) for x, y in p['foot']]; n = len(lo); bm.faces.new(lo[::-1]); bm.faces.new(hi)
    for i in range(n): bm.faces.new((lo[i], lo[(i + 1) % n], hi[(i + 1) % n], hi[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if p.get('bevel'): bmesh.ops.bevel(bm, geom=bm.edges[:], offset=p['bevel'], segments=2, profile=.5, affect='EDGES', clamp_overlap=True)
    world_uv(bm, p.get('long', False)); return mesh_object(p['tok'], bm, material)


def grid_object(name, nu, nv, f, material):
    bm = bmesh.new(); uv = bm.loops.layers.uv.verify(); V = [[bm.verts.new(f(i / nu, j / nv)) for j in range(nv + 1)] for i in range(nu + 1)]
    for i in range(nu):
        for j in range(nv): q = bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1])); q.smooth = True
    for q in bm.faces:
        for l in q.loops: l[uv].uv = (l.vert.co.x + l.vert.co.y, l.vert.co.z)
    return mesh_object(name, bm, material)


LIB = {}
def library(path):
    if path not in LIB:
        before = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=path); new = [o for o in bpy.data.objects if o not in before]; bpy.context.view_layer.update(); ms = [(o.name, o.data, o.matrix_world.copy()) for o in new if o.type == 'MESH']; pts = [w @ Vector(c) for _, d, w in ms for c in ((v.co) for v in d.vertices)]; a = np.array([tuple(p) for p in pts]); LIB[path] = (ms, a.min(0), a.max(0))
        for o in new: bpy.data.objects.remove(o)
    return LIB[path]


def furniture(it):
    ms, lo, hi = library(it['path']); e = hi - lo; w, d, h = it['size']; fit = it.get('fit') or 'UNIFORM_CONTAIN'
    s = Vector((w / max(e[0], 1e-3), d / max(e[1], 1e-3), h / max(e[2], 1e-3)))
    if fit == 'NATIVE': s = Vector((1, 1, 1))
    elif fit != 'EXACT_SIZE': k = min(s); s = Vector((k, k, k))
    M = Matrix.Translation((it['x'], it['y'], it['z'])) @ Matrix.Rotation(it['rot'], 4, 'Z') @ Matrix.Diagonal((*s, 1)) @ Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])); obs = []
    for name, data, wm in ms:
        ob = bpy.data.objects.new(it['id'] + ':' + name, data); bpy.context.scene.collection.objects.link(ob); ob.matrix_world = M @ wm; ob['pt360'] = it['id']
        if it.get('bundled'):
            if not data.materials: data.materials.append(None)
            ob.material_slots[0].link = 'OBJECT'; ob.material_slots[0].material = token(name, it)
        obs.append(ob)
    if it.get('ceiling'): # cord up to the ceiling
        z = max((o.matrix_world @ Vector(q)).z for o in obs for q in o.bound_box)
        if it['ceiling'] - z > .01: bm = bmesh.new(); bmesh.ops.create_cone(bm, segments=10, radius1=.003, radius2=.003, depth=it['ceiling'] - z + .02); o = mesh_object('cord', bm, token('BLACK', it)); o.location = (it['x'], it['y'], (it['ceiling'] + z) / 2)
    if it.get('lamp') and SET['_lamps'] > .01:
        bulbs = [o for o in obs if 'EMISSIVE' in o.name]
        for b in bulbs or obs[:1]:
            c = sum((b.matrix_world @ Vector(q) for q in b.bound_box), Vector()) / 8; l = bpy.data.lights.new('lamp', 'POINT'); l.energy = 16 * SET['_lamps'] * float(it['lamp'].get('intensity') or 1.2); l.shadow_soft_size = .055; l.color = lin(it['lamp'].get('color') or SET.get('lampColor', '#ffd3a0')); o = bpy.data.objects.new('lamp', l); o.location = c; bpy.context.scene.collection.objects.link(o)
            b.visible_shadow = False
    return obs


def rug(it):
    w, d, _ = it['size']; low = str(it.get('material') or '').lower(); h = colour_of(it.get('material')); m = mat('rug-' + h, 'rug', tint=None if any(k in low for k in ('sand', 'neutral', 'linen', 'white')) else h, sheen=.2, bump=1.3); bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1); bmesh.ops.scale(bm, vec=(w, d, .016), verts=bm.verts); bmesh.ops.bevel(bm, geom=bm.edges[:], offset=.006, segments=2, affect='EDGES'); world_uv(bm); o = mesh_object('rug', bm, m); o.matrix_world = Matrix.Translation((it['x'], it['y'], it['z'] + .009)) @ Matrix.Rotation(it['rot'], 4, 'Z'); o['pt360'] = it['id']


def door(d):
    white = mat('doorpaint', 'plaster', tint=d.get('color') or '#e9e4da', rough=.38, bump=.12); a = Vector((*d['hinge'], 0)); u = Vector((*d['dir'], 0)); n = Vector((*d['normal'], 0)); W, H = d['width'], d['height']; R = Matrix((( u.x, n.x, 0, a.x), (u.y, n.y, 0, a.y), (0, 0, 1, d['z']), (0, 0, 0, 1))) @ Matrix.Rotation(d['angle'], 4, 'Z')
    def bx(w, dd, h, x, y, z, m, r=.002):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1); bmesh.ops.scale(bm, vec=(w, dd, h), verts=bm.verts); bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=2, affect='EDGES'); bmesh.ops.translate(bm, vec=(x, y, z), verts=bm.verts); world_uv(bm); o = mesh_object('door', bm, m); o.matrix_world = R
    bx(W, .036, H, W / 2, 0, H / 2 + .006, white)
    for s in (-1, 1): # raised stiles and rails give the leaf two recessed panels
        for x, z, w, h in ((.055, H / 2, .11, H), (W - .055, H / 2, .11, H), (W / 2, .11, W - .22, .22), (W / 2, H - .06, W - .22, .12), (W / 2, .95, W - .22, .12)): bx(w, .010, h - .002, x, s * .021, z + .006, white, .003)
        br = mat('brass', color='#c9a063', metal=1, rough=.24); bx(.05, .008, .05, W - .06, s * .029, 1.0, br); bx(.12, .012, .016, W - .11, s * .058, 1.0, br, .004); bx(.014, .034, .014, W - .06, s * .042, 1.0, br)


def curtain(c):
    a, b, n = Vector((*c['a'], 0)), Vector((*c['b'], 0)), Vector((*c['n'], 0)); u = (b - a).normalized(); L = (b - a).length; top, z0 = c['top'], c['bottom']
    sheer = mat('sheer', color='#fbf8f2', rough=.95, translucent=.6, alpha=.62); drape = mat('drape', 'fabric_sand', tint=c.get('color') or '#e2d8c8', color=c.get('color') or '#e2d8c8', sheen=.2, size=.4, translucent=.3)
    def cloth(name, s0, s1, off, amp, per, m, rnd):
        W = s1 - s0; k = max(2, round(W / per))
        def f(x, v): t = x * k * 2 * math.pi; w = (.75 + .25 * v) * amp * (math.sin(t + .4 * math.sin(t * .37 + rnd)) + .22 * math.sin(2 * t + rnd)); return a + u * (s0 + W * x + .006 * math.sin(t * 2)) + n * (off + w) + Vector((0, 0, top - (top - z0) * v))
        grid_object(name, k * 14, 10, f, m)
    if c.get('sheer', True): cloth('sheer', -.10, L + .10, .085, .020, .085, sheer, 1)
    w = min(.42, L * .24); cloth('drape', -.30, -.30 + w, .15, .036, .105, drape, 2); cloth('drape', L + .30 - w, L + .30, .15, .036, .105, drape, 5); bm = bmesh.new(); bmesh.ops.create_cone(bm, segments=16, radius1=.012, radius2=.012, depth=L + .8, cap_ends=True); o = mesh_object('rod', bm, mat('black', color='#191919', metal=.6, rough=.38)); o.matrix_world = Matrix.Translation(a + u * (L / 2) + n * .118 + Vector((0, 0, top + .012))) @ u.to_track_quat('Z', 'Y').to_matrix().to_4x4()


def art(p):
    a, n = Vector(p['at']), Vector((*p['n'], 0)); W, H = p['w'], p['h']; R = Matrix.Translation(a) @ (-n).to_track_quat('Y', 'Z').to_matrix().to_4x4(); pal = [('#b9694a', '#e4d9c8', '#3d4449'), ('#aebba6', '#efe9dc', '#6b4731'), ('#cdb595', '#f1efea', '#48647a')][p.get('seed', 0) % 3]
    def bx(w, d, h, x, y, z, m):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1); bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts); bmesh.ops.translate(bm, vec=(x, y, z), verts=bm.verts); world_uv(bm); o = mesh_object('art', bm, m); o.matrix_world = R
    bx(W, .024, H, 0, -.014, 0, mat('oakv', 'oak_veneer', rough=.45)); bx(W - .03, .004, H - .03, 0, -.027, 0, mat('mount', color='#f4f1ea', rough=.9)); plain = lambda h: mat('art-' + h, 'plaster', tint=h, rough=.9, bump=1.2)
    bx(W * .66, .002, H * .66, 0, -.030, 0, plain(pal[1])); bx(W * .66, .002, H * .24, 0, -.0312, -H * .21, plain(pal[0]))
    bm = bmesh.new(); bmesh.ops.create_circle(bm, cap_ends=True, radius=min(W, H) * .19, segments=64); world_uv(bm); o = mesh_object('art', bm, plain(pal[2])); o.matrix_world = R @ Matrix.Translation((W * .07, -.0325, H * .10)) @ Matrix.Rotation(math.pi / 2, 4, 'X')


def downlight(x, y, z, on):
    bm = bmesh.new(); bmesh.ops.create_cone(bm, segments=32, radius1=.044, radius2=.044, depth=.006, cap_ends=True); o = mesh_object('dl', bm, mat('dl-ring', color='#f4f3f0', rough=.5)); o.location = (x, y, z - .003); bm = bmesh.new(); bmesh.ops.create_circle(bm, cap_ends=True, radius=.032, segments=32); o = mesh_object('dl', bm, mat('dl-lens', color='#ffffff', emit=SET.get('lampColor', '#ffd3a0'), strength=.3 + 14 * on)); o.location = (x, y, z - .0066); o.visible_shadow = False
    if on > .2: l = bpy.data.lights.new('dl', 'SPOT'); l.energy = 34 * on; l.spot_size = 1.75; l.spot_blend = .8; l.shadow_soft_size = .035; l.color = lin(SET.get('lampColor', '#ffd3a0')); q = bpy.data.objects.new('dl', l); q.location = (x, y, z - .02); bpy.context.scene.collection.objects.link(q)


# ------------------------------------------------------------------ light
TIMES = { # sun elevation, azimuth offset, sun strength, sky strength, lamps, sun colour, exposure bias
    'DAYLIGHT': (40, 0, 4.2, .32, .10, '#fff1df', .0), 'OVERCAST': (50, 0, 0, .55, .18, '#ffffff', .0), 'GOLDEN_HOUR': (13, 8, 4.6, .22, .35, '#ffb877', .0), 'EVENING': (-3, 0, 0, .05, 1.0, '#ffffff', -.15), 'INTERIOR': (-8, 0, 0, .008, 1.15, '#ffffff', -.25)}


def world(light):
    el, az, sun, sky, lamps, col, bias = TIMES[light]; sc = bpy.context.scene; w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; nt = w.node_tree; N = nt.nodes; L = nt.links; N.clear(); out = N.new('ShaderNodeOutputWorld'); bg = N.new('ShaderNodeBackground'); L.new(bg.outputs[0], out.inputs[0]); azimuth = math.radians(SET.get('sunAzimuthDeg', JOB.get('sunAzimuthDeg', 200)) + az)
    # soft sky dome: horizon to zenith, with a ground bounce below; exact exposure control beats a full atmosphere here
    pal = {'DAYLIGHT': ('#cfe0f2', '#6fa3dd', '#8d8678'), 'OVERCAST': ('#e3e7ea', '#b9c3cc', '#7f7c76'), 'GOLDEN_HOUR': ('#ffd9b0', '#8fb0d8', '#8a7560'), 'EVENING': ('#7f8fc0', '#22335f', '#1c1f2a'), 'INTERIOR': ('#33406b', '#0e1530', '#0b0c10')}[light]; tc = N.new('ShaderNodeTexCoord'); sp = N.new('ShaderNodeSeparateXYZ'); cr = N.new('ShaderNodeValToRGB'); mr = N.new('ShaderNodeMapRange'); mr.inputs[1].default_value = -1; mr.inputs[2].default_value = 1; L.new(tc.outputs['Generated'], sp.inputs[0]); L.new(sp.outputs[2], mr.inputs[0]); L.new(mr.outputs[0], cr.inputs[0]); e = cr.color_ramp.elements; e[0].position = .47; e[0].color = (*lin(pal[2]), 1); e[1].position = 1; e[1].color = (*lin(pal[1]), 1); q = e.new(.51); q.color = (*lin(pal[0]), 1); L.new(cr.outputs[0], bg.inputs[0]); bg.inputs[1].default_value = sky * 9
    if sun:
        l = bpy.data.lights.new('sun', 'SUN'); l.energy = sun * 3.2; l.angle = math.radians(.9); l.color = lin(col); o = bpy.data.objects.new('sun', l); a = math.radians(el); d = Vector((math.cos(azimuth) * math.cos(a), math.sin(azimuth) * math.cos(a), math.sin(a))); o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler(); sc.collection.objects.link(o)
    return bias


def portals():
    for w in JOB['windows']:
        l = bpy.data.lights.new('portal', 'AREA'); l.shape = 'RECTANGLE'; l.size = w['w']; l.size_y = w['h']; o = bpy.data.objects.new('portal', l); o.location = (*w['at'], w['z']); o.rotation_euler = Vector((-w['n'][0], -w['n'][1], 0)).to_track_quat('Z', 'Y').to_euler(); bpy.context.scene.collection.objects.link(o)
        try: l.cycles.is_portal = True
        except Exception: bpy.data.objects.remove(o)


# ------------------------------------------------------------------ rendering
def engine():
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; c = sc.cycles; device = 'CPU'
    try:
        pr = bpy.context.preferences.addons['cycles'].preferences
        for kind in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):
            if os.getenv('RENDER_DEVICE', 'AUTO').upper() not in ('AUTO', kind, 'GPU'): continue
            try: pr.compute_device_type = kind; pr.get_devices()
            except Exception: continue
            use = [d for d in pr.devices if d.type == kind]
            if use:
                for d in pr.devices: d.use = d.type == kind
                c.device = 'GPU'; device = kind; break
    except Exception as e: log('gpu probe', e)
    c.use_adaptive_sampling = True; c.adaptive_threshold = SET['_noise']; c.samples = SET['_samples']; c.use_denoising = True
    try: c.denoiser = 'OPENIMAGEDENOISE'; c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'; c.denoising_prefilter = 'ACCURATE'
    except Exception as e: # some distributions build Blender without the denoiser: trace more light instead of failing
        log('no denoiser in this Blender, using more samples', e); c.use_denoising = False; c.samples = min(4096, c.samples * 4); c.adaptive_threshold = c.adaptive_threshold / 2
    c.max_bounces = 12; c.diffuse_bounces = 7; c.glossy_bounces = 6; c.transmission_bounces = 8; c.transparent_max_bounces = 24; c.sample_clamp_indirect = 6; c.caustics_reflective = False; c.caustics_refractive = False; c.blur_glossy = .6
    try: c.use_light_tree = True
    except Exception: pass
    sc.render.use_persistent_data = True; sc.render.threads_mode = 'AUTO'; return device


def look(which):
    v = bpy.context.scene.view_settings
    for t, l in ((('AgX', 'AgX - Medium High Contrast'), ('Filmic', 'Medium High Contrast')) if which == 'PHOTO' else (('Standard', 'None'),)):
        try: v.view_transform = t; v.look = l; break
        except TypeError: continue
    if which != 'PHOTO':
        v.exposure = 0; v.gamma = 1
        if hasattr(v, 'use_white_balance'): v.use_white_balance = False


def camera(c, w, h, name='cam'):
    d = bpy.data.cameras.get(name) or bpy.data.cameras.new(name); o = bpy.data.objects.get(name)
    if not o: o = bpy.data.objects.new(name, d); bpy.context.scene.collection.objects.link(o)
    d.type = 'PERSP'; d.sensor_fit = 'HORIZONTAL'; f = math.radians(c.get('fov', 74))
    if w < h: f = 2 * math.atan(math.tan(f / 2) * max(w / h, .62)) # portrait keeps a comparable field of view
    if c.get('fovAxis') == 'VERTICAL': f = 2 * math.atan(math.tan(math.radians(c['fov']) / 2) * w / h)
    d.angle = f; d.clip_start = c.get('clip', .05); d.clip_end = 300; d.shift_y = c.get('shift', 0); o.location = (c['x'], c['y'], c['z']); o.rotation_euler = (math.pi / 2 + c.get('pitch', 0), 0, c['yaw'] - math.pi / 2); d.dof.use_dof = False; bpy.context.scene.camera = o; return o


def shot(path, w, h, fmt='PNG'):
    r = bpy.context.scene.render; r.resolution_x = w; r.resolution_y = h; r.resolution_percentage = 100; r.image_settings.file_format = fmt
    if fmt == 'PNG': r.image_settings.color_mode = 'RGB'; r.image_settings.compression = 25
    if fmt == 'JPEG': r.image_settings.quality = 93
    r.filepath = path; bpy.ops.render.render(write_still=True)


def meter(w, h, bias=0.0, look_white=True):
    """Expose like a camera would: a tiny linear render sets the exposure for the real one."""
    sc = bpy.context.scene; c = sc.cycles; keep = (c.samples, c.adaptive_threshold); c.samples = 24; k = 176 / max(w, h); f = os.path.join(JOB['tmp'], 'meter.exr'); shot(f, max(16, int(w * k)), max(16, int(h * k)), 'OPEN_EXR'); c.samples, c.adaptive_threshold = keep; im = bpy.data.images.load(f); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im); rgb = a.reshape(-1, 4)[:, :3]; a = rgb @ np.float32([.2126, .7152, .0722]); a = np.clip(a, 1e-4, None)
    s = np.sort(a); mid = s[int(len(s) * .10):int(len(s) * .85)]; g = float(np.exp(np.log(mid).mean())); hi = float(s[int(len(s) * .86)]); ev = min(math.log2(.36 / g), math.log2(2.0 / hi)); v = sc.view_settings
    if look_white and hasattr(v, 'use_white_balance'): # take out about half of a colour cast, as a camera's auto white balance does
        im_ = rgb[np.argsort(a)[int(len(a) * .2):int(len(a) * .9)]]; rb = float(im_[:, 0].mean() / max(1e-5, im_[:, 2].mean())); v.use_white_balance = True; v.white_balance_temperature = max(4300, min(8200, 6500 * rb ** -.42)); v.white_balance_tint = 10
    return max(-9, min(9, ev)) + bias + float(SET.get('exposure') or 0)


def override(kind, near=.3, far=9.0):
    """Exact data passes as plain emission: no compositor, so they behave the same in every Blender version."""
    m = bpy.data.materials.new('pass-' + kind); m.use_nodes = True; nt = m.node_tree; N = nt.nodes; L = nt.links; N.clear(); o = N.new('ShaderNodeOutputMaterial'); e = N.new('ShaderNodeEmission'); L.new(e.outputs[0], o.inputs[0])
    if kind == 'DEPTH': c = N.new('ShaderNodeCameraData'); r = N.new('ShaderNodeMapRange'); r.inputs[1].default_value = near; r.inputs[2].default_value = far; r.inputs[3].default_value = 1; r.inputs[4].default_value = 0; L.new(c.outputs['View Z Depth'], r.inputs[0]); L.new(r.outputs[0], e.inputs[0])
    elif kind == 'NORMAL': g = N.new('ShaderNodeNewGeometry'); t = N.new('ShaderNodeVectorTransform'); t.vector_type = 'NORMAL'; t.convert_from = 'WORLD'; t.convert_to = 'CAMERA'; q = N.new('ShaderNodeVectorMath'); q.operation = 'MULTIPLY_ADD'; q.inputs[1].default_value = (.5, .5, -.5); q.inputs[2].default_value = (.5, .5, .5); L.new(g.outputs['Normal'], t.inputs[0]); L.new(t.outputs[0], q.inputs[0]); L.new(q.outputs[0], e.inputs[0])
    return m


def data_pass(kind, path, w, h):
    sc = bpy.context.scene; c = sc.cycles; look('DATA'); keep = (c.samples, c.use_denoising); c.samples = 16; c.use_denoising = False; vl = bpy.context.view_layer; hidden = [o for o in sc.objects if o.name.split('.')[0] in ('PANE', 'sheer') or ':GLASS' in o.name and 'BLACK' not in o.name]
    for o in hidden: o.hide_render = True
    bg = sc.world.node_tree.nodes.get('Background') or next(n for n in sc.world.node_tree.nodes if n.type == 'BACKGROUND'); links = [(l.from_socket, l.to_socket) for l in sc.world.node_tree.links if l.to_node == bg]; [sc.world.node_tree.links.remove(l) for l in list(sc.world.node_tree.links) if l.to_node == bg]; old = tuple(bg.inputs[0].default_value), bg.inputs[1].default_value; bg.inputs[0].default_value = (0, 0, 0, 1)
    if kind == 'MATERIAL_ID':
        import colorsys; store = []
        for m in list(bpy.data.materials):
            if not m.node_tree or m.name.startswith('pass-'): continue
            out = next((n for n in m.node_tree.nodes if n.type == 'OUTPUT_MATERIAL'), None)
            if not out or not out.inputs[0].links: continue
            hsh = sum(ord(ch) * (i + 7) for i, ch in enumerate(m.name)); e = m.node_tree.nodes.new('ShaderNodeEmission'); e.inputs[0].default_value = (*colorsys.hsv_to_rgb(hsh * .618 % 1, .55 + .4 * (hsh % 7) / 7, .55 + .45 * (hsh % 5) / 5), 1); store.append((m, out, out.inputs[0].links[0].from_socket, e)); m.node_tree.links.new(e.outputs[0], out.inputs[0])
        shot(path, w, h)
        for m, out, s, e in store: m.node_tree.links.new(s, out.inputs[0]); m.node_tree.nodes.remove(e)
    else: vl.material_override = override(kind, SET.get('depthNearM', .3), SET.get('depthFarM') or JOB.get('depthFar', 9)); shot(path, w, h); vl.material_override = None
    for o in hidden: o.hide_render = False
    [sc.world.node_tree.links.new(a, b) for a, b in links]; bg.inputs[0].default_value, bg.inputs[1].default_value = old; c.samples, c.use_denoising = keep; look('PHOTO')


def hide(pred, v=True):
    for o in bpy.context.scene.objects:
        if pred(o): o.hide_render = v


def main():
    t0 = time.time(); bpy.ops.wm.read_factory_settings(use_empty=True); progress(.02, 'Building the scene'); sc = bpy.context.scene; device = engine(); light = SET.get('lighting') if SET.get('lighting') in TIMES else 'DAYLIGHT'; SET['_lamps'] = TIMES[light][4] * float(SET.get('lampIntensity') if SET.get('lampIntensity') is not None else 1); bias = world(light); paint = mat('trim', 'plaster', tint='#f3f1ec', rough=.4, bump=.1); ceil = mat('ceiling', 'plaster', tint='#f5f3ee', rough=.95, bump=.2); frame = mat('black', color='#191919', metal=.6, rough=.38); ext = mat('ext', 'plaster', tint='#dcd6cb', rough=.9)
    clay = mat('clay', color='#d9d5ce', rough=.85) if SET.get('clay') else None
    for p in JOB['parts']:
        t = p['tok']; m = surface(p.get('style'), p.get('finish'), 'floor' if t == 'FLOOR' else 'wall') if t in ('FLOOR', 'WALL') else {'TRIM': paint, 'CEILING': ceil, 'FRAME': frame, 'PANE': pane(), 'SILL': mat('marble', 'marble', rough=.14, coat=.3), 'EXTERIOR': ext}[t]; o = prism(p, m); o['room'] = p.get('room') or ''; o['roof'] = 1 if t == 'CEILING' or p.get('roof') else 0; o['tok'] = t; o['top'] = p['z1']
    for it in JOB['furniture']: rug(it) if it['type'] == 'RUG' else furniture(it)
    for d in JOB['doors']: door(d)
    for c in JOB['curtains']: curtain(c)
    for a in JOB['art']: art(a)
    for x, y, z in JOB['downlights']: downlight(x, y, z, SET['_lamps'] if light not in ('DAYLIGHT', 'OVERCAST', 'GOLDEN_HOUR') else SET['_lamps'] * .8)
    bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=120); world_uv(bm); g = mesh_object('ground', bm, mat('ground', color='#77746a', rough=1)); g.location.z = -.30 - JOB.get('groundDrop', 0); portals()
    if clay: bpy.context.view_layer.material_override = None; [setattr(s, 'material', clay) for o in sc.objects if o.type == 'MESH' and o.name.split('.')[0] not in ('PANE', 'sheer', 'dl') and ':GLASS' not in o.name and ':EMISSIVE' not in o.name for s in o.material_slots]
    log('built', len(sc.objects), 'objects in', round(time.time() - t0, 1), 's on', device); outs = JOB['outputs']; done = []; progress(.08, 'Lighting the scene')
    for i, q in enumerate(outs):
        k = q['kind']; w, h = q['width'], q['height']; base = .08 + .9 * i / len(outs); progress(base, q.get('label') or 'Rendering'); ts = time.time(); look('PHOTO')
        if k == 'GLB':
            for o in list(sc.objects):
                if o.type == 'LIGHT' or o.name.startswith(('ground', 'sheer')): bpy.data.objects.remove(o)
            for im in bpy.data.images:
                if im.size[0] > 1024: im.scale(1024, max(1, round(1024 * im.size[1] / im.size[0])))
            bpy.ops.export_scene.gltf(filepath=q['path'], export_format='GLB', export_yup=True, export_apply=True, export_lights=False, export_cameras=False, export_image_format='JPEG', export_jpeg_quality=80)
        elif k == 'PANORAMA':
            c = q['camera']; o = camera(c, w, h); o.data.type = 'PANO'
            try: o.data.panorama_type = 'EQUIRECTANGULAR'
            except AttributeError: o.data.cycles.panorama_type = 'EQUIRECTANGULAR'
            sc.view_settings.exposure = meter(w, h, bias); shot(q['path'], w, h, q.get('format', 'JPEG'))
        elif k == 'WALKTHROUGH':
            cy = sc.cycles; cy.max_bounces = 6; cy.diffuse_bounces = 4; cy.glossy_bounces = 3; cy.transparent_max_bounces = 12; cy.adaptive_threshold = max(.06, cy.adaptive_threshold)
            if SET['_lamps'] < .3 and hasattr(cy, 'use_light_tree'): cy.use_light_tree = False
            if hasattr(cy, 'denoising_prefilter'): cy.denoising_prefilter = 'FAST'
            fr = q['frames']; cuts = 'shot' in fr[0]; ks = sorted({0, len(fr) - 1, *range(0, len(fr), 24)}) if not cuts else [(lambda g: g[len(g) // 2])([j for j, f in enumerate(fr) if f['shot'] == n]) for n in sorted({f['shot'] for f in fr})]; ev = []; wb = []
            for j in ks: camera(fr[j], w, h); ev.append(meter(w, h, bias, cuts or j == 0)); wb.append(getattr(sc.view_settings, 'white_balance_temperature', 0)); progress(base + .04 * len(ev) / len(ks), 'Measuring light along the route')
            ev = ev if cuts else np.convolve(np.pad(ev, 1, mode='edge'), [.25, .5, .25], 'valid')
            for j, c in enumerate(fr):
                f = os.path.join(q['path'], f'{j:05d}.jpg')
                if os.path.exists(f): continue
                camera(c, w, h); sc.view_settings.exposure = float(ev[c['shot']] if cuts else np.interp(j, ks, ev))
                if cuts and wb[0]: sc.view_settings.white_balance_temperature = wb[c['shot']]
                sc.cycles.seed = 7; shot(f, w, h, 'JPEG'); progress(base + .04 + (.86 / len(outs)) * (j + 1) / len(fr), f'Frame {j + 1} of {len(fr)}')
        elif k in ('DOLLHOUSE', 'TOP_PLAN'):
            hide(lambda o: o.get('roof') == 1 or o.name.startswith(('dl', 'rod'))); cut = q.get('cut')
            c = q['camera']; o = camera(c, w, h)
            if k == 'TOP_PLAN': o.data.type = 'ORTHO'; o.data.ortho_scale = c['ortho']; o.rotation_euler = (0, 0, 0); o.data.shift_y = 0
            film = sc.render.film_transparent; bgm = mat('studio-floor', color='#efece6', rough=1); g.data.materials[0] = bgm; bg = next(n for n in sc.world.node_tree.nodes if n.type == 'BACKGROUND'); [sc.world.node_tree.links.remove(l) for l in list(sc.world.node_tree.links) if l.to_node == bg]; bg.inputs[0].default_value = (*lin('#f3efe8'), 1); bg.inputs[1].default_value = 1.0
            for o2 in [x for x in sc.objects if x.type == 'LIGHT' and x.data.type != 'SUN']: o2.hide_render = True
            for s in [x for x in sc.objects if x.type == 'LIGHT' and x.data.type == 'SUN']: s.data.energy = 2.6; s.data.angle = math.radians(6)
            sc.view_settings.exposure = meter(w, h, .55, False); shot(q['path'], w, h, q.get('format', 'PNG'))
        elif k in ('DEPTH', 'NORMAL', 'MATERIAL_ID'): camera(q['camera'], w, h); data_pass(k, q['path'], w, h)
        else: camera(q['camera'], w, h); sc.view_settings.exposure = meter(w, h, bias); shot(q['path'], w, h, q.get('format', 'PNG'))
        done.append({'kind': k, 'seconds': round(time.time() - ts, 1), 'exposure': round(sc.view_settings.exposure, 2)}); log('done', k, done[-1])
    json.dump({'device': device, 'blender': bpy.app.version_string, 'samples': SET['_samples'], 'outputs': done, 'seconds': round(time.time() - t0, 1)}, open(JOB['report'], 'w')); progress(.99, 'Finishing')


if __name__ == '__main__': main()
