"""Scaled architectural plan drawings from the canonical model: SVG, PDF, DXF, PNG and JPEG.

Orientation: the model is right-handed with Y up, so seen from above X runs right and Z runs *down*
the page. Drawing Z upwards mirrors the flat (doors swap sides); every sheet here keeps it downwards,
and DXF, whose own Y axis points up, stores -Z.
"""
from __future__ import annotations

import io
from datetime import date
from math import atan2, cos, degrees, hypot, pi, sin
from typing import Any
from xml.sax.saxutils import escape

from shapely.geometry import Polygon

from ..render_engine import geometry
from ..render_engine.cameras import items

INK = '#17233b'; SOFT = '#64748b'; FLOOR = '#f7f3ea'; WET = '#e8eef2'; FURN = '#9aa3b2'


def drawing(model: dict[str, Any], furniture: bool = True) -> dict[str, Any]:
    """Backend-neutral primitives in metres, Y down the page."""
    built = geometry.build(model); rooms, openings = built['rooms'], built['openings']; P: list[tuple] = []; f = lambda p: (p[0], -p[1])
    for r in rooms: P.append(('poly', [f(p) for p in r.pts], WET if r.wet else FLOOR, None, 0, 'FLOOR'))
    if furniture:
        for r in rooms:
            for o, foot, top, base in items(r):
                rug = str(o.get('type')) == 'RUG'; pts = [f(p) for p in list(foot.exterior.coords)[:4]]; name = str(o.get('name') or '').lower(); round_ = 'round' in name or 'coffee' in name or str(o.get('type')) in ('PLANT', 'LAMP') or 'stool' in name
                c = f(foot.centroid.coords[0])
                if round_ and not rug: P.append(('circle', c, min(float(o['size'][0]), float(o['size'][1])) / 2, None if base > 1 else '#ffffff', FURN, .012, 'FURNITURE'))
                else: P.append(('poly', pts, None if rug else '#ffffff', FURN, .012, 'FURNITURE'))
                if str(o.get('type')) in ('SOFA', 'BED', 'CHAIR'): # a line at the back shows which way it faces
                    a, b, c2, d = pts; k = .16 if str(o.get('type')) != 'BED' else .24; m = lambda p, q, t: (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t); depth = hypot(b[0] - c2[0], b[1] - c2[1]) or 1; t = 1 - min(.45, k / depth * (1.2 if str(o.get('type')) != 'BED' else 2.2)); P.append(('line', m(a, d, t), m(b, c2, t), FURN, .012, 'FURNITURE'))
    for p in built['parts']:
        if p['tok'] in ('WALL', 'EXTERIOR') and not p.get('roof') and p['z0'] < 1.2 < p['z1'] + .4 and p['z1'] > 1.3: P.append(('poly', [f(q) for q in p['foot']], INK, INK, .004, 'WALLS'))
    for o in openings:
        a, b, n = f(o.a), f(o.b), (o.inward[0], -o.inward[1]); u = ((b[0] - a[0]) / o.width, (b[1] - a[1]) / o.width); t = .055 if o.exterior else .055; out = .11 if o.exterior else .055
        if o.kind == 'WINDOW':
            q = [(a[0] + n[0] * t, a[1] + n[1] * t), (b[0] + n[0] * t, b[1] + n[1] * t), (b[0] - n[0] * out, b[1] - n[1] * out), (a[0] - n[0] * out, a[1] - n[1] * out)]; P.append(('poly', q, '#ffffff', INK, .012, 'WINDOWS')); P.append(('line', a, b, INK, .012, 'WINDOWS'))
        elif o.kind == 'DOOR':
            right = 'RIGHT' in o.swing.upper(); outw = 'OUT' in o.swing.upper(); h, e, d = (b, a, (-u[0], -u[1])) if right else (a, b, u); s = -1 if outw else 1; tip = (h[0] + n[0] * o.width * s, h[1] + n[1] * o.width * s); P.append(('line', h, tip, INK, .03, 'DOORS')); a0 = atan2(d[1], d[0]); a1 = atan2(n[1] * s, n[0] * s); w = (a1 - a0 + pi) % (2 * pi) - pi
            P.append(('path', [(h[0] + cos(a0 + w * i / 16) * o.width, h[1] + sin(a0 + w * i / 16) * o.width) for i in range(17)], SOFT, .010, 'DOORS'))
    for r in rooms:
        x0, y0, x1, y1 = r.inner.bounds; c = r.poly.representative_point() if not r.poly.contains(r.poly.centroid) else r.poly.centroid; c = f(c.coords[0]); size = min(.22, max(.11, (x1 - x0) / 13)); P.append(('text', c, r.name, size, INK, 0, 'TEXT', True)); P.append(('text', (c[0], c[1] + size * 1.25), f'{r.poly.area:.1f} m²  ·  h {r.height:.2f} m', size * .68, SOFT, 0, 'TEXT', False))
        for i, a in enumerate(r.pts): # internal dimensions, written just inside each wall
            b = r.pts[(i + 1) % len(r.pts)]; L = hypot(b[0] - a[0], b[1] - a[1])
            if L < .7: continue
            n = (-(b[1] - a[1]) / L, (b[0] - a[0]) / L); m = f(((a[0] + b[0]) / 2 + n[0] * .19, (a[1] + b[1]) / 2 + n[1] * .19)); ang = degrees(atan2(-(b[1] - a[1]), b[0] - a[0])); ang = ang - 180 if ang > 90 else ang + 180 if ang <= -90 else ang; P.append(('text', m, f'{L:.2f}', .115, SOFT, ang, 'DIMENSIONS', False))
    x0, y0, x1, y1 = geometry.bounds(rooms); return {'items': P, 'bounds': (x0 - .3, -y1 - .3, x1 + .3, -y0 + .3), 'area': sum(r.poly.area for r in rooms), 'status': str((model.get('metadata') or {}).get('verificationStatus') or 'DESIGNER REVIEW REQUIRED').replace('_', ' ').title(), 'rooms': len(rooms)}


