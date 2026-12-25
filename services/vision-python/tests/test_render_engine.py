"""Geometry, framing and drawings for the path-traced renderer. Blender itself is only needed by the last test."""
import json
import shutil
from math import atan2, cos, hypot, pi, sin
from pathlib import Path

import numpy as np
import pytest
import trimesh
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from app.processors import plan_drawing, room_shell
from app.render_engine import cameras, geometry
from app.render_engine.job import ASSETS, asset_id, prepare, studio_camera

FLAT = json.loads((Path(__file__).parent / "fixtures" / "demo_flat.json").read_text())


@pytest.fixture(scope="module")
def built():
    return geometry.build(FLAT)


def test_plan_to_render_space_is_a_rotation_never_a_mirror():
    # canonical (x right, z toward the viewer, y up) -> render (x, -z, y): determinant must stay +1
    (ax, ay), (bx, by) = geometry.to_render([1, 0]), geometry.to_render([0, 1])
    m = np.array([[ax, 0, bx], [ay, 0, by], [0, 1, 0]])
    assert np.linalg.det(m) == pytest.approx(1)


def test_shared_doorways_are_cut_through_both_walls(built):
    doors = [o for o in built["openings"] if o.kind != "WINDOW" and len(o.rooms) == 2]
    assert len(doors) == 5
    walls = [p for p in built["parts"] if p["tok"] in ("WALL", "EXTERIOR") and p["z0"] < 1 < p["z1"]]
    for door in doors:
        gap = Point(door.centre).buffer(door.width * .4)
        assert all(Polygon(p["foot"]).intersection(gap).area < 1e-6 for p in walls)


def test_outer_walls_never_poke_into_a_neighbouring_room(built):
    for p in built["parts"]:
        if p["tok"] == "EXTERIOR" and not p.get("roof"):
            for room in built["rooms"]:
                assert Polygon(p["foot"]).intersection(room.inner).area < 1e-3, (p["wall"], room.name)


def test_rooms_are_sealed_except_at_openings(built):
    for room in built["rooms"]:  # just under the ceiling, above every door and window
        level = room.height - .02
        solid = unary_union([Polygon(p["foot"]).buffer(.002) for p in built["parts"] if p["tok"] == "WALL" and p["room"] == room.id and p["z0"] < level < p["z1"]])
        c = room.inner.representative_point()
        for i in range(72):
            a = i * pi / 36
            assert LineString([(c.x, c.y), (c.x + 30 * cos(a), c.y + 30 * sin(a))]).intersects(solid)


def test_cameras_stand_in_open_floor_and_see_the_furniture(built):
    for room in built["rooms"]:
        view = cameras.auto_views(room, built["openings"])[0]
        p = Point(view["x"], view["y"])
        if room.poly.contains(p):
            assert not any(f.contains(p) for o, f, top, base in cameras.items(room) if o["type"] != "RUG" and base < 1.2)
        if room.id in ("living", "master", "bed2"):
            hero = max(cameras.items(room), key=lambda t: cameras.HERO.get(t[0]["type"], 0))[1].centroid
            off = abs((atan2(hero.y - p.y, hero.x - p.x) - view["yaw"] + pi) % (2 * pi) - pi)
            assert off < view["fov"] / 2 * pi / 180


def test_walk_reaches_every_room_smoothly_without_crossing_walls(built):
    walk = cameras.plan_walk(built["rooms"], built["openings"], fps=24)
    seen = {r.id for r in built["rooms"] for f in walk if r.poly.contains(Point(f["x"], f["y"]))}
    assert seen == {r.id for r in built["rooms"]}
    walls = unary_union([Polygon(p["foot"]) for p in built["parts"] if p["tok"] in ("WALL", "EXTERIOR") and p["z0"] < 1.5 < p["z1"]])
    assert not LineString([(f["x"], f["y"]) for f in walk]).intersects(walls)
    assert max(hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(walk, walk[1:])) < .08
    assert max(abs(b["yaw"] - a["yaw"]) for a, b in zip(walk, walk[1:])) < .06


def test_film_shots_stay_clear_and_cover_every_room(built):
    film = cameras.plan_shots(built["rooms"], built["openings"], fps=24)
    assert {f["room"] for f in film} == {r.id for r in built["rooms"]}
    for room in built["rooms"]:
        blocks = [f for o, f, top, base in cameras.items(room) if o["type"] != "RUG" and base < 1.2 and top > .5]
        for f in film:
            if f["room"] == room.id: assert not any(b.contains(Point(f["x"], f["y"])) for b in blocks)
    for a, b in zip(film, film[1:]):
        if a["shot"] == b["shot"]: assert hypot(b["x"] - a["x"], b["y"] - a["y"]) < .03


