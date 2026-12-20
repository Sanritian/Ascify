import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run(
        [sys.executable, "-m", "ascify.cli", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


def make_input(tmp_path):
    src = tmp_path / "in.png"
    Image.new("RGB", (160, 120), (90, 90, 90)).save(src)
    return str(src)


def test_cli_writes_text(tmp_path):
    out = tmp_path / "out.txt"
    proc = run(make_input(tmp_path), "-o", str(out), "-c", "40", "-m", "simple")
    assert proc.returncode == 0, proc.stderr
    assert out.read_text(encoding="utf-8").strip()
    assert "40 x" in proc.stderr


def test_cli_writes_png(tmp_path):
    out = tmp_path / "out.png"
    proc = run(make_input(tmp_path), "-o", str(out), "-c", "40", "--color")
    assert proc.returncode == 0, proc.stderr
    img = Image.open(out)
    assert img.mode == "RGB"


def test_cli_reports_bad_input(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_text("not an image", encoding="utf-8")
    proc = run(str(bad), "-o", str(tmp_path / "out.txt"))
    assert proc.returncode == 2
    assert "不是" in proc.stderr


def test_cli_rejects_bad_options(tmp_path):
    out = tmp_path / "out.txt"
    proc = run(make_input(tmp_path), "-o", str(out), "-c", "5")
    assert proc.returncode == 2
    assert "错误" in proc.stderr
