"""Tests for depth-conditioned AI rendering.

ComfyUI is mocked throughout: these verify the workflow graph, the transport
contract and the payload handling, none of which need a GPU. What they
deliberately cannot verify is whether the resulting image looks good — that
requires a human looking at output from a real model.
"""

from __future__ import annotations

import base64
import io
import json

import pytest

from app.processors import ai_render as module
from app.processors.ai_render import ComfyClient, ComfyUnavailable, ai_render, build_workflow

PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


# ---------------------------------------------------------------------------
# Workflow graph
# ---------------------------------------------------------------------------


def test_workflow_is_valid_comfy_api_format():
    graph = build_workflow(
        beauty_name="b.png", depth_name="d.png", prompt="p", negative="n",
        checkpoint="ck.safetensors", controlnet="cn.pth",
        steps=22, cfg=6.0, denoise=0.55, control_strength=0.9, seed=7,
    )
    # Every node needs class_type and inputs, and every reference must resolve.
    for node_id, node in graph.items():
        assert "class_type" in node, f"node {node_id} missing class_type"
        assert "inputs" in node, f"node {node_id} missing inputs"
        for value in node["inputs"].values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                assert value[0] in graph, f"node {node_id} references missing node {value[0]}"
    assert json.dumps(graph)  # must be JSON-serialisable for the HTTP call


def test_depth_drives_the_controlnet_not_the_latent():
    """The depth map must reach ControlNet, and the beauty pass the VAE encoder.

    Swapping these is an easy mistake and produces a plausible-looking but
    geometrically unconstrained image, so it is asserted explicitly.
    """
    graph = build_workflow(
        beauty_name="b.png", depth_name="d.png", prompt="p", negative="n",
        checkpoint="ck", controlnet="cn", steps=20, cfg=6.0,
        denoise=0.5, control_strength=0.9, seed=1,
    )
    beauty_node = next(k for k, v in graph.items() if v["inputs"].get("image") == "b.png")
    depth_node = next(k for k, v in graph.items() if v["inputs"].get("image") == "d.png")
    controlnet = next(v for v in graph.values() if v["class_type"] == "ControlNetApplyAdvanced")
    vae_encode = next(v for v in graph.values() if v["class_type"] == "VAEEncode")

    assert controlnet["inputs"]["image"] == [depth_node, 0]
    assert vae_encode["inputs"]["pixels"] == [beauty_node, 0]


def test_sampler_receives_controlnet_conditioning():
    graph = build_workflow(
        beauty_name="b", depth_name="d", prompt="p", negative="n",
        checkpoint="c", controlnet="cn", steps=22, cfg=6.0,
        denoise=0.55, control_strength=0.9, seed=1,
    )
    controlnet_id = next(k for k, v in graph.items() if v["class_type"] == "ControlNetApplyAdvanced")
    sampler = next(v for v in graph.values() if v["class_type"] == "KSampler")
    assert sampler["inputs"]["positive"] == [controlnet_id, 0]
    assert sampler["inputs"]["negative"] == [controlnet_id, 1]


@pytest.mark.parametrize("denoise", [0.35, 0.55, 0.75])
def test_denoise_passes_through_untouched(denoise):
    graph = build_workflow(
        beauty_name="b", depth_name="d", prompt="p", negative="n",
        checkpoint="c", controlnet="cn", steps=20, cfg=6.0,
        denoise=denoise, control_strength=0.9, seed=1,
    )
    sampler = next(v for v in graph.values() if v["class_type"] == "KSampler")
    assert sampler["inputs"]["denoise"] == denoise


# ---------------------------------------------------------------------------
# End-to-end with a mocked ComfyUI
# ---------------------------------------------------------------------------


class FakeComfy:
    """Stand-in for ComfyClient that records what it was asked to do."""

    def __init__(self, fail: str | None = None):
        self.uploaded: list[str] = []
        self.workflow: dict | None = None
        self.fail = fail

    def upload_image(self, data: bytes, filename: str) -> str:
        self.uploaded.append(filename)
        return filename

    def queue(self, workflow, client_id):
        if self.fail == "queue":
            raise ComfyUnavailable("node_errors: CheckpointLoaderSimple")
        self.workflow = workflow
        return "prompt-1"

    def await_result(self, prompt_id):
        if self.fail == "await":
            raise ComfyUnavailable("timed out")
        return PNG_1x1


