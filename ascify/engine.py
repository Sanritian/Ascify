"""The conversion core: image -> text grid, image -> rendered sheet.

Pure functions over PIL images. No file I/O, no globals, no HTTP in here,
so both the web API and the CLI share exactly the same behaviour.
"""

from __future__ import annotations

import functools
import io
import time
from dataclasses import dataclass
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from . import charsets
from .fonts import FontUnavailable, load_font

# Cell height / cell width. Monospace latin glyphs are roughly twice as tall
# as they are wide, which is what makes a character grid read as an image.
# CJK glyphs are square.
CELL_ASPECT = {"latin": 2.0, "cjk": 1.0}
FONT_SIZE = {"latin": 20, "cjk": 14}

MODES = charsets.MODES
PAPERS = ("bone", "ink")

DEFAULT_OPTIONS = {
    "mode": "complex",
    "language": charsets.DEFAULT_LANGUAGE,
    "columns": 150,
    "paper": "ink",
    "color": False,
    "scale": 2,
    "brightness": 0,
    "contrast": 0,
    "invert": False,
    "charset": "",
}


@dataclass(frozen=True)
class Options:
    mode: str = "complex"
    language: str = "english"
    columns: int = 150
    paper: str = "bone"
    color: bool = False
    scale: int = 2
    brightness: int = 0
    contrast: int = 0
    invert: bool = False
    charset: str = ""

    def validate(self) -> "Options":
        if self.mode not in MODES:
            raise ValueError("mode 必须是以下之一：%s" % ", ".join(MODES))
        if self.language not in charsets.LANGUAGES:
            raise ValueError("未知语言：%r" % self.language)
        if self.columns < 16 or self.columns > 400:
            raise ValueError("列数必须在 16 到 400 之间")
        if self.paper not in PAPERS:
            raise ValueError("paper 必须是以下之一：%s" % ", ".join(PAPERS))
        if self.scale < 1 or self.scale > 4:
            raise ValueError("scale 必须在 1 到 4 之间")
        if self.brightness < -100 or self.brightness > 100:
            raise ValueError("brightness 必须在 -100 到 100 之间")
        if self.contrast < -100 or self.contrast > 100:
            raise ValueError("contrast 必须在 -100 到 100 之间")
        if self.charset and len(dict.fromkeys(self.charset)) < 2:
            raise ValueError("自定义字符集至少需要 2 个不同字符")
        if len(self.charset) > 120:
            raise ValueError("自定义字符集最多 120 个字符")
        return self


@dataclass(frozen=True)
class Ramp:
    """Characters ordered light -> dark, plus the metrics needed to draw."""

    chars: str
    font: object
    advance: float
    cell_height: float
    baseline_offset: float


@dataclass
class Result:
    text: str | None
    image: Image.Image | None
    columns: int
    rows: int
    elapsed_ms: int
    svg: str | None = None


@dataclass
class AnimationSource:
    frames: list[Image.Image]
    durations: list[int]

    @property
    def animated(self) -> bool:
        return len(self.frames) > 1


@dataclass
class AnimationResult:
    frames: list[Image.Image]
    durations: list[int]
    columns: int
    rows: int
    elapsed_ms: int


# --------------------------------------------------------------------------
# preparing the source image
# --------------------------------------------------------------------------

