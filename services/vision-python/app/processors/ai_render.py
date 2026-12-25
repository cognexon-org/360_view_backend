"""Photorealistic rendering by depth-conditioned diffusion.

Why this exists
---------------
``render.py`` path-traces the measured model and is the default: exact, repeatable
and honest about what was designed. This module is the optional extra for mood
images, when a client wants atmosphere rather than the specified products. It takes
two images from the *same camera* and hands them to a diffusion model:

  * a beauty pass  — what the room actually contains and roughly how it is lit
  * a depth pass   — exactly how far every surface is from the camera

The depth pass drives a ControlNet, which pins the generated image to the real
geometry. Without it the model invents walls; with it, a wall measured at 3.2 m
stays at 3.2 m and only the *surfaces* are repainted.

The decisive advantage over every SketchUp or AutoCAD plugin doing the same
trick: they estimate depth from a screenshot with a monocular model and hope.
Here the depth is rendered from geometry that came off a metric ARCore scan, so
the control signal is exact rather than guessed. A material-ID pass is rendered
alongside it so future work can prompt per-surface ("oak floor, sage wall")
instead of one blanket prompt for the whole frame.

Honesty boundary
----------------
The output is a **visualisation, not a measurement**. Diffusion invents plausible
detail — a generated sofa is not an orderable product. The canonical model
remains the source of truth for the bill of quantities, and every artefact
produced here is tagged ``"synthetic": True`` so nothing downstream mistakes it
for evidence.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import time
import uuid
from typing import Any

import httpx

from ..storage import get_bytes, put_bytes

LOGGER = logging.getLogger("propertytour360-vision.ai_render")

# ComfyUI exposes /prompt to queue a workflow and /history/<id> to collect it.
DEFAULT_COMFY_URL = os.getenv("COMFYUI_URL") or "http://host.docker.internal:8188"
DEFAULT_TIMEOUT = float(os.getenv("COMFYUI_TIMEOUT_SECONDS", "600"))

# Tuned for a 4 GB card running SD 1.5 with a depth ControlNet. SDXL needs 8 GB
# before ControlNet is even loaded, so it is deliberately not the default.
DEFAULT_CHECKPOINT = os.getenv("COMFYUI_CHECKPOINT") or "realisticVisionV60B1_v51HyperVAE.safetensors"
DEFAULT_CONTROLNET = os.getenv("COMFYUI_CONTROLNET") or "control_v11f1p_sd15_depth.pth"

BASE_PROMPT = (
    "interior design photograph, architectural digest, photorealistic, "
    "natural daylight through windows, soft global illumination, physically based materials, "
    "sharp focus, high detail, professional real estate photography, 35mm lens"
)
NEGATIVE_PROMPT = (
    "cartoon, illustration, render, cgi, lowres, blurry, distorted perspective, "
    "warped walls, extra doors, extra windows, text, watermark, people, fisheye"
)


class ComfyUnavailable(RuntimeError):
    """Raised when the diffusion backend cannot be reached or times out."""


# ---------------------------------------------------------------------------
# Workflow graph
# ---------------------------------------------------------------------------


def build_workflow(
    *,
    beauty_name: str,
    depth_name: str,
    prompt: str,
    negative: str,
    checkpoint: str,
    controlnet: str,
    steps: int,
    cfg: float,
    denoise: float,
    control_strength: float,
    seed: int,
) -> dict[str, Any]:
    """ComfyUI API-format graph for depth-controlled img2img.

    img2img rather than txt2img: the beauty pass already carries the room's
    layout, furniture placement and rough lighting, so starting from it and
    denoising partially keeps the design recognisable. ``denoise`` is the single
    most important dial — around 0.55 repaints materials while keeping the
    furniture shapes; above 0.8 the model starts redesigning the room.
    """
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": checkpoint},
        },
        "2": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["1", 1]},
        },
        "3": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative, "clip": ["1", 1]},
        },
        "4": {"class_type": "LoadImage", "inputs": {"image": beauty_name}},
        "5": {"class_type": "LoadImage", "inputs": {"image": depth_name}},
        "6": {
            "class_type": "VAEEncode",
            "inputs": {"pixels": ["4", 0], "vae": ["1", 2]},
        },
        "7": {
            "class_type": "ControlNetLoader",
            "inputs": {"control_net_name": controlnet},
        },
        "8": {
            "class_type": "ControlNetApplyAdvanced",
            "inputs": {
                "positive": ["2", 0],
                "negative": ["3", 0],
                "control_net": ["7", 0],
                "image": ["5", 0],
                "strength": control_strength,
                "start_percent": 0.0,
                # Releasing control near the end lets the model resolve fine
                # texture detail that a depth map cannot describe.
                "end_percent": 0.85,
            },
        },
        "9": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["8", 0],
                "negative": ["8", 1],
                "latent_image": ["6", 0],
                "seed": seed,
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "dpmpp_2m",
                "scheduler": "karras",
                "denoise": denoise,
            },
        },
        "10": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["9", 0], "vae": ["1", 2]},
        },
        "11": {
            "class_type": "SaveImage",
            "inputs": {"images": ["10", 0], "filename_prefix": "pt360"},
        },
    }


# ---------------------------------------------------------------------------
# ComfyUI transport
# ---------------------------------------------------------------------------


class ComfyClient:
    """Minimal ComfyUI HTTP client: upload, queue, poll, fetch."""

    def __init__(self, base_url: str | None = None, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.base_url = (base_url or DEFAULT_COMFY_URL).rstrip("/")
        self.timeout = timeout

    def _client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, timeout=30.0)

    def check(self) -> None:
        """Fail before minutes of path tracing if there is no image model to hand the result to."""
        try:
            httpx.get(f"{self.base_url}/system_stats", timeout=6.0).raise_for_status()
        except httpx.HTTPError as exc:
            raise ComfyUnavailable(
                "The AI image server is not running. Start ComfyUI and set COMFYUI_URL, or use a standard render, which needs no AI."
            ) from exc

    def upload_image(self, data: bytes, filename: str) -> str:
        with self._client() as client:
            response = client.post(
                "/upload/image",
                files={"image": (filename, data, "image/png")},
                data={"overwrite": "true"},
            )
            response.raise_for_status()
            return str(response.json().get("name") or filename)

    def queue(self, workflow: dict[str, Any], client_id: str) -> str:
        with self._client() as client:
            response = client.post("/prompt", json={"prompt": workflow, "client_id": client_id})
            if response.status_code >= 400:
                # ComfyUI returns a structured node_errors payload that names the
                # offending node; surfacing it verbatim saves a lot of guessing.
                raise ComfyUnavailable(f"ComfyUI rejected the workflow: {response.text[:800]}")
            return str(response.json()["prompt_id"])

    def await_result(self, prompt_id: str) -> bytes:
        """Poll /history until the prompt completes, then fetch the image."""
        deadline = time.time() + self.timeout
        with self._client() as client:
            while time.time() < deadline:
                response = client.get(f"/history/{prompt_id}")
                if response.status_code == 200:
                    history = response.json().get(prompt_id)
                    if history:
                        status = history.get("status") or {}
                        if status.get("status_str") == "error":
                            raise ComfyUnavailable(f"ComfyUI reported an error: {json.dumps(status)[:800]}")
                        for node_output in (history.get("outputs") or {}).values():
                            for image in node_output.get("images", []):
                                fetched = client.get(
                                    "/view",
                                    params={
                                        "filename": image["filename"],
                                        "subfolder": image.get("subfolder", ""),
                                        "type": image.get("type", "output"),
                                    },
                                )
                                fetched.raise_for_status()
                                return fetched.content
                time.sleep(1.5)
        raise ComfyUnavailable(f"ComfyUI did not return a result within {self.timeout:.0f}s")


# ---------------------------------------------------------------------------
# Processor entry point
# ---------------------------------------------------------------------------


def _load_image(payload: dict[str, Any], key: str) -> bytes | None:
    """Accept either an object-storage reference or an inline base64 data URI."""
    reference = payload.get(key)
    if isinstance(reference, dict) and reference.get("bucket") and reference.get("objectKey"):
        return get_bytes(str(reference["bucket"]), str(reference["objectKey"]))
    if isinstance(reference, str) and reference:
        encoded = reference.split(",", 1)[-1] if reference.startswith("data:") else reference
        try:
            return base64.b64decode(encoded)
        except Exception:  # noqa: BLE001 - malformed client input, not fatal
            LOGGER.warning("Ignoring unreadable inline image for %s", key)
    return None


# ---------------------------------------------------------------------------
# Server-side pass generation
# ---------------------------------------------------------------------------


def render_passes(payload: dict[str, Any]) -> dict[str, bytes]:
    """Path-trace the beauty pass and its exact depth pass from one scene and one camera.

    Both come out of a single Blender run, so the camera cannot drift between them. The Studio can
    send its own browser passes instead, which is faster but starts from a much weaker picture.
    """
    import tempfile
    from pathlib import Path

    from .render import render_files  # local import: heavy, and optional here

    model = payload.get("model") if isinstance(payload.get("model"), dict) else {}
    if not model.get("rooms"):
        raise ValueError("An AI render needs either captured passes or a model with rooms")
    settings = {**(payload.get("settings") or {}), "renderMode": "STILL", "quality": "PREVIEW"}
    settings.setdefault("width", 768); settings.setdefault("height", 512)
    with tempfile.TemporaryDirectory(prefix="pt360-ai-") as tmp:
        files, _ = render_files(model, settings, ["STILL", "DEPTH"], Path(tmp), payload.get("resources"), str(payload.get("jobId") or ""))
        return {"beauty": files["STILL"].read_bytes(), "depth": files["DEPTH"].read_bytes()}


def ai_render(payload: dict[str, Any]) -> dict[str, Any]:
    """Render a photoreal still from a beauty pass plus a depth pass.

    Required payload keys: ``outputBucket``, ``outputKey``, ``beauty``.
    ``depth`` is strongly recommended — without it the geometry is unconstrained
    and the model will move walls.
    """
    output_bucket = str(payload["outputBucket"])
    output_key = str(payload["outputKey"])
    settings = dict(payload.get("settings") or {})

    # The address comes from server configuration only. Taking it from the request would let a user
    # point this service at any internal host.
    client = ComfyClient(timeout=float(settings.get("timeoutSeconds", DEFAULT_TIMEOUT)))
    beauty = _load_image(payload, "beauty")
    depth = _load_image(payload, "depth")
    if not beauty:
        # No client-supplied passes: render them here so the job still works
        # headlessly. Requires Blender and either a model or a source GLB.
        if hasattr(client, "check"):
            client.check()
        rendered = render_passes(payload)
        beauty, depth = rendered["beauty"], rendered["depth"]

    style = str(settings.get("stylePrompt") or "").strip()
    prompt = f"{style}, {BASE_PROMPT}" if style else BASE_PROMPT
    negative = str(settings.get("negativePrompt") or NEGATIVE_PROMPT)

    # Low denoise keeps the designed layout; high control keeps the walls.
    denoise = float(settings.get("denoise", 0.55))
    control_strength = float(settings.get("controlStrength", 0.9))
    steps = int(settings.get("steps", 22))
    cfg = float(settings.get("cfg", 6.0))
    seed = int(settings.get("seed", 0) or uuid.uuid4().int % (2**31))

    client_id = uuid.uuid4().hex

    beauty_name = client.upload_image(beauty, f"pt360-beauty-{client_id}.png")
    depth_name = client.upload_image(depth, f"pt360-depth-{client_id}.png") if depth else beauty_name

    workflow = build_workflow(
        beauty_name=beauty_name,
        depth_name=depth_name,
        prompt=prompt,
        negative=negative,
        checkpoint=str(settings.get("checkpoint") or DEFAULT_CHECKPOINT),
        controlnet=str(settings.get("controlnet") or DEFAULT_CONTROLNET),
        steps=steps,
        cfg=cfg,
        denoise=denoise,
        control_strength=control_strength if depth else 0.0,
        seed=seed,
    )

    prompt_id = client.queue(workflow, client_id)
    image = client.await_result(prompt_id)

    put_bytes(output_bucket, output_key, image, "image/png")
    return {
        "outputBucket": output_bucket,
        "outputKey": output_key,
        "mimeType": "image/png",
        "sizeBytes": len(image),
        "renderMode": "AI_DIFFUSION",
        "depthControlled": bool(depth),
        "seed": seed,
        "denoise": denoise,
        "controlStrength": control_strength if depth else 0.0,
        "steps": steps,
        # Consumed by Studio and the export layer: this image is illustrative and
        # must never be presented as measured evidence.
        "synthetic": True,
        "disclaimer": (
            "AI visualisation generated from the measured model. Dimensions come from the "
            "scan; surfaces, furnishings and lighting are illustrative and not orderable."
        ),
    }