@pytest.fixture
def stored(monkeypatch):
    sink: dict[str, bytes] = {}
    monkeypatch.setattr(module, "put_bytes", lambda b, k, d, m: sink.__setitem__(k, d))
    monkeypatch.setattr(module, "get_bytes", lambda b, k: PNG_1x1)
    return sink


def test_inline_base64_passes_are_accepted(monkeypatch, stored):
    fake = FakeComfy()
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: fake)
    encoded = "data:image/png;base64," + base64.b64encode(PNG_1x1).decode()

    result = ai_render({
        "outputBucket": "b", "outputKey": "out.png",
        "beauty": encoded, "depth": encoded,
        "settings": {"denoise": 0.6, "seed": 42},
    })

    assert result["renderMode"] == "AI_DIFFUSION"
    assert result["depthControlled"] is True
    assert result["seed"] == 42
    assert stored["out.png"] == PNG_1x1
    assert len(fake.uploaded) == 2


def test_object_storage_references_are_accepted(monkeypatch, stored):
    fake = FakeComfy()
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: fake)
    result = ai_render({
        "outputBucket": "b", "outputKey": "out.png",
        "beauty": {"bucket": "b", "objectKey": "beauty.png"},
        "depth": {"bucket": "b", "objectKey": "depth.png"},
    })
    assert result["depthControlled"] is True
    assert result["sizeBytes"] == len(PNG_1x1)


def test_output_is_always_flagged_synthetic(monkeypatch, stored):
    """Nothing downstream may mistake a generated image for measured evidence."""
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: FakeComfy())
    result = ai_render({
        "outputBucket": "b", "outputKey": "out.png",
        "beauty": base64.b64encode(PNG_1x1).decode(),
    })
    assert result["synthetic"] is True
    assert "not orderable" in result["disclaimer"]


def test_missing_depth_disables_control_rather_than_faking_it(monkeypatch, stored):
    """Without depth the geometry is unconstrained; strength must drop to zero.

    Leaving it at 0.9 while feeding the beauty pass as its own control image
    would silently produce a wrong control signal instead of an honest one.
    """
    fake = FakeComfy()
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: fake)
    result = ai_render({
        "outputBucket": "b", "outputKey": "out.png",
        "beauty": base64.b64encode(PNG_1x1).decode(),
    })
    assert result["depthControlled"] is False
    assert result["controlStrength"] == 0.0
    controlnet = next(v for v in fake.workflow.values() if v["class_type"] == "ControlNetApplyAdvanced")
    assert controlnet["inputs"]["strength"] == 0.0


def test_style_prompt_is_prepended_not_replaced(monkeypatch, stored):
    fake = FakeComfy()
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: fake)
    ai_render({
        "outputBucket": "b", "outputKey": "out.png",
        "beauty": base64.b64encode(PNG_1x1).decode(),
        "settings": {"stylePrompt": "warm minimal scandinavian"},
    })
    positive = next(
        v for v in fake.workflow.values()
        if v["class_type"] == "CLIPTextEncode" and "scandinavian" in v["inputs"]["text"]
    )
    # The quality scaffolding must survive the user's style text.
    assert "photorealistic" in positive["inputs"]["text"]


def test_comfy_failure_propagates_with_detail(monkeypatch, stored):
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: FakeComfy(fail="queue"))
    with pytest.raises(ComfyUnavailable, match="node_errors"):
        ai_render({
            "outputBucket": "b", "outputKey": "out.png",
            "beauty": base64.b64encode(PNG_1x1).decode(),
        })


def test_timeout_propagates(monkeypatch, stored):
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: FakeComfy(fail="await"))
    with pytest.raises(ComfyUnavailable, match="timed out"):
        ai_render({
            "outputBucket": "b", "outputKey": "out.png",
            "beauty": base64.b64encode(PNG_1x1).decode(),
        })


def test_no_beauty_and_no_model_fails_clearly(monkeypatch, stored):
    monkeypatch.setattr(module, "ComfyClient", lambda **kw: FakeComfy())
    with pytest.raises(Exception):
        ai_render({"outputBucket": "b", "outputKey": "out.png"})


# ---------------------------------------------------------------------------
# Transport
# ---------------------------------------------------------------------------


def test_client_url_normalisation():
    assert ComfyClient(base_url="http://localhost:8188/").base_url == "http://localhost:8188"
    assert ComfyClient(base_url="http://localhost:8188").base_url == "http://localhost:8188"
