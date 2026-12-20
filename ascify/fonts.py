"""Font discovery and loading.

Ascify never ships a font it is not allowed to redistribute. It looks up
freely licensed families first (DejaVu, Noto, Source Han, Liberation,
JetBrains Mono) and only falls back to whatever else is installed.

Search order:
  1. $ASCIFY_FONT_DIR
  2. <project>/fonts
  3. common system font directories
"""

from __future__ import annotations

import functools
import os
from pathlib import Path

from PIL import ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent

system_dirs = [
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/.local/share/fonts"),
    "/Library/Fonts",
    "/System/Library/Fonts",
    os.path.expanduser("~/Library/Fonts"),
    "/cygdrive/c/Windows/Fonts",
    "C:/Windows/Fonts",
]

LATIN_CANDIDATES = (
    "DejaVuSansMono-Bold.ttf",
    "NotoSansMono-Bold.ttf",
    "JetBrainsMono-Bold.ttf",
    "JetBrainsMonoNLNerdFont-Bold.ttf",
    "LiberationMono-Bold.ttf",
    "UbuntuMono-Bold.ttf",
    "DejaVuSansMono.ttf",
    "NotoSansMono-Regular.ttf",
)

# Ordered roughly by quality for character art. Everything above the last
# two lines is freely redistributable.
CJK_CANDIDATES = (
    "NotoSansCJK-Bold.ttc",
    "NotoSansCJKsc-Bold.otf",
    "NotoSansSC-Bold.otf",
    "SourceHanSansCN-Heavy.otf",
    "SourceHanSansCN-Bold.otf",
    "NotoSansCJK-Regular.ttc",
    "NotoSansCJKsc-Regular.otf",
    "NotoSansSC-Regular.otf",
    "SourceHanSansCN-Regular.otf",
    "wqy-zenhei.ttc",
    "wqy-microhei.ttc",
    # Proprietary, present on some desktops only. Never bundled by Ascify;
    # if you deploy this service, install fonts-noto-cjk instead.
    "simhei.ttf",
    "simsun.ttc",
    "arial-unicode.ttf",
)

CJK_LANGS = {"chinese": "SC", "japanese": "JP", "korean": "KR"}

_MAX_WALK_FILES = 6000


@functools.lru_cache(maxsize=1)
def font_index() -> dict[str, str]:
    """lowercase basename -> absolute path for every installed font."""
    dirs: list[str] = []
    env = os.environ.get("ASCIFY_FONT_DIR")
    if env:
        dirs.extend(p for p in env.split(os.pathsep) if p)
    dirs.append(str(PROJECT_ROOT / "fonts"))
    dirs.extend(system_dirs)

    index: dict[str, str] = {}
    seen_dirs: set[str] = set()
    count = 0
    for base in dirs:
        base = os.path.abspath(os.path.expanduser(base))
        if not os.path.isdir(base) or base in seen_dirs:
            continue
        seen_dirs.add(base)
        for root, subdirs, files in os.walk(base):
            depth = root[len(base):].count(os.sep)
            if depth >= 4:
                subdirs[:] = []
            for name in files:
                if not name.lower().endswith((".ttf", ".otf", ".ttc", ".otc")):
                    continue
                key = name.lower()
                index.setdefault(key, os.path.join(root, name))
                count += 1
                if count > _MAX_WALK_FILES:
                    return index
    return index


class FontUnavailable(RuntimeError):
    """No usable font for the requested script is installed."""


@functools.lru_cache(maxsize=16)
def resolve_font_path(family: str) -> str:
    candidates = LATIN_CANDIDATES if family == "latin" else CJK_CANDIDATES
    index = font_index()
    for name in candidates:
        hit = index.get(name.lower())
        if hit:
            return hit
    raise FontUnavailable(
        "找不到 %r 对应的字体。请安装 fonts-noto-cjk 或 fonts-dejavu，"
        "或把 ASCIFY_FONT_DIR 指向包含字体的目录。" % family
    )


def _pick_ttc_index(path: str, language: str) -> int:
    """Noto CJK ships SC/TC/JP/KR faces in a single .ttc; pick the right one."""
    if not path.lower().endswith((".ttc", ".otc")):
        return 0
    want = CJK_LANGS.get(language)
    if not want:
        return 0
    for i in range(10):
        try:
            family = (ImageFont.truetype(path, 12, index=i).getname()[0] or "")
        except OSError:
            break
        if want in family.upper():
            return i
    return 0


@functools.lru_cache(maxsize=64)
def load_font(language: str, family: str, size: int) -> ImageFont.FreeTypeFont:
    path = resolve_font_path(family)
    index = _pick_ttc_index(path, language) if family == "cjk" else 0
    return ImageFont.truetype(path, size, index=index)


def describe() -> dict:
    """What the server found - surfaced in /api/health for troubleshooting."""
    out = {}
    for family in ("latin", "cjk"):
        try:
            out[family] = os.path.basename(resolve_font_path(family))
        except FontUnavailable:
            out[family] = None
    return out
