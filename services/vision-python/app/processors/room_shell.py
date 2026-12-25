from __future__ import annotations

from io import BytesIO
from math import atan2, cos, hypot, sin
from typing import Any

import numpy as np
import trimesh
from shapely.geometry import Polygon

from ..storage import put_bytes


def _box_between(start: tuple[float, float], end: tuple[float, float], z_center: float, height: float, thickness: float) -> trimesh.Trimesh:
    sx, sy = start
    ex, ey = end
    length = hypot(ex - sx, ey - sy)
    if length <= 1e-6 or height <= 1e-6:
        raise ValueError("Wall segment has zero size")
    box = trimesh.creation.box(extents=(length, thickness, height))
    angle = atan2(ey - sy, ex - sx)
    transform = trimesh.transformations.euler_matrix(0.0, 0.0, angle)
    transform[:3, 3] = [(sx + ex) / 2.0, (sy + ey) / 2.0, z_center]
    box.apply_transform(transform)
    return box


def _point_on_wall(start: tuple[float, float], end: tuple[float, float], distance: float) -> tuple[float, float]:
    sx, sy = start
    ex, ey = end
    length = hypot(ex - sx, ey - sy)
    ratio = distance / max(length, 1e-9)
    return sx + (ex - sx) * ratio, sy + (ey - sy) * ratio


def _colour(value: Any, fallback: tuple[int, int, int] = (232, 228, 220)) -> tuple[int, int, int, int]:
    text = str(value or '').strip().lower()
    if text.startswith('#') and len(text) in {4, 7}:
        try:
            if len(text) == 4:
                text = '#' + ''.join(ch * 2 for ch in text[1:])
            return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16), 255
        except ValueError:
            pass
    palette = {
        'sage': (191, 202, 187), 'terracotta': (201, 128, 91), 'charcoal': (61, 68, 73),
        'walnut': (125, 85, 53), 'oak': (184, 137, 90), 'sand': (210, 185, 153),
        'blue': (72, 100, 122), 'marble': (240, 238, 232), 'white': (238, 234, 226),
        'concrete': (185, 177, 166), 'carpet': (185, 165, 142),
    }
    for key, rgb in palette.items():
        if key in text:
            return *rgb, 255
    return *fallback, 255


def _surface_colour(surface: Any, fallback_name: Any, fallback=(232, 228, 220)) -> tuple[int, int, int, int]:
    if isinstance(surface, dict):
        return _colour(surface.get('color') or surface.get('name') or fallback_name, fallback)
    return _colour(fallback_name, fallback)


def _paint(mesh: trimesh.Trimesh, rgba: tuple[int, int, int, int], roughness: float = 0.85, metallic: float = 0.0) -> None:
    # PBR material survives GLB export and makes server still/walkthrough output
    # match the Studio's design decisions far better than the old unmaterialed shell.
    try:
        mesh.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=np.array(rgba, dtype=np.uint8),
            roughnessFactor=float(roughness),
            metallicFactor=float(metallic),
        ))
    except Exception:
        mesh.visual.face_colors = np.tile(np.array(rgba, dtype=np.uint8), (len(mesh.faces), 1))


