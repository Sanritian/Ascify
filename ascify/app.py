"""HTTP layer: a thin, defensive wrapper around ascify.engine."""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.concurrency import run_in_threadpool

from . import __version__, charsets, engine, fonts

log = logging.getLogger("ascify")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

MAX_UPLOAD_MB = int(os.environ.get("ASCIFY_MAX_UPLOAD_MB", "12"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_PIXELS = int(os.environ.get("ASCIFY_MAX_PIXELS", "24000000"))
MAX_FRAMES = int(os.environ.get("ASCIFY_MAX_FRAMES", "72"))
MAX_RENDER_SECONDS = int(os.environ.get("ASCIFY_MAX_RENDER_SECONDS", "45"))
RATE_LIMIT = int(os.environ.get("ASCIFY_RATE_LIMIT", "40"))  # requests
RATE_WINDOW = int(os.environ.get("ASCIFY_RATE_WINDOW", "60"))  # seconds
RENDER_CACHE_ITEMS = int(os.environ.get("ASCIFY_RENDER_CACHE_ITEMS", "32"))
RENDER_CACHE_BYTES = int(os.environ.get("ASCIFY_RENDER_CACHE_MB", "128")) * 1024 * 1024
MAX_RUNNING_RENDER_JOBS = 4

Image.MAX_IMAGE_PIXELS = MAX_PIXELS

app = FastAPI(title="Ascify", version=__version__, docs_url="/api/docs")


# --------------------------------------------------------------------------
# rate limiting: deliberately tiny and in-process. Put a real limiter at the
# edge (nginx, Cloudflare) if you expect traffic worth protecting against.
# --------------------------------------------------------------------------

_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = threading.Lock()
_render_cache: OrderedDict[tuple[object, ...], tuple[bytes, str, dict[str, str]]] = OrderedDict()
_render_cache_bytes = 0
_render_cache_lock = threading.Lock()
_render_jobs: dict[str, dict[str, object]] = {}
_render_jobs_lock = threading.Lock()


class _RenderCancelled(Exception):
    pass


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate(request: Request) -> None:
    if RATE_LIMIT <= 0:
        return
    key = _client_key(request)
    now = time.monotonic()
    with _hits_lock:
        bucket = _hits[key]
        while bucket and now - bucket[0] > RATE_WINDOW:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT:
            retry = max(1, int(RATE_WINDOW - (now - bucket[0])))
            raise HTTPException(
                status_code=429,
                detail="转换过于频繁，请在 %d 秒后重试。" % retry,
                headers={"Retry-After": str(retry)},
            )
        bucket.append(now)
        if len(_hits) > 20_000:  # crude memory guard
            _hits.clear()


def _render_cache_key(payload: bytes, opt: engine.Options, format: str) -> tuple[object, ...]:
    return (
        hashlib.sha256(payload).digest(),
        opt.mode,
        opt.language,
        int(opt.columns),
        opt.paper,
        bool(opt.color),
        int(opt.scale),
        int(opt.brightness),
        int(opt.contrast),
        bool(opt.invert),
        opt.charset,
        format,
    )


def _cache_get(key: tuple[object, ...]):
    with _render_cache_lock:
        item = _render_cache.pop(key, None)
        if item is not None:
            _render_cache[key] = item
        return item


def _cache_put(key: tuple[object, ...], body: bytes, media_type: str, headers: dict[str, str]) -> None:
    global _render_cache_bytes
    if RENDER_CACHE_ITEMS <= 0 or RENDER_CACHE_BYTES <= 0 or len(body) > RENDER_CACHE_BYTES:
        return
    item = (body, media_type, dict(headers))
    with _render_cache_lock:
        old = _render_cache.pop(key, None)
        if old is not None:
            _render_cache_bytes -= len(old[0])
        _render_cache[key] = item
        _render_cache_bytes += len(body)
        while _render_cache and (
            len(_render_cache) > RENDER_CACHE_ITEMS or _render_cache_bytes > RENDER_CACHE_BYTES
        ):
            _, removed = _render_cache.popitem(last=False)
            _render_cache_bytes -= len(removed[0])


def _response_from_cache(
    body: bytes, media_type: str, headers: dict[str, str], cache_status: str
) -> Response:
    response_headers = dict(headers)
    response_headers["X-Ascify-Cache"] = cache_status
    return Response(body, media_type=media_type, headers=response_headers)


async def _run_with_timeout(func, *args, **kwargs):
    try:
        return await asyncio.wait_for(
            run_in_threadpool(func, *args, **kwargs), timeout=MAX_RENDER_SECONDS
        )
    except asyncio.TimeoutError as exc:
        raise HTTPException(504, "渲染超时，请减少列数或动图帧数后重试。") from exc


# --------------------------------------------------------------------------
# routes
# --------------------------------------------------------------------------

@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "version": __version__,
        "fonts": fonts.describe(),
        "limits": {
            "max_upload_mb": MAX_UPLOAD_MB,
            "max_pixels": MAX_PIXELS,
            "max_columns": 400,
            "max_frames": MAX_FRAMES,
            "max_render_seconds": MAX_RENDER_SECONDS,
        },
    }


@app.get("/health")
async def health_alias() -> dict:
    """Most load balancers and uptime checks look here, not at /api/health."""
    return await health()


@app.get("/api/options")
async def options() -> dict:
    return {
        "languages": [
            {"key": key, "label": meta["label"], "family": meta["family"]}
            for key, meta in charsets.LANGUAGES.items()
        ],
        "modes": [
            {"key": key, "label": "%d 种字符" % n, "count": n}
            for key, n in charsets.MODES.items()
        ],
        "papers": [
            {"key": "bone", "label": "米白纸"},
            {"key": "ink", "label": "墨黑"},
        ],
        "defaults": engine.DEFAULT_OPTIONS,
        "limits": {
            "columns_min": 16,
            "columns_max": 400,
            "max_upload_mb": MAX_UPLOAD_MB,
            "scale_max": 4,
            "max_frames": MAX_FRAMES,
            "max_render_seconds": MAX_RENDER_SECONDS,
        },
    }


@app.get("/api/ramp")
async def ramp(
    language: str = charsets.DEFAULT_LANGUAGE,
    mode: str = "complex",
    charset: str = "",
) -> dict:
    """The alphabet a given setting draws with - shown as a legend in the UI."""
    if not charsets.is_known(language):
        raise HTTPException(400, "未知语言：%r" % language)
    if mode not in charsets.MODES:
        raise HTTPException(400, "mode 必须是以下之一：%s" % ", ".join(charsets.MODES))
    try:
        built = await run_in_threadpool(engine.build_ramp, language, mode, charset)
    except (ValueError, fonts.FontUnavailable) as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ramp": built.chars, "count": len(built.chars)}


@app.post("/api/inspect")
async def inspect(request: Request, file: UploadFile = File(...)) -> dict:
    _check_rate(request)
    payload = await _read_limited(file)
    try:
        return await run_in_threadpool(engine.inspect_image, payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _encode_animation(frames: list[Image.Image], durations: list[int], fmt: str) -> bytes:
    buf = io.BytesIO()
    if fmt == "gif":
        # quantise per frame; Pillow builds optimal local palettes
        if len(frames) == 1:
            frames[0].save(buf, format="GIF", duration=durations[0])
        else:
            frames[0].save(
                buf,
                format="GIF",
                save_all=True,
                append_images=frames[1:],
                duration=durations,
                loop=0,
                optimize=False,
                disposal=2,
            )
    else:
        rgb_frames = [frame.convert("RGB") for frame in frames]
        if len(rgb_frames) == 1:
            rgb_frames[0].save(buf, format="WEBP", quality=85, method=4)
        else:
            rgb_frames[0].save(
                buf,
                format="WEBP",
                save_all=True,
                append_images=rgb_frames[1:],
                duration=durations,
                loop=0,
                quality=85,
                method=4,
            )
    return buf.getvalue()


@app.post("/api/render")
async def render(
    request: Request,
    file: UploadFile = File(...),
    mode: str = Form(engine.DEFAULT_OPTIONS["mode"]),
    language: str = Form(engine.DEFAULT_OPTIONS["language"]),
    columns: int = Form(engine.DEFAULT_OPTIONS["columns"]),
    paper: str = Form(engine.DEFAULT_OPTIONS["paper"]),
    color: bool = Form(engine.DEFAULT_OPTIONS["color"]),
    scale: int = Form(engine.DEFAULT_OPTIONS["scale"]),
    brightness: int = Form(engine.DEFAULT_OPTIONS["brightness"]),
    contrast: int = Form(engine.DEFAULT_OPTIONS["contrast"]),
    invert: bool = Form(engine.DEFAULT_OPTIONS["invert"]),
    charset: str = Form(engine.DEFAULT_OPTIONS["charset"]),
    format: str = Form("txt"),
) -> Response:
    _check_rate(request)

    if format not in ("txt", "png", "gif", "webp", "svg"):
        raise HTTPException(400, "format 必须是 txt、png、gif、webp 或 svg")

    payload = await _read_limited(file)

    opt = engine.Options(
        mode=mode,
        language=language,
        columns=columns,
        paper=paper,
        color=color,
        scale=scale,
        brightness=brightness,
        contrast=contrast,
        invert=invert,
        charset=charset,
    )
    try:
        opt.validate()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    cache_key = _render_cache_key(payload, opt, format)
    cached = _cache_get(cache_key)
    if cached is not None:
        return _response_from_cache(*cached, "hit")

    headers = {
        "Cache-Control": "no-store",
    }

    if format in ("gif", "webp"):
        try:
            source = await run_in_threadpool(engine.decode_frames, payload, MAX_FRAMES)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            anim = await _run_with_timeout(
                engine.render_animation, source.frames, source.durations, opt
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            body = await _run_with_timeout(
                _encode_animation, anim.frames, anim.durations, format
            )
        except HTTPException:
            raise
        except Exception as exc:  # Pillow codec failures are rare but possible
            log.exception("animation encoding failed")
            raise HTTPException(500, "动图编码失败：%s" % exc) from exc

        headers.update(
            {
                "X-Ascify-Columns": str(anim.columns),
                "X-Ascify-Rows": str(anim.rows),
                "X-Ascify-Ms": str(anim.elapsed_ms),
                "X-Ascify-Frames": str(len(anim.frames)),
                "X-Ascify-Animated": "true" if len(anim.frames) > 1 else "false",
                "Content-Disposition": 'inline; filename="ascify-%dcol-%s-%s.%s"'
                % (anim.columns, opt.mode, opt.language, format),
            }
        )
        media_type = "image/gif" if format == "gif" else "image/webp"
        _cache_put(cache_key, body, media_type, headers)
        return _response_from_cache(body, media_type, headers, "miss")

    try:
        image = await run_in_threadpool(engine.decode, payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    try:
        result = await _run_with_timeout(
            engine.render,
            image,
            opt,
            want_text=format == "txt",
            want_image=format == "png",
            want_svg=format == "svg",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    headers.update(
        {
            "X-Ascify-Columns": str(result.columns),
            "X-Ascify-Rows": str(result.rows),
            "X-Ascify-Ms": str(result.elapsed_ms),
        }
    )
    stem = "ascify-%dcol-%s-%s" % (result.columns, opt.mode, opt.language)

    if format == "txt":
        body = (result.text or "").encode("utf-8")
        headers["Content-Disposition"] = 'inline; filename="%s.txt"' % stem
        media_type = "text/plain; charset=utf-8"
        _cache_put(cache_key, body, media_type, headers)
        return _response_from_cache(body, media_type, headers, "miss")

    if format == "svg":
        if not result.svg:
            raise HTTPException(500, "SVG 生成失败")
        body = result.svg.encode("utf-8")
        headers["Content-Disposition"] = 'inline; filename="%s.svg"' % stem
        media_type = "image/svg+xml"
        _cache_put(cache_key, body, media_type, headers)
        return _response_from_cache(body, media_type, headers, "miss")

    buf = io.BytesIO()
    assert result.image is not None
    result.image.save(buf, format="PNG", optimize=True)
    headers["Content-Disposition"] = 'inline; filename="%s.png"' % stem
    body = buf.getvalue()
    _cache_put(cache_key, body, "image/png", headers)
    return _response_from_cache(body, "image/png", headers, "miss")


def _job_update(job_id: str, **updates) -> None:
    with _render_jobs_lock:
        job = _render_jobs.get(job_id)
        if job is not None:
            job.update(updates)


def _prune_render_jobs() -> None:
    cutoff = time.monotonic() - 900
    with _render_jobs_lock:
        stale = [
            key
            for key, job in _render_jobs.items()
            if job.get("status") != "running" and float(job.get("created", 0)) < cutoff
        ]
        for key in stale:
            _render_jobs.pop(key, None)
        while len(_render_jobs) > 64:
            finished = [
                key for key, job in _render_jobs.items() if job.get("status") != "running"
            ]
            if not finished:
                break
            oldest = min(finished, key=lambda key: float(_render_jobs[key].get("created", 0)))
            _render_jobs.pop(oldest, None)


async def _run_render_job(job_id: str, payload: bytes, opt: engine.Options) -> None:
    format = "gif"

    def check_cancelled() -> None:
        with _render_jobs_lock:
            job = _render_jobs.get(job_id)
            cancelled = bool(job and job["cancel_event"].is_set())
        if cancelled:
            raise _RenderCancelled

    try:
        check_cancelled()
        cache_key = _render_cache_key(payload, opt, format)
        cached = _cache_get(cache_key)
        if cached is not None:
            check_cancelled()
            body, media_type, headers = cached
            _job_update(
                job_id,
                status="done",
                progress=1,
                frame=int(headers.get("X-Ascify-Frames", 0)),
                total=int(headers.get("X-Ascify-Frames", 0)),
                body=body,
                media_type=media_type,
                headers=headers,
            )
            return

        source = await run_in_threadpool(engine.decode_frames, payload, MAX_FRAMES)
        check_cancelled()

        def progress(frame: int, total: int) -> None:
            check_cancelled()
            _job_update(
                job_id,
                progress=frame / max(1, total),
                frame=frame,
                total=total,
            )

        anim = await _run_with_timeout(
            engine.render_animation,
            source.frames,
            source.durations,
            opt,
            progress=progress,
        )
        _job_update(job_id, message="正在编码动图…", progress=0.96)
        body = await _run_with_timeout(
            _encode_animation, anim.frames, anim.durations, format
        )
        check_cancelled()
        headers = {
            "Cache-Control": "no-store",
            "X-Ascify-Columns": str(anim.columns),
            "X-Ascify-Rows": str(anim.rows),
            "X-Ascify-Ms": str(anim.elapsed_ms),
            "X-Ascify-Frames": str(len(anim.frames)),
            "X-Ascify-Animated": "true" if len(anim.frames) > 1 else "false",
            "Content-Disposition": 'inline; filename="ascify-%dcol-%s-%s.gif"'
            % (anim.columns, opt.mode, opt.language),
        }
        _cache_put(cache_key, body, "image/gif", headers)
        _job_update(
            job_id,
            status="done",
            progress=1,
            frame=len(anim.frames),
            total=len(anim.frames),
            body=body,
            media_type="image/gif",
            headers=headers,
        )
    except _RenderCancelled:
        _job_update(job_id, status="cancelled", error="渲染已取消")
    except HTTPException as exc:
        _job_update(job_id, status="error", error=str(exc.detail))
    except ValueError as exc:
        _job_update(job_id, status="error", error=str(exc))
    except Exception:
        log.exception("animated render job failed")
        _job_update(job_id, status="error", error="动图渲染失败，请稍后重试。")


@app.post("/api/render-job")
async def create_render_job(
    request: Request,
    file: UploadFile = File(...),
    mode: str = Form(engine.DEFAULT_OPTIONS["mode"]),
    language: str = Form(engine.DEFAULT_OPTIONS["language"]),
    columns: int = Form(engine.DEFAULT_OPTIONS["columns"]),
    paper: str = Form(engine.DEFAULT_OPTIONS["paper"]),
    color: bool = Form(engine.DEFAULT_OPTIONS["color"]),
    scale: int = Form(engine.DEFAULT_OPTIONS["scale"]),
    brightness: int = Form(engine.DEFAULT_OPTIONS["brightness"]),
    contrast: int = Form(engine.DEFAULT_OPTIONS["contrast"]),
    invert: bool = Form(engine.DEFAULT_OPTIONS["invert"]),
    charset: str = Form(engine.DEFAULT_OPTIONS["charset"]),
) -> dict:
    _check_rate(request)
    payload = await _read_limited(file)
    opt = engine.Options(
        mode=mode,
        language=language,
        columns=columns,
        paper=paper,
        color=color,
        scale=scale,
        brightness=brightness,
        contrast=contrast,
        invert=invert,
        charset=charset,
    )
    try:
        opt.validate()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    job_id = uuid.uuid4().hex
    _prune_render_jobs()
    with _render_jobs_lock:
        running = sum(job.get("status") == "running" for job in _render_jobs.values())
        if running >= MAX_RUNNING_RENDER_JOBS:
            raise HTTPException(429, "当前动图任务较多，请稍后重试。")
        _render_jobs[job_id] = {
            "created": time.monotonic(),
            "status": "running",
            "progress": 0,
            "frame": 0,
            "total": 0,
            "message": "正在读取动图…",
            "cancel_event": threading.Event(),
        }
    asyncio.create_task(_run_render_job(job_id, payload, opt))
    return {"id": job_id}


@app.delete("/api/render-job/{job_id}")
async def cancel_render_job(job_id: str) -> dict:
    with _render_jobs_lock:
        job = _render_jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "渲染任务不存在或已过期")
        if job.get("status") == "running":
            job["cancel_event"].set()
            job["message"] = "正在取消渲染…"
    return {"status": job.get("status", "running")}


@app.get("/api/render-job/{job_id}")
async def render_job_status(job_id: str) -> dict:
    _prune_render_jobs()
    with _render_jobs_lock:
        job = _render_jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "渲染任务不存在或已过期")
        return {
            "status": job.get("status", "running"),
            "progress": job.get("progress", 0),
            "frame": job.get("frame", 0),
            "total": job.get("total", 0),
            "message": job.get("message", ""),
            "error": job.get("error", ""),
            "result_url": "/api/render-job/%s/result" % job_id
            if job.get("status") == "done"
            else "",
        }


@app.get("/api/render-job/{job_id}/result")
async def render_job_result(job_id: str) -> Response:
    _prune_render_jobs()
    with _render_jobs_lock:
        job = _render_jobs.get(job_id)
        if job is None or job.get("status") != "done":
            raise HTTPException(404, "渲染结果不存在或尚未完成")
        return _response_from_cache(
            job["body"], job["media_type"], job["headers"], "job"
        )


async def _read_limited(file: UploadFile) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(
                413, "图片超过 %d MB 的大小限制。" % MAX_UPLOAD_MB
            )
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(400, "上传内容为空。")
    return b"".join(chunks)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        {"error": exc.detail}, status_code=exc.status_code, headers=exc.headers
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    first = errors[0] if errors else {}
    where = ".".join(str(p) for p in first.get("loc", ()) if p not in ("body", "query", "form"))
    message = first.get("msg", "无效值")
    if where:
        message = "%s: %s" % (where, message)
    return JSONResponse({"error": message}, status_code=422)


# --------------------------------------------------------------------------
# static site
# --------------------------------------------------------------------------

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index() -> FileResponse:
    page = STATIC_DIR / "index.html"
    if not page.is_file():
        raise HTTPException(500, "前端文件缺失")
    return FileResponse(
        page,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/favicon.ico")
async def favicon() -> Response:
    icon = STATIC_DIR / "favicon.svg"
    if icon.is_file():
        return FileResponse(icon, media_type="image/svg+xml")
    return Response(status_code=204)
