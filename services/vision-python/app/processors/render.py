"""Photoreal rendering of the measured model with Blender Cycles (path tracing, no generative AI).

Modes: STILL, CLAY, PANORAMA, WALKTHROUGH, DOLLHOUSE, TOP_PLAN, DEPTH, NORMAL, MATERIAL_ID, GLB.
A job either returns the picture that was asked for or fails with the reason. It never substitutes
a floor plan for a render, which the first version did silently.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from ..render_engine.job import MODES, prepare
from ..storage import get_bytes, put_bytes

LOGGER = logging.getLogger('propertytour360-vision.render')
SCENE = Path(__file__).resolve().parent.parent / 'render_engine' / 'scene.py'
ALIASES = {'IMAGE': 'STILL', 'PHOTO': 'STILL', 'PANORAMA_360': 'PANORAMA', 'VIDEO': 'WALKTHROUGH'}
LIMITS = {'STILL': 1800, 'WALKTHROUGH': 6 * 3600}
_SLOT = threading.Semaphore(max(1, int(os.getenv('RENDER_CONCURRENCY', '1'))))  # Cycles uses every core; queue instead of thrashing
_PROGRESS: dict[str, tuple[Path, float]] = {}
_RUNNING: dict[str, subprocess.Popen] = {}
_CANCELLED: set[str] = set()


def render_progress(job_id: str) -> dict[str, Any] | None:
    entry = _PROGRESS.get(job_id)
    if not entry: return None
    try: return json.loads(entry[0].read_text())
    except (OSError, ValueError): return {'progress': 0.0, 'note': 'Waiting for the renderer'}


def cancel_render(job_id: str) -> bool:
    if job_id not in _PROGRESS: return False
    _CANCELLED.add(job_id); proc = _RUNNING.get(job_id)
    if proc and proc.poll() is None:
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    return True


def _fetcher(tmp: Path):
    cache: dict[str, Path | None] = {}
    def fetch(kind: str, ref: dict[str, Any] | None) -> Path | None:
        if not isinstance(ref, dict) or not ref.get('bucket') or not ref.get('objectKey'): return None
        key = f"{ref['bucket']}/{ref['objectKey']}"
        if key not in cache:
            suffix = Path(str(ref['objectKey'])).suffix.lower()
            allowed = {'.glb'} if kind == 'model' else {'.png', '.jpg', '.jpeg', '.webp'}
            try:
                if suffix not in allowed: raise ValueError(f'unsupported file type {suffix}')
                path = tmp / f'res-{len(cache)}{suffix}'; path.write_bytes(get_bytes(str(ref['bucket']), str(ref['objectKey']))); cache[key] = path
            except Exception as exc:  # noqa: BLE001 - one missing supplier file must not lose the render
                LOGGER.warning('Catalogue file %s could not be used: %s', key, exc); cache[key] = None
        return cache[key]
    return fetch


def _encode(frames: Path, fps: int, out: Path) -> None:
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg: raise RuntimeError('ffmpeg is not installed, so the walkthrough frames cannot be joined into a video')
    r = subprocess.run([ffmpeg, '-v', 'error', '-y', '-framerate', str(fps), '-i', str(frames / '%05d.jpg'), '-c:v', 'libx264', '-crf', '17', '-preset', 'slow', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-vf', 'scale=out_color_matrix=bt709', '-movflags', '+faststart', str(out)], capture_output=True, timeout=3600)
    if r.returncode: raise RuntimeError('Video encoding failed: ' + r.stderr.decode(errors='ignore')[-400:])


def render_files(model: dict[str, Any], settings: dict[str, Any], modes: list[str], folder: Path, resources: dict[str, Any] | None = None, job_id: str = '') -> tuple[dict[str, Path], dict[str, Any]]:
    """Render `modes` from one scene and one camera; returns a file per mode plus the render report."""
    blender = shutil.which(os.getenv('BLENDER_EXECUTABLE', 'blender'))
    if not blender: raise RuntimeError('Blender is not installed in the vision service, so nothing can be rendered. Rebuild the vision image.')
    job = prepare(model, settings, folder, modes, _fetcher(folder), resources); progress = folder / 'progress.json'; job['progressFile'] = str(progress); files: dict[str, Path] = {}
    for mode, out in zip(modes, job['outputs']):
        path = folder / f"out-{mode.lower()}{'' if mode == 'WALKTHROUGH' else '.glb' if mode == 'GLB' else '.jpg' if out.get('format') == 'JPEG' else '.png'}"; files[mode] = path; out['path'] = str(path)
        if mode == 'WALKTHROUGH': path.mkdir(exist_ok=True)
    spec = folder / 'job.json'; spec.write_text(json.dumps(job)); log_path = folder / 'blender.log'
    limit = int(settings.get('timeoutSeconds') or max(LIMITS.get(m, 1800) for m in modes))
    proc: subprocess.Popen | None = None
    if job_id: _PROGRESS[job_id] = (progress, time.time())
    try:
        with _SLOT, log_path.open('wb') as log:
            if job_id in _CANCELLED: raise RuntimeError('Cancelled')
            proc = subprocess.Popen([blender, '--background', '--factory-startup', '--python-exit-code', '3', '--python', str(SCENE), '--', str(spec)], stdout=log, stderr=subprocess.STDOUT, start_new_session=True); _RUNNING[job_id or str(proc.pid)] = proc
            try: code = proc.wait(timeout=limit)
            except subprocess.TimeoutExpired as exc:
                os.killpg(proc.pid, signal.SIGKILL); proc.wait(); raise RuntimeError(f'The render was stopped after {limit // 60} minutes. Choose a smaller size or a lower quality.') from exc
        if job_id in _CANCELLED: raise RuntimeError('Cancelled')
        tail = '\n'.join(line for line in log_path.read_text(errors='ignore').splitlines()[-60:] if line.strip())
        report_file = Path(job['report'])
        if code or not report_file.exists(): LOGGER.error('Blender failed\n%s', tail); raise RuntimeError('The renderer stopped unexpectedly: ' + tail[-900:])
        report = {**json.loads(report_file.read_text()), 'roomId': job['roomId'], 'roomName': job['roomName'], 'skippedObjects': job['skipped']}; report['camera'] = job['outputs'][0].get('camera')
        if 'WALKTHROUGH' in modes:
            i = modes.index('WALKTHROUGH'); video = folder / 'walkthrough.mp4'; _encode(files['WALKTHROUGH'], job['outputs'][i]['fps'], video); files['WALKTHROUGH'] = video; report['durationSeconds'] = round(len(job['outputs'][i]['frames']) / job['outputs'][i]['fps'], 1)
        missing = [m for m, p in files.items() if not p.exists()]
        if missing: raise RuntimeError(f"The renderer produced no file for {', '.join(missing)}")
        return files, report
    finally:
        _PROGRESS.pop(job_id, None); _CANCELLED.discard(job_id)
        if proc: _RUNNING.pop(job_id or str(proc.pid), None)


def render_scene(payload: dict[str, Any]) -> dict[str, Any]:
    bucket, key = str(payload['outputBucket']), str(payload['outputKey']); model = payload.get('model')
    if not isinstance(model, dict) or not model.get('rooms'): raise ValueError('This project has no rooms yet. Complete the room outline before rendering.')
    settings = dict(payload.get('settings') or {}); mode = str(settings.get('renderMode') or 'STILL').upper(); mode = ALIASES.get(mode, mode)
    if mode not in MODES: raise ValueError(f"Unknown render mode {mode}. Use one of: {', '.join(MODES)}")
    with tempfile.TemporaryDirectory(prefix='pt360-render-') as tmp:
        files, report = render_files(model, settings, [mode], Path(tmp), payload.get('resources'), str(payload.get('jobId') or '')); path = files[mode]; data = path.read_bytes()
    mime = {'.mp4': 'video/mp4', '.jpg': 'image/jpeg', '.glb': 'model/gltf-binary'}.get(path.suffix, 'image/png'); put_bytes(bucket, key, data, mime)
    return {'outputBucket': bucket, 'outputKey': key, 'mimeType': mime, 'sizeBytes': len(data), 'renderMode': mode, 'requestedRenderMode': mode, 'engine': 'BLENDER_CYCLES', 'synthetic': False, 'pathTraced': True, 'report': report, 'settings': {k: v for k, v in settings.items() if k != 'camera'}}
