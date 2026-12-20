import numpy as np
import pytest
from PIL import Image

from ascify import charsets, engine
from ascify.engine import Options


def gradient(w=320, h=240):
    x = np.linspace(0, 255, w, dtype=np.uint8)[None, :].repeat(h, 0)
    return Image.fromarray(np.dstack([x, x, x]), "RGB")


# ---------------------------------------------------------------- ramps

@pytest.mark.parametrize("language", sorted(charsets.LANGUAGES))
@pytest.mark.parametrize("mode", sorted(charsets.MODES))
def test_ramp_is_full_length_and_deduplicated(language, mode):
    ramp = engine.build_ramp(language, mode)
    n = charsets.MODES[mode]
    assert len(ramp.chars) == n
    assert len(set(ramp.chars)) == n
    assert ramp.advance > 0
    assert ramp.cell_height > 0


def test_ramp_is_ordered_light_to_dark():
    ramp = engine.build_ramp("english", "complex")
    ink = engine._measure_ink(
        ramp.chars, ramp.font, int(ramp.advance), int(ramp.cell_height)
    )
    # measurement is discrete, so allow a hair of noise between neighbours
    assert all(b >= a - 1.0 for a, b in zip(ink, ink[1:]))
    assert ink[-1] - ink[0] > 40


def test_cjk_cells_are_square_latin_cells_are_tall():
    latin = engine.build_ramp("english", "simple")
    cjk = engine.build_ramp("chinese", "simple")
    assert latin.cell_height == pytest.approx(latin.advance * 2, rel=0.01)
    assert cjk.cell_height == pytest.approx(cjk.advance, rel=0.01)


# ---------------------------------------------------------------- text

def test_text_grid_matches_columns_and_rows():
    result = engine.render(gradient(640, 480), Options(columns=80), want_text=True)
    lines = result.text.rstrip("\n").split("\n")
    assert result.columns == 80
    assert len(lines) == result.rows
    assert max(len(line) for line in lines) <= 80
    assert len(lines[0]) >= 60


def test_black_is_densest_and_white_is_lightest():
    ramp = engine.build_ramp("english", "simple")
    black = Image.new("RGB", (200, 120), (0, 0, 0))
    white = Image.new("RGB", (200, 120), (255, 255, 255))

    dark = engine.render(black, Options(columns=40), want_text=True).text
    light = engine.render(white, Options(columns=40), want_text=True).text

    assert set(dark.replace("\n", "")) == {ramp.chars[-1]}
    # whitespace is trimmed, so a white image may legitimately be blank
    assert set(light.replace("\n", "")) <= {ramp.chars[0]}


def test_gradient_darkens_left_to_right_in_output():
    # image goes dark left -> white right, so the first row should go dense -> sparse
    ramp = engine.build_ramp("english", "simple")
    result = engine.render(
        gradient(400, 300), Options(columns=60, mode="simple"), want_text=True
    )
    first = result.text.split("\n")[0]
    positions = [ramp.chars.index(ch) for ch in first]
    assert positions == sorted(positions, reverse=True)


def test_unknown_language_is_a_value_error():
    with pytest.raises(ValueError):
        engine.build_ramp("klingon", "simple")


# ---------------------------------------------------------------- options

@pytest.mark.parametrize(
    "kwargs",
    [
        {"mode": "ultra"},
        {"language": "klingon"},
        {"columns": 4},
        {"columns": 9999},
        {"paper": "glass"},
        {"scale": 0},
        {"scale": 9},
    ],
)
def test_options_are_validated(kwargs):
    with pytest.raises(ValueError):
        engine.render(Image.new("RGB", (32, 32)), Options(**kwargs))


# ---------------------------------------------------------------- sheet

def test_sheet_dimensions_follow_columns_and_cell_metrics():
    ramp = engine.build_ramp("english", "complex")
    result = engine.render(
        gradient(400, 300), Options(columns=50, scale=2), want_text=False, want_image=True
    )
    expected_w = 50 * int(ramp.advance) * 2
    expected_h = result.rows * int(ramp.cell_height) * 2
    assert result.image.size == (expected_w, expected_h)
    assert result.image.mode == "L"