def _wall_meshes(wall: dict[str, Any], room_height: float) -> list[trimesh.Trimesh]:
    start = tuple(float(value) for value in wall["start"])
    end = tuple(float(value) for value in wall["end"])
    thickness = float(wall.get("thicknessM", 0.12))
    length = hypot(end[0] - start[0], end[1] - start[1])
    openings = sorted(wall.get("openings", []), key=lambda item: float(item["offsetM"]))

    last = 0.0
    meshes: list[trimesh.Trimesh] = []
    for opening in openings:
        offset = float(opening["offsetM"])
        width = float(opening["widthM"])
        height = float(opening["heightM"])
        bottom = float(opening.get("bottomM", opening.get("sillM", 0.0)))
        if offset < last - 1e-6 or offset + width > length + 1e-6:
            raise ValueError(f"Opening {opening.get('id')} is outside or overlaps another opening")

        if offset > last:
            a = _point_on_wall(start, end, last)
            b = _point_on_wall(start, end, offset)
            meshes.append(_box_between(a, b, room_height / 2.0, room_height, thickness))

        opening_start = _point_on_wall(start, end, offset)
        opening_end = _point_on_wall(start, end, offset + width)
        if bottom > 0:
            meshes.append(_box_between(opening_start, opening_end, bottom / 2.0, bottom, thickness))
        top_height = room_height - (bottom + height)
        if top_height > 1e-6:
            meshes.append(_box_between(opening_start, opening_end, bottom + height + top_height / 2.0, top_height, thickness))
        last = offset + width

    if last < length:
        a = _point_on_wall(start, end, last)
        meshes.append(_box_between(a, end, room_height / 2.0, room_height, thickness))
    return meshes


def _door_leaf(wall: dict[str, Any], opening: dict[str, Any], room_height: float) -> tuple[trimesh.Trimesh, tuple[float, float]]:
    start = tuple(float(value) for value in wall['start'])
    end = tuple(float(value) for value in wall['end'])
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = max(hypot(dx, dy), 1e-9)
    ux, uy = dx / length, dy / length
    width = min(float(opening.get('widthM', .9)), length)
    height = min(float(opening.get('heightM', 2.1)), room_height) * .98
    offset = float(opening.get('offsetM', 0))
    right = 'RIGHT' in str(opening.get('swing', '')).upper()
    out = 'OUT' in str(opening.get('swing', '')).upper()
    hinge_distance = offset + (width - .025 if right else .025)
    hx, hy = _point_on_wall(start, end, hinge_distance)
    leaf_width = max(.2, width * .96)
    # Back-end GLB uses Z-up. Rotate an ajar leaf around the vertical Z axis.
    base = .72 if right else -.72
    local_angle = base * (-1 if out else 1)
    wall_angle = atan2(dy, dx)
    angle = wall_angle + local_angle
    mesh = trimesh.creation.box(extents=(leaf_width, .042, height))
    # Local leaf centre lies half-width away from hinge.
    local_sign = -1 if right else 1
    cx = hx + cos(angle) * local_sign * leaf_width / 2
    cy = hy + sin(angle) * local_sign * leaf_width / 2
    transform = trimesh.transformations.euler_matrix(0, 0, angle)
    transform[:3, 3] = [cx, cy, height / 2]
    mesh.apply_transform(transform)
    return mesh, ((start[0]+ux*(offset+width/2)), (start[1]+uy*(offset+width/2)))


