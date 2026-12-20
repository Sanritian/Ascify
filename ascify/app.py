"""HTTP layer: a thin, defensive wrapper around ascify.engine."""

from __future__ import annotations

import io
import logging
import os
import threading
import time
from collections import defaultdict, deque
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
RATE_LIMIT = int(os.environ.get("ASCIFY_RATE_LIMIT", "40"))  # requests
RATE_WINDOW = int(os.environ.get("ASCIFY_RATE_WINDOW", "60"))  # seconds

Image.MAX_IMAGE_PIXELS = MAX_PIXELS

app = FastAPI(title="Ascify", version=__version__, docs_url="/api/docs")


# --------------------------------------------------------------------------
# rate limiting: deliberately tiny and in-process. Put a real limiter at the
# edge (nginx, Cloudflare) if you expect traffic worth protecting against.
# --------------------------------------------------------------------------

_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = threading.Lock()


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
        },
    }


@app.get("/api/ramp")
async def ramp(
    language: str = charsets.DEFAULT_LANGUAGE,
    mode: str = "complex",
) -> dict:
    """The alphabet a given setting draws with - shown as a legend in the UI."""
    if not charsets.is_known(language):
        raise HTTPException(400, "未知语言：%r" % language)
    if mode not in charsets.MODES:
        raise HTTPException(400, "mode 必须是以下之一：%s" % ", ".join(charsets.MODES))
    try:
        built = await run_in_threadpool(engine.build_ramp, language, mode)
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
    format: str = Form("txt"),
) -> Response:
    _check_rate(request)

    if format not in ("txt", "png", "gif", "webp"):
        raise HTTPException(400, "format 必须是 txt、png、gif 或 webp")

    payload = await _read_limited(file)

    opt = engine.Options(
        mode=mode,
        language=language,
        columns=columns,
        paper=paper,
        color=color,
        scale=scale,
    )
    try:
        opt.validate()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    headers = {
        "Cache-Control": "no-store",
    }

    if format in ("gif", "webp"):
        try:
            source = await run_in_threadpool(engine.decode_frames, payload, MAX_FRAMES)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            anim = await run_in_threadpool(
                engine.render_animation, source.frames, source.durations, opt
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            body = await run_in_threadpool(
                _encode_animation, anim.frames, anim.durations, format
            )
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
        return Response(
            body,
            media_type="image/gif" if format == "gif" else "image/webp",
            headers=headers,
        )

    try:
        image = await run_in_threadpool(engine.decode, payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    try:
        result = await run_in_threadpool(
            engine.render,
            image,
            opt,
            want_text=format == "txt",
            want_image=format == "png",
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
        return Response(body, media_type="text/plain; charset=utf-8", headers=headers)

    buf = io.BytesIO()
    assert result.image is not None
    result.image.save(buf, format="PNG", optimize=True)
    headers["Content-Disposition"] = 'inline; filename="%s.png"' % stem
    return Response(buf.getvalue(), media_type="image/png", headers=headers)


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