def test_paper_flips_the_background():
    white = Image.new("RGB", (120, 120), (255, 255, 255))
    bone = engine.render(white, Options(columns=24, paper="bone"), want_image=True).image
    ink = engine.render(white, Options(columns=24, paper="ink"), want_image=True).image
    assert bone.getpixel((3, 3)) == 255
    assert ink.getpixel((3, 3)) == 0


def test_colour_mode_returns_rgb_and_keeps_the_hue():
    red = Image.new("RGB", (160, 120), (220, 40, 30))
    result = engine.render(red, Options(columns=24, color=True), want_image=True).image
    assert result.mode == "RGB"
    pixels = np.asarray(result).reshape(-1, 3)
    # some pixels are the white paper, the rest are red glyphs - never grey
    glyph = pixels[pixels.sum(axis=1) < 600]
    assert len(glyph) > 0
    assert glyph[:, 0].mean() > glyph[:, 1].mean() + 40
    assert glyph[:, 0].mean() > glyph[:, 2].mean() + 40


# ---------------------------------------------------------------- inputs

def test_decode_rejects_garbage():
    with pytest.raises(ValueError):
        engine.decode(b"definitely not an image")


def test_decode_accepts_png_and_jpeg():
    import io

    for fmt in ("PNG", "JPEG"):
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), (100, 150, 200)).save(buf, fmt)
        img = engine.decode(buf.getvalue())
        assert img.size == (64, 48)
        assert img.mode == "RGB"


def test_transparency_is_composited_onto_white():
    rgba = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    out = engine.prepare(rgba)
    assert out.mode == "RGB"
    assert out.getpixel((5, 5)) == (255, 255, 255)


def test_exif_orientation_is_applied():
    import io

    img = Image.new("RGB", (200, 100), (10, 10, 10))
    exif = img.getexif()
    exif[0x0112] = 6  # rotate 90 CW on display
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    out = engine.decode(buf.getvalue())
    assert out.size == (100, 200)


# ---------------------------------------------------------------- animation

def _gif_bytes(frames=3, durations=(100, 200, 300)):
    imgs = []
    for i in range(frames):
        im = Image.new("RGB", (80, 60), (i * 60, 40, 200 - i * 50))
        imgs.append(im)
    import io as _io

    buf = _io.BytesIO()
    durs = [durations[i % len(durations)] for i in range(frames)]
    imgs[0].save(
        buf, format="GIF", save_all=True, append_images=imgs[1:],
        duration=durs, loop=0,
    )
    return buf.getvalue()


def test_decode_frames_reads_gif_frames_and_durations():
    src = engine.decode_frames(_gif_bytes(), max_frames=10)
    assert src.animated
    assert len(src.frames) == 3
    assert src.durations == [100, 200, 300]
    with pytest.raises(ValueError):
        engine.decode_frames(_gif_bytes(6), max_frames=3)


def test_inspect_image_reports_animation():
    info = engine.inspect_image(_gif_bytes())
    assert info["width"] == 80 and info["height"] == 60
    assert info["frames"] == 3 and info["animated"] is True
    assert info["duration_ms"] == 600


def test_render_animation_returns_every_frame():
    src = engine.decode_frames(_gif_bytes(), max_frames=10)
    out = engine.render_animation(
        src.frames, src.durations, Options(columns=20, scale=1, mode="simple")
    )
    assert len(out.frames) == 3
    assert out.durations == [100, 200, 300]
    assert out.columns == 20
    assert out.frames[0].size == (out.frames[1].size)


def test_webp_animation_input_keeps_durations():
    import io as _io

    frames = [Image.new("RGB", (60, 40), (i * 60, 100, 50)) for i in range(4)]
    buf = _io.BytesIO()
    frames[0].save(
        buf, format="WEBP", save_all=True, append_images=frames[1:],
        duration=[80, 120, 160, 200], loop=0,
    )
    data = buf.getvalue()
    src = engine.decode_frames(data, max_frames=10)
    assert src.durations == [80, 120, 160, 200]
    info = engine.inspect_image(data)
    assert info["frames"] == 4 and info["duration_ms"] == 560