def build_room_shell_scene(model: dict[str, Any]) -> tuple[trimesh.Scene, list[dict[str, Any]]]:
    rooms = model.get("rooms", [])
    if not rooms:
        raise ValueError("Model must contain at least one room")

    scene = trimesh.Scene()
    room_summaries: list[dict[str, Any]] = []
    door_centres: list[tuple[float, float]] = []

    for room in rooms:
        room_id = str(room["id"])
        room_height = float(room["heightM"])
        polygon_points = [(float(x), float(y)) for x, y in room["floorPolygon"]]
        polygon = Polygon(polygon_points)
        if not polygon.is_valid or polygon.area <= 0.01:
            raise ValueError(f"Room {room_id} has an invalid floor polygon")

        floor = trimesh.creation.extrude_polygon(polygon, height=0.03)
        floor.apply_translation((0.0, 0.0, -0.03))
        _paint(floor, _surface_colour(room.get('floorSurface'), room.get('floorId') or 'Oak Wood', (184,137,90)), .65)
        scene.add_geometry(floor, node_name=f"{room_id}-floor")

        ceiling = trimesh.creation.extrude_polygon(polygon, height=0.02)
        ceiling.apply_translation((0.0, 0.0, room_height))
        _paint(ceiling, _colour('Warm White'), .92)
        scene.add_geometry(ceiling, node_name=f"{room_id}-ceiling")

        wall_count = 0
        for wall in room.get("walls", []):
            wall_colour = _surface_colour(wall.get('surface'), wall.get('material') or wall.get('materialId') or 'Warm White')
            for segment_index, mesh in enumerate(_wall_meshes(wall, room_height)):
                _paint(mesh, wall_colour, float((wall.get('surface') or {}).get('roughness', .9)) if isinstance(wall.get('surface'), dict) else .9)
                scene.add_geometry(mesh, node_name=f"{room_id}-{wall['id']}-{segment_index}")
                wall_count += 1
            for opening in wall.get('openings', []):
                if str(opening.get('type', '')).upper() != 'DOOR':
                    continue
                try:
                    leaf, centre = _door_leaf(wall, opening, room_height)
                    if any(hypot(centre[0]-other[0], centre[1]-other[1]) < .6 for other in door_centres):
                        continue
                    door_centres.append(centre)
                    _paint(leaf, _colour('Walnut'), .58)
                    scene.add_geometry(leaf, node_name=f"door-{opening.get('id','opening')}")
                except Exception:
                    continue

        object_count = 0
        for obj in room.get("objects", []):
            if obj.get('visible') is False:
                continue
            size = obj.get("size") or obj.get("dimensionsM") or [0.8, 0.8, 0.8]
            position = obj.get("position") or [0.0, 0.0]
            try:
                width, depth, object_height = [max(0.02, float(value)) for value in list(size)[:3]]
                px, py = float(position[0]), float(position[1])
                elevation = float(obj.get('elevationM') or 0)
                mesh = trimesh.creation.box(extents=(width, depth, object_height))
                rotation = float(obj.get('rotationY') or 0)
                transform = trimesh.transformations.euler_matrix(0, 0, -rotation)
                transform[:3, 3] = [px, py, elevation + object_height / 2]
                mesh.apply_transform(transform)
                _paint(mesh, _colour(obj.get('material') or obj.get('name'), (205,195,180)), .72)
                scene.add_geometry(mesh, node_name=f"{room_id}-object-{obj.get('id', object_count + 1)}")
                object_count += 1
            except Exception:
                continue

        room_summaries.append({
            "id": room_id,
            "name": room.get("name", room_id),
            "areaM2": round(float(polygon.area), 3),
            "heightM": room_height,
            "wallSegments": wall_count,
            "objects": object_count,
        })
    return scene, room_summaries


def room_shell_bytes(model: dict[str, Any]) -> tuple[bytes, list[dict[str, Any]], int]:
    scene, summaries = build_room_shell_scene(model)
    # Built with (x, z) on the floor and height on the third axis. glTF is Y-up, and the plan's second
    # axis is Z, so swap the last two axes. Exporting without this laid every model on its side.
    scene.apply_transform(np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=float))
    glb = scene.export(file_type="glb")
    if not isinstance(glb, (bytes, bytearray)):
        buffer = BytesIO(); glb.write(buffer); glb = buffer.getvalue()
    return bytes(glb), summaries, len(scene.geometry)


def generate_room_shell(payload: dict[str, Any]) -> dict[str, Any]:
    glb, room_summaries, geometry_count = room_shell_bytes(payload["model"])
    output_bucket = str(payload["outputBucket"])
    output_key = str(payload["outputKey"])
    put_bytes(output_bucket, output_key, glb, "model/gltf-binary")
    return {
        "outputBucket": output_bucket,
        "outputKey": output_key,
        "rooms": room_summaries,
        "geometryCount": geometry_count,
        "sizeBytes": len(glb),
        "quality": str(payload.get("quality", "GLB")),
        "warning": "Generated geometry is a design draft. Verify dimensions and structural changes before construction.",
    }