def svg(model: dict[str, Any]) -> bytes:
    d = drawing(model); x0, y0, x1, y1 = d['bounds']; k = 110; W, H = (x1 - x0) * k, (y1 - y0) * k + 74; X = lambda p: ((p[0] - x0) * k, (p[1] - y0) * k); out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}" font-family="Helvetica,Arial,sans-serif"><rect width="100%" height="100%" fill="#fff"/>']; layer = None
    for q in d['items']:
        lay = q[6] if q[0] in ('circle', 'text') else q[5] if q[0] != 'path' else q[4]
        if lay != layer: out.append(('</g>' if layer else '') + f'<g id="{lay.lower()}">'); layer = lay
        if q[0] == 'poly': out.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width="%.2f" stroke-linejoin="round"/>' % (' '.join('%.1f,%.1f' % X(p) for p in q[1]), q[2] or 'none', q[3] or 'none', q[4] * k))
        elif q[0] == 'line': a, b = X(q[1]), X(q[2]); out.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{q[3]}" stroke-width="{q[4] * k:.2f}"/>')
        elif q[0] == 'circle': c = X(q[1]); out.append(f'<circle cx="{c[0]:.1f}" cy="{c[1]:.1f}" r="{q[2] * k:.1f}" fill="{q[3] or "none"}" stroke="{q[4]}" stroke-width="{q[5] * k:.2f}"/>')
        elif q[0] == 'path': out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%.2f"/>' % (' '.join('%.1f,%.1f' % X(p) for p in q[1]), q[2], q[3] * k))
        else: c = X(q[1]); out.append(f'<text x="{c[0]:.1f}" y="{c[1]:.1f}" text-anchor="middle" dominant-baseline="middle" font-size="{q[3] * k:.1f}" fill="{q[4]}"{" font-weight=\"700\"" if q[7] else ""}{f" transform=\"rotate({q[5]:.1f} {c[0]:.1f} {c[1]:.1f})\"" if q[5] else ""}>{escape(q[2])}</text>')
    y = H - 34; out.append(f'</g><g><line x1="30" y1="{y}" x2="{30 + 2 * k}" y2="{y}" stroke="{INK}" stroke-width="3"/><line x1="30" y1="{y - 6}" x2="30" y2="{y + 6}" stroke="{INK}" stroke-width="2"/><line x1="{30 + 2 * k}" y1="{y - 6}" x2="{30 + 2 * k}" y2="{y + 6}" stroke="{INK}" stroke-width="2"/><text x="{40 + 2 * k}" y="{y + 5}" font-size="14" fill="{INK}">2 m</text><text x="{W - 30:.0f}" y="{y + 5}" text-anchor="end" font-size="13" fill="{SOFT}">{d["area"]:.1f} m² · {escape(d["status"])} · Check dimensions on site before ordering</text></g></svg>'); return ''.join(out).encode()


