"""Command line interface, for parity with the original scripts.

    ascify photo.jpg -o photo.txt
    ascify photo.jpg -o photo.png --language chinese --columns 120 --color
"""

from __future__ import annotations

import argparse
import sys

from . import charsets, engine
from .engine import Options


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ascify", description="把图片转换成字符画。")
    p.add_argument("input", help="源图片路径")
    p.add_argument("-o", "--output", required=True, help=".txt 或 .png 输出路径")
    p.add_argument("-m", "--mode", default="complex", choices=sorted(charsets.MODES))
    p.add_argument(
        "-l", "--language", default="english", choices=sorted(charsets.LANGUAGES)
    )
    p.add_argument("-c", "--columns", type=int, default=150)
    p.add_argument(
        "--paper", default=engine.DEFAULT_OPTIONS["paper"], choices=list(engine.PAPERS)
    )
    p.add_argument("--color", action="store_true", help="使用原图颜色（仅 PNG）")
    p.add_argument("-s", "--scale", type=int, default=2, help="输出放大倍数，1-4")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    opt = Options(
        mode=args.mode,
        language=args.language,
        columns=args.columns,
        paper=args.paper,
        color=args.color,
        scale=args.scale,
    )
    wants_png = args.output.lower().endswith(".png")

    with open(args.input, "rb") as fh:
        try:
            image = engine.decode(fh.read())
        except ValueError:
            print(
                "错误：%s 不是可读取的图片" % args.input, file=sys.stderr
            )
            return 2

    try:
        result = engine.render(
            image, opt, want_text=not wants_png, want_image=wants_png
        )
    except ValueError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 2

    if wants_png:
        assert result.image is not None
        result.image.save(args.output)
    else:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(result.text or "")

    print(
        "%d x %d 字符 -> %s (%d ms)"
        % (result.columns, result.rows, args.output, result.elapsed_ms),
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