def test_studio_camera_keeps_direction_and_verticals():
    cam = studio_camera({"px": 1, "py": 1.5, "pz": 2, "tx": 1, "ty": 1.5, "tz": -3, "fov": 50})
    assert (cam["x"], cam["y"], cam["z"]) == (1, -2, 1.5)  # looking toward -Z in the Studio is +Y here
    assert cam["yaw"] == pytest.approx(pi / 2) and cam["pitch"] == pytest.approx(0)


@pytest.mark.parametrize("item,expected", [
    ({"type": "TV_UNIT", "name": "TV console", "size": [1.8, .42, .55]}, "media_console"),
    ({"type": "TV_UNIT", "name": "TV console", "size": [2.05, .5, 1.54]}, "tv_unit"),
    ({"type": "LAMP", "name": "Table lamp", "size": [.35, .35, .7]}, "table_lamp"),
    ({"type": "LAMP", "name": "Floor lamp", "size": [.45, .45, 1.65]}, "floor_lamp"),
    ({"type": "CABINET", "name": "4-door wardrobe", "size": [1.66, .7, 2.2]}, "wardrobe"),
])
def test_products_map_to_models_of_the_right_kind(item, expected):
    assert asset_id(item) == expected


def test_every_bundled_model_is_metric_y_up_and_on_the_floor():
    for path in (ASSETS / "models").glob("*.glb"):
        lo, hi = trimesh.load(path).bounds
        assert abs(lo[1]) < .01 and np.all(hi - lo < 3.2) and np.all(hi - lo > .1), path.name


def test_catalogue_files_are_used_and_missing_ones_do_not_break_the_job(tmp_path):
    glb = ASSETS / "models" / "chair.glb"
    def fetch(kind, ref): return glb if kind == "model" and ref and ref["objectKey"] == "ok.glb" else None
    res = {"objects": {"living-obj-0": {"bucket": "b", "objectKey": "ok.glb"}, "living-obj-2": {"bucket": "b", "objectKey": "gone.glb"}}}
    job = prepare(FLAT, {"roomId": "living"}, tmp_path, ["STILL"], fetch, res)
    by = {f["id"]: f for f in job["furniture"]}
    assert by["living-obj-0"]["path"] == str(glb) and not by["living-obj-0"].get("bundled")
    assert by["living-obj-2"]["bundled"]


def test_exported_shell_stands_upright_and_is_not_mirrored():
    glb, _, _ = room_shell.room_shell_bytes(FLAT)
    scene = trimesh.load(trimesh.util.wrap_as_stream(glb), file_type="glb")
    lo, hi = scene.bounds
    assert hi[1] - lo[1] == pytest.approx(3.05, abs=.1)  # height is on Y
    assert hi[0] == pytest.approx(11.65, abs=.1) and hi[2] == pytest.approx(8.65, abs=.1)


def test_drawings_keep_the_plan_the_same_way_round_as_the_3d_model():
    items = plan_drawing.drawing(FLAT)["items"]
    at = {i[2]: i[1] for i in items if i[0] == "text"}
    assert at["Living & Dining"][1] < at["Bedroom 2"][1]  # smaller Z is further up the sheet
    lines = plan_drawing.dxf(FLAT).decode().split("\n")
    dxf_y = lambda name: float(lines[lines.index(name) - 6])  # DXF Y points up, so the order flips back
    assert dxf_y("Living & Dining") > dxf_y("Bedroom 2")
    assert plan_drawing.pdf(FLAT)[:4] == b"%PDF"


def test_unknown_room_and_mode_are_refused(tmp_path):
    with pytest.raises(ValueError, match="Unknown render mode"): prepare(FLAT, {}, tmp_path, ["NOPE"])
    with pytest.raises(ValueError, match="not in this design"): prepare(FLAT, {"roomIds": ["nope"]}, tmp_path, ["STILL"])


@pytest.mark.skipif(not shutil.which("blender"), reason="needs Blender")
def test_blender_renders_picture_and_exact_depth_from_one_camera(tmp_path):
    from PIL import Image
    from app.processors.render import render_files
    files, report = render_files(FLAT, {"roomId": "living", "width": 160, "height": 100, "samples": 16}, ["STILL", "DEPTH"], tmp_path)
    still, depth = (np.asarray(Image.open(files[k]).convert("L"), float) for k in ("STILL", "DEPTH"))
    assert still.shape == depth.shape == (100, 160)
    assert 60 < still.mean() < 215 and still.std() > 15  # exposed, not black, blown or blank
    assert depth.max() > 180 and len(np.unique(depth)) > 40
    assert report["skippedObjects"] == []
