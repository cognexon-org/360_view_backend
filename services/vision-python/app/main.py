import logging

from fastapi import FastAPI, Header, HTTPException

from .config import settings
from .processors.capture_validation import validate_capture
from .processors.panorama import analyze_panorama
from .processors.privacy import scan_privacy
from .processors.room_shell import generate_room_shell
from .processors.exports import export_artifact
from .processors.ai_render import ai_render
from .processors.render import cancel_render, render_progress, render_scene
from .processors.modeb_pipeline import generate_modeb_geometry, validate_capture_packages, validate_model
from .processors.stitch import stitch_panorama
from .processors.registration import estimate_registration
from .processors.progress_intelligence import analyze_progress
from .schemas import JobType, ProcessRequest, ProcessResponse

logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger("propertytour360-vision")

app = FastAPI(title="PropertyTour360 Vision Service", version="4.0.0")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/register")
def register(payload: dict, x_vision_secret: str = Header(default="")) -> dict:
    if x_vision_secret != settings.vision_shared_secret:
        raise HTTPException(status_code=401, detail="Invalid service secret")
    try:
        return estimate_registration(payload)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/progress/{job_id}")
def progress(job_id: str, x_vision_secret: str = Header(default="")) -> dict:
    if x_vision_secret != settings.vision_shared_secret:
        raise HTTPException(status_code=401, detail="Invalid service secret")
    state = render_progress(job_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Not running here")
    return state


@app.delete("/v1/progress/{job_id}")
def cancel(job_id: str, x_vision_secret: str = Header(default="")) -> dict:
    if x_vision_secret != settings.vision_shared_secret:
        raise HTTPException(status_code=401, detail="Invalid service secret")
    if not cancel_render(job_id):
        raise HTTPException(status_code=404, detail="Not running here")
    return {"cancelled": True}


@app.post("/v1/process", response_model=ProcessResponse)
def process(request: ProcessRequest, x_vision_secret: str = Header(default="")) -> ProcessResponse:
    if x_vision_secret != settings.vision_shared_secret:
        raise HTTPException(status_code=401, detail="Invalid service secret")

    logger.info("Processing job %s of type %s", request.jobId, request.type)
    try:
        if request.type == JobType.PANORAMA_STITCH:
            output = stitch_panorama(request.payload)
        elif request.type == JobType.PANORAMA_QA:
            output = analyze_panorama(request.payload)
        elif request.type == JobType.PRIVACY_SCAN:
            output = scan_privacy(request.payload)
        elif request.type == JobType.CAPTURE_VALIDATION:
            output = validate_capture(request.payload)
        elif request.type == JobType.CAPTURE_PACKAGE_VALIDATE:
            output = validate_capture_packages(request.payload)
        elif request.type in {JobType.KEYFRAME_PROCESS, JobType.DEPTH_FUSE, JobType.SURFACE_EXTRACT, JobType.ROOM_MODEL_INFER, JobType.OPENING_INFER, JobType.MODEL_OPTIMIZE, JobType.MODEB_GEOMETRY}:
            output = generate_modeb_geometry(request.payload)
        elif request.type == JobType.MODEL_QA:
            output = validate_model(request.payload)
        elif request.type in {JobType.EXPORT_PARAMETRIC_SHELL_GLB, JobType.ROOM_SHELL, JobType.SCENE_ASSEMBLE}:
            # GLB_FULL is the furnished, textured scene; GLB and GLB_LOW stay light parametric shells.
            output = render_scene({**request.payload, "settings": {"renderMode": "GLB"}}) if request.payload.get("quality") == "GLB_FULL" else generate_room_shell(request.payload)
        elif request.type in {JobType.EXPORT_MODEL, JobType.EXPORT_PLAN, JobType.EXPORT_SCHEDULE}:
            output = export_artifact(request.payload)
        elif request.type == JobType.AI_RENDER:
            output = ai_render(request.payload)
        elif request.type in {JobType.RENDER_PREVIEW, JobType.RENDER_FINAL}:
            output = render_scene(request.payload)
        elif request.type == JobType.PROGRESS_INTELLIGENCE:
            output = analyze_progress(request.payload)
        else:
            raise ValueError(f"Unsupported job type: {request.type}")
        return ProcessResponse(success=True, output=output)
    except Exception as exc:
        logger.exception("Job %s failed", request.jobId)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