def decode(data: bytes) -> Image.Image:
    """Decode arbitrary bytes into an RGB image, or raise ValueError."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Image.DecompressionBombError as exc:
        raise ValueError("图片过大，无法解码") from exc
    except Exception as exc:  # PIL raises a zoo of exception types
        raise ValueError("无法读取该图片") from exc
    limit = Image.MAX_IMAGE_PIXELS
    if limit and img.width * img.height > limit:
        raise ValueError("图片过大，无法解码")
    return prepare(img)


def decode_frames(data: bytes, max_frames: int = 72) -> AnimationSource:
    """Decode all frames of a GIF/WebP, or the single frame of an image."""
    try:
        img = Image.open(io.BytesIO(data))
        n = getattr(img, "n_frames", 1) or 1
    except Image.DecompressionBombError as exc:
        raise ValueError("图片过大，无法解码") from exc
    except Exception as exc:
        raise ValueError("无法读取该图片") from exc
    limit = Image.MAX_IMAGE_PIXELS
    if limit and img.width * img.height > limit:
        raise ValueError("图片过大，无法解码")
    if n > max_frames:
        raise ValueError("动图帧数过多（最多 %d 帧）" % max_frames)

    frames: list[Image.Image] = []
    durations: list[int] = []
    try:
        for i in range(n):
            img.seek(i)
            # load/copy first: WebP only fills info["duration"] when loaded
            frame = prepare(img.copy())
            raw_duration = img.info.get("duration", 100)
            try:
                duration = int(raw_duration or 100)
            except (TypeError, ValueError):
                duration = 100
            # GIF stores centiseconds; browsers are happy with 10..10000 ms
            durations.append(max(10, min(duration, 10000)))
            frames.append(frame)
    except Image.DecompressionBombError as exc:
        raise ValueError("图片过大，无法解码") from exc
    except Exception as exc:
        raise ValueError("无法读取该图片") from exc
    return AnimationSource(frames=frames, durations=durations)


def inspect_image(data: bytes) -> dict:
    """Cheap metadata for the UI: size, frame count, total animation time."""
    try:
        img = Image.open(io.BytesIO(data))
        width, height = img.size
        n = getattr(img, "n_frames", 1) or 1
    except Image.DecompressionBombError as exc:
        raise ValueError("图片过大，无法解码") from exc
    except Exception as exc:
        raise ValueError("无法读取该图片") from exc
    limit = Image.MAX_IMAGE_PIXELS
    if limit and width * height > limit:
        raise ValueError("图片过大，无法解码")
    total = 0
    if n > 1:
        try:
            for i in range(n):
                img.seek(i)
                img.load()
                total += max(10, min(int(img.info.get("duration", 100) or 100), 10000))
        except Exception:
            total = 0
    else:
        try:
            total = max(0, int(img.info.get("duration", 0) or 0))
        except (TypeError, ValueError):
            total = 0
    return {
        "width": width,
        "height": height,
        "frames": n,
        "animated": n > 1,
        "duration_ms": total,
    }


def prepare(img: Image.Image) -> Image.Image:
    """Normalise orientation, transparency and colour mode."""
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass
    if img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in img.info
    ):
        img = img.convert("RGBA")
        canvas = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(canvas, img)
    return img.convert("RGB")


# --------------------------------------------------------------------------
# building a density ramp from the font itself
# --------------------------------------------------------------------------

def _measure_ink(pool: str, font, advance: int, cell_height: int) -> list[float]:
    """Mean ink coverage (0..255) of every character, rendered for real."""
    out: list[float] = []
    bg = 255
    for ch in pool:
        cell = Image.new("L", (max(1, advance), max(1, cell_height)), bg)
        ImageDraw.Draw(cell).text((0, 0), ch, font=font, fill=0)
        out.append(255.0 - float(np.asarray(cell, dtype=np.float32).mean()))
    return out


@functools.lru_cache(maxsize=64)
def build_ramp(language: str, mode: str, custom_charset: str = "") -> Ramp:
    if language not in charsets.LANGUAGES:
        raise ValueError("未知语言：%r" % language)
    if mode not in MODES:
        raise ValueError("mode 必须是以下之一：%s" % ", ".join(MODES))
    meta = charsets.LANGUAGES[language]
    family = meta["family"]
    font = load_font(language, family, FONT_SIZE[family])

    sample = meta["sample"]
    advance = max(1, int(round(font.getlength(sample))))
    cell_height = max(1, int(round(advance * CELL_ASPECT[family])))

    bbox = font.getbbox(sample)  # (x0, y0, x1, y1) relative to the draw origin
    glyph_h = max(1, bbox[3] - bbox[1])
    baseline_offset = (cell_height - glyph_h) / 2.0 - bbox[1]

    source = custom_charset or charsets.pool_for(language)
    pool = "".join(dict.fromkeys(source))  # dedupe, keep order
    if len(pool) < 2:
        raise ValueError("字符集至少需要 2 个不同字符")
    ink = _measure_ink(pool, font, advance, cell_height)
    order = sorted(range(len(pool)), key=lambda i: ink[i])

    n = len(pool) if custom_charset else MODES[mode]
    n = min(n, len(order))
    if n == 1:
        picked = [order[0]]
    else:
        # even sampling across the density range: keeps the ramp perceptually
        # linear instead of clustering on the densest glyphs
        last = len(order) - 1
        picked = sorted({round(i * last / (n - 1)) for i in range(n)})
        picked = [order[i] for i in picked]

    chars = "".join(pool[i] for i in picked)
    return Ramp(
        chars=chars,
        font=font,
        advance=float(advance),
        cell_height=float(cell_height),
        baseline_offset=float(baseline_offset),
    )


# --------------------------------------------------------------------------
# sampling
# --------------------------------------------------------------------------

def grid_shape(width: int, height: int, columns: int, aspect: float) -> tuple[int, int]:
    columns = max(1, columns)
    cell_w = width / columns
    cell_h = cell_w * aspect
    rows = max(1, int(round(height / cell_h)))
    return columns, rows


def _sample(img: Image.Image, columns: int, rows: int) -> tuple[np.ndarray, np.ndarray]:
    """Area-average the image down to a columns x rows grid."""
    small = img.resize((columns, rows), Image.BOX)
    rgb = np.asarray(small, dtype=np.float32)
    lum = (
        rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114
    )
    return lum, rgb


def _adjust(img: Image.Image, opt: Options) -> Image.Image:
    if opt.brightness:
        img = ImageEnhance.Brightness(img).enhance(1.0 + opt.brightness / 100.0)
    if opt.contrast:
        img = ImageEnhance.Contrast(img).enhance(1.0 + opt.contrast / 100.0)
    if opt.invert:
        img = ImageOps.invert(img)
    return img


def _indices(lum: np.ndarray, ramp: Ramp) -> np.ndarray:
    n = len(ramp.chars)
    if n == 1:
        return np.zeros(lum.shape, dtype=np.int32)
    # dark pixel -> dense character (end of the ramp)
    idx = np.rint((255.0 - lum) / 255.0 * (n - 1)).astype(np.int32)
    return np.clip(idx, 0, n - 1)


# --------------------------------------------------------------------------
# public entry points
# --------------------------------------------------------------------------

def render(
    img: Image.Image,
    opt: Options | None = None,
    *,
    want_text: bool = False,
    want_image: bool = False,
    want_svg: bool = False,
) -> Result:
    opt = (opt or Options()).validate()
    started = time.perf_counter()

    try:
        ramp = build_ramp(opt.language, opt.mode, opt.charset)
    except FontUnavailable as exc:
        raise ValueError(str(exc)) from exc

    img = _adjust(prepare(img), opt)
    width, height = img.size
    # never ask for more cells across than there are pixels to fill them
    columns = max(1, min(int(opt.columns), width))
    columns, rows = grid_shape(width, height, columns, CELL_ASPECT[charsets.LANGUAGES[opt.language]["family"]])
    if columns * rows > 400_000:
        raise ValueError("输出网格过大，请减少列数")

    lum, rgb = _sample(img, columns, rows)
    idx = _indices(lum, ramp)
    chars = np.array(list(ramp.chars), dtype="<U1")

    text = None
    if want_text:
        grid = chars[idx]
        lines = ["".join(row).rstrip() for row in grid.tolist()]
        text = "\n".join(lines) + "\n"

    out_image = None
    if want_image:
        out_image = _draw(idx, rgb, chars, ramp, columns, rows, opt)

    svg = None
    if want_svg:
        svg = _draw_svg(idx, rgb, chars, ramp, columns, rows, opt)

    elapsed = int(round((time.perf_counter() - started) * 1000))
    return Result(text=text, image=out_image, svg=svg, columns=columns, rows=rows, elapsed_ms=elapsed)


def render_animation(
    frames: list[Image.Image],
    durations: list[int],
    opt: Options | None = None,
    progress=None,
) -> AnimationResult:
    opt = (opt or Options()).validate()
    if not frames:
        raise ValueError("动图没有可渲染的帧")
    started = time.perf_counter()

    try:
        ramp = build_ramp(opt.language, opt.mode, opt.charset)
    except FontUnavailable as exc:
        raise ValueError(str(exc)) from exc

    chars = np.array(list(ramp.chars), dtype="<U1")
    out_frames: list[Image.Image] = []
    columns = rows = 0
    aspect = CELL_ASPECT[charsets.LANGUAGES[opt.language]["family"]]
    for frame_index, frame in enumerate(frames, start=1):
        img = _adjust(prepare(frame), opt)
        width, height = img.size
        columns = max(1, min(int(opt.columns), width))
        columns, rows = grid_shape(width, height, columns, aspect)
        if columns * rows > 400_000:
            raise ValueError("输出网格过大，请减少列数")
        lum, rgb = _sample(img, columns, rows)
        idx = _indices(lum, ramp)
        out_frames.append(_draw(idx, rgb, chars, ramp, columns, rows, opt))
        if progress:
            progress(frame_index, len(frames))

    out_durations = [
        durations[i] if i < len(durations) else 100 for i in range(len(frames))
    ]
    elapsed = int(round((time.perf_counter() - started) * 1000))
    return AnimationResult(
        frames=out_frames,
        durations=out_durations,
        columns=columns,
        rows=rows,
        elapsed_ms=elapsed,
    )


def _draw(
    idx: np.ndarray,
    rgb: np.ndarray,
    chars: np.ndarray,
    ramp: Ramp,
    columns: int,
    rows: int,
    opt: Options,
) -> Image.Image:
    scale = int(opt.scale)
    adv = ramp.advance
    cell_h = ramp.cell_height

    if scale != 1:
        font = load_font(opt.language, charsets.LANGUAGES[opt.language]["family"], FONT_SIZE[charsets.LANGUAGES[opt.language]["family"]] * scale)
        adv_i = int(round(adv * scale))
        cell_hi = int(round(cell_h * scale))
        base = ramp.baseline_offset * scale
    else:
        font = ramp.font
        adv_i = int(adv)
        cell_hi = int(cell_h)
        base = ramp.baseline_offset

    out_w = adv_i * columns
    out_h = cell_hi * rows
    if opt.paper == "ink":
        bg, fg = 0, 255
    else:
        bg, fg = 255, 0

    mode = "RGB" if opt.color else "L"
    canvas = Image.new(mode, (out_w, out_h), (bg, bg, bg) if opt.color else bg)
    draw = ImageDraw.Draw(canvas)

    grid = chars[idx].tolist()
    if opt.color:
        # quantise to keep the number of draw calls down without visible loss
        colors = (np.clip(rgb, 0, 255) // 8 * 8 + 4).astype(np.uint8).tolist()
        for r in range(rows):
            y = r * cell_hi + base
            for c in range(columns):
                rr, gg, bb = colors[r][c]
                draw.text((c * adv_i, y), grid[r][c], font=font, fill=(rr, gg, bb))
    else:
        for r in range(rows):
            y = r * cell_hi + base
            row = "".join(grid[r])
            # one draw call per row: the font is monospace, so this lands
            # every glyph exactly on its cell
            draw.text((0, y), row, font=font, fill=fg)
    return canvas


def _draw_svg(
    idx: np.ndarray,
    rgb: np.ndarray,
    chars: np.ndarray,
    ramp: Ramp,
    columns: int,
    rows: int,
    opt: Options,
) -> str:
    scale = int(opt.scale)
    advance = max(1, int(round(ramp.advance * scale)))
    cell_height = max(1, int(round(ramp.cell_height * scale)))
    width = advance * columns
    height = cell_height * rows
    if opt.paper == "ink":
        background, foreground = "#000000", "#ffffff"
    else:
        background, foreground = "#ffffff", "#000000"
    font_size = max(1, int(round(FONT_SIZE[charsets.LANGUAGES[opt.language]["family"]] * scale)))
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
        % (width, height, width, height),
        '<rect width="100%%" height="100%%" fill="%s"/>' % background,
        '<g font-family="monospace" font-size="%dpx" xml:space="preserve">' % font_size,
    ]
    grid = chars[idx].tolist()
    if opt.color:
        colors = (np.clip(rgb, 0, 255) // 8 * 8 + 4).astype(np.uint8).tolist()
        for row in range(rows):
            baseline = int((row + 0.8) * cell_height)
            parts = ['<text y="%d">' % baseline]
            for col in range(columns):
                rr, gg, bb = colors[row][col]
                char = escape(grid[row][col])
                parts.append(
                    '<tspan x="%d" fill="#%02x%02x%02x">%s</tspan>'
                    % (col * advance, rr, gg, bb, char)
                )
            parts.append("</text>")
            lines.append("".join(parts))
    else:
        for row in range(rows):
            baseline = int((row + 0.8) * cell_height)
            lines.append(
                '<text x="0" y="%d" fill="%s">%s</text>'
                % (baseline, foreground, escape("".join(grid[row])))
            )
    lines.extend(["</g>", "</svg>"])
    return "".join(lines)