def raster(model: dict[str, Any], fmt: str = 'PNG', width: int = 2400) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    d = drawing(model); x0, y0, x1, y1 = d['bounds']; S = 2; k = min(width / (x1 - x0), 2400 / (y1 - y0)) * S; foot = int(70 * S); W, H = int((x1 - x0) * k), int((y1 - y0) * k) + foot; im = Image.new('RGB', (W, H), '#fff'); g = ImageDraw.Draw(im); X = lambda p: ((p[0] - x0) * k, (p[1] - y0) * k)
    def font(sz, bold=False):
        for n in (('DejaVuSans-Bold.ttf', 'LiberationSans-Bold.ttf') if bold else ('DejaVuSans.ttf', 'LiberationSans-Regular.ttf')):
            try: return ImageFont.truetype(n, max(8, int(sz)))
            except OSError: continue
        return ImageFont.load_default(max(8, int(sz)))
    for q in d['items']:
        if q[0] == 'poly': pts = [X(p) for p in q[1]]; q[2] and g.polygon(pts, fill=q[2]); q[3] and g.line(pts + pts[:1], fill=q[3], width=max(1, int(q[4] * k)), joint='curve')
        elif q[0] == 'line': g.line([X(q[1]), X(q[2])], fill=q[3], width=max(1, int(q[4] * k)))
        elif q[0] == 'circle': c = X(q[1]); r = q[2] * k; g.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=q[3], outline=q[4], width=max(1, int(q[5] * k)))
        elif q[0] == 'path': g.line([X(p) for p in q[1]], fill=q[2], width=max(1, int(q[3] * k)), joint='curve')
        else:
            ft = font(q[3] * k * .92, q[7]); c = X(q[1])
            if abs(q[5]) > 1: b = g.textbbox((0, 0), q[2], font=ft); t = Image.new('L', (b[2] + 8, b[3] + 8), 0); ImageDraw.Draw(t).text((4, 4), q[2], fill=255, font=ft); t = t.rotate(-q[5], expand=True, resample=Image.BICUBIC); im.paste(q[4], (int(c[0] - t.width / 2), int(c[1] - t.height / 2)), t)
            else: g.text(c, q[2], fill=q[4], font=ft, anchor='mm')
    y = H - foot // 2; g.line([(40, y), (40 + 2 * k, y)], fill=INK, width=3 * S); g.text((52 + 2 * k, y), '2 m', fill=INK, font=font(17 * S), anchor='lm'); g.text((W - 40, y), f"{d['area']:.1f} m² · {d['status']} · Check dimensions on site before ordering", fill=SOFT, font=font(14 * S), anchor='rm'); im = im.resize((W // S, H // S), Image.LANCZOS); b = io.BytesIO(); im.save(b, 'JPEG' if fmt.upper() in ('JPEG', 'JPG') else 'PNG', quality=93); return b.getvalue()


def pdf(model: dict[str, Any], title: str = 'Floor plan') -> bytes:
    """Vector A3 or A4 sheet at a true architectural scale, so it can be measured with a scale ruler."""
    from reportlab.lib.pagesizes import A3, A4, landscape, portrait
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    d = drawing(model); x0, y0, x1, y1 = d['bounds']; w, h = x1 - x0, y1 - y0; best = None
    for size, nm in ((A4, 'A4'), (A3, 'A3')):
        for orient in (landscape, portrait):
            W, H = orient(size)
            for sc in (20, 25, 50, 75, 100, 150, 200, 250, 500):
                if w * 1000 / sc * mm <= W - 24 * mm and h * 1000 / sc * mm <= H - 46 * mm:
                    if best is None or sc < best[0]: best = (sc, W, H, nm)
                    break
    sc, W, H, nm = best or (500, *landscape(A3), 'A3'); k = 1000 / sc * mm; ox = (W - w * k) / 2; oy = H - 14 * mm - max(0, (H - 46 * mm - h * k) / 2); X = lambda p: (ox + (p[0] - x0) * k, oy - (p[1] - y0) * k); b = io.BytesIO(); c = canvas.Canvas(b, pagesize=(W, H)); c.setTitle(title); c.setLineJoin(1)
    def shape(pts, fill, stroke, lw, close=True):
        p = c.beginPath(); p.moveTo(*X(pts[0])); [p.lineTo(*X(q)) for q in pts[1:]]; close and p.close()
        if fill: c.setFillColor(fill)
        if stroke: c.setStrokeColor(stroke); c.setLineWidth(max(.25, lw * k))
        c.drawPath(p, stroke=bool(stroke), fill=bool(fill))
    for q in d['items']:
        if q[0] == 'poly': shape(q[1], q[2], q[3], q[4])
        elif q[0] == 'line': shape([q[1], q[2]], None, q[3], q[4], False)
        elif q[0] == 'path': shape(q[1], None, q[2], q[3], False)
        elif q[0] == 'circle': c.setStrokeColor(q[4]); c.setLineWidth(max(.25, q[5] * k)); q[3] and c.setFillColor(q[3]); c.circle(*X(q[1]), q[2] * k, stroke=1, fill=bool(q[3]))
        else: c.saveState(); c.translate(*X(q[1])); c.rotate(-q[5]); fs = max(4.5, q[3] * k); c.setFont('Helvetica-Bold' if q[7] else 'Helvetica', fs); c.setFillColor(q[4]); c.drawCentredString(0, -fs * .34, q[2].encode('latin-1', 'replace').decode('latin-1')); c.restoreState()
    c.setStrokeColor(INK); c.setLineWidth(.8); c.line(12 * mm, 24 * mm, W - 12 * mm, 24 * mm); c.setFillColor(INK); c.setFont('Helvetica-Bold', 11); c.drawString(12 * mm, 17 * mm, title[:70].encode('latin-1', 'replace').decode('latin-1')); c.setFont('Helvetica', 8); c.setFillColor(SOFT); c.drawString(12 * mm, 12 * mm, f"Scale 1:{sc} at {nm}  ·  {d['rooms']} rooms, {d['area']:.1f} m²  ·  {d['status']}  ·  {date.today().isoformat()}"); c.drawString(12 * mm, 8 * mm, 'Concept drawing. Check every dimension on site before ordering, fabrication or structural work.')
    bx = W - 12 * mm - 2 * k; c.setStrokeColor(INK); c.setLineWidth(1.6); c.line(bx, 14 * mm, bx + 2 * k, 14 * mm); c.setFillColor(INK); c.drawCentredString(bx + k, 16 * mm, '2 m'); c.save(); return b.getvalue()


def dxf(model: dict[str, Any]) -> bytes:
    """R12 DXF in metres with one layer per element type; readable by AutoCAD, BricsCAD, SketchUp and Revit."""
    d = drawing(model); L = ['0', 'SECTION', '2', 'HEADER', '9', '$ACADVER', '1', 'AC1009', '9', '$INSUNITS', '70', '6', '0', 'ENDSEC', '0', 'SECTION', '2', 'TABLES', '0', 'TABLE', '2', 'LAYER', '70', '7']
    for n, col in (('WALLS', 7), ('DOORS', 1), ('WINDOWS', 5), ('FURNITURE', 8), ('TEXT', 3), ('DIMENSIONS', 2), ('FLOOR', 9)): L += ['0', 'LAYER', '2', n, '70', '0', '62', str(col), '6', 'CONTINUOUS']
    L += ['0', 'ENDTAB', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES']; v = lambda x: f'{x + 0:.4f}'
    def poly(pts, lay, closed):
        L.extend(['0', 'POLYLINE', '8', lay, '66', '1', '70', '1' if closed else '0'])
        for x, y in pts: L.extend(['0', 'VERTEX', '8', lay, '10', v(x), '20', v(-y), '30', '0.0'])
        L.extend(['0', 'SEQEND', '8', lay])
    for q in d['items']:
        if q[0] == 'poly': poly(q[1], q[5], True)
        elif q[0] == 'path': poly(q[1], q[4], False)
        elif q[0] == 'line': L += ['0', 'LINE', '8', q[5], '10', v(q[1][0]), '20', v(-q[1][1]), '30', '0.0', '11', v(q[2][0]), '21', v(-q[2][1]), '31', '0.0']
        elif q[0] == 'circle': L += ['0', 'CIRCLE', '8', q[6], '10', v(q[1][0]), '20', v(-q[1][1]), '30', '0.0', '40', v(q[2])]
        else: L += ['0', 'TEXT', '8', q[6], '10', v(q[1][0]), '20', v(-q[1][1]), '30', '0.0', '40', v(q[3]), '1', q[2].replace('²', '2').replace('·', '-').encode('ascii', 'replace').decode(), '50', v(-q[5]), '72', '1', '11', v(q[1][0]), '21', v(-q[1][1]), '31', '0.0', '73', '2']
    return ('\n'.join(L + ['0', 'ENDSEC', '0', 'EOF']) + '\n').encode()
