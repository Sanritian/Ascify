import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from ascify import app as app_module
from ascify.app import app


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    monkeypatch.setattr(app_module, "RATE_LIMIT", 0)
    app_module._hits.clear()


def png_bytes(w=160, h=120, colour=(140, 140, 140)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "PNG")
    return buf.getvalue()


def post(client, fmt="txt", payload=None, filename="in.png", **fields):
    files = {"file": (filename, payload if payload is not None else png_bytes(), "image/png")}
    form = {"format": fmt}
    form.update({k: str(v) for k, v in fields.items()})
    return client.post("/api/render", files=files, data=form)


# ------------------------------------------------------------------ meta

def test_health_lists_fonts_and_limits(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["fonts"]["latin"]
    assert body["limits"]["max_columns"] == 400
    assert client.get("/health").json() == body


def test_options_describe_the_ui(client):
    body = client.get("/api/options").json()
    keys = {lang["key"] for lang in body["languages"]}
    assert {"english", "chinese", "japanese", "korean", "russian"} <= keys
    assert {mode["key"] for mode in body["modes"]} == {"simple", "complex"}
    assert body["defaults"]["columns"] == 150


def test_ramp_endpoint_returns_the_alphabet(client):
    body = client.get("/api/ramp", params={"language": "english", "mode": "simple"}).json()
    assert body["count"] == 10
    assert len(body["ramp"]) == 10
    assert client.get("/api/ramp", params={"language": "klingon"}).status_code == 400


def test_index_serves_the_front_end(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Ascify" in res.text
    assert "text/html" in res.headers["content-type"]


# ---------------------------------------------------------------- render

def test_render_txt(client):
    res = post(client, "txt", columns=40, language="english", mode="simple")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/plain")
    assert "charset=utf-8" in res.headers["content-type"]
    assert int(res.headers["X-Ascify-Columns"]) == 40
    assert int(res.headers["X-Ascify-Rows"]) > 0
    assert int(res.headers["X-Ascify-Ms"]) >= 0
    assert res.text.strip()
    assert res.headers["cache-control"] == "no-store"


def test_render_png(client):
    res = post(client, "png", columns=30, color="true", scale=2)
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert res.content[:8] == b"\x89PNG\r\n\x1a\n"
    img = Image.open(io.BytesIO(res.content))
    assert img.width > 0 and img.height > 0


def test_render_accepts_every_language(client):
    for lang in ("english", "chinese", "japanese", "korean", "russian"):
        res = post(client, "txt", columns=30, language=lang, mode="simple")
        assert res.status_code == 200, lang


def test_bad_format_is_rejected(client):
    assert post(client, "pdf").status_code == 400


def test_bad_language_is_rejected(client):
    res = post(client, "txt", language="klingon")
    assert res.status_code == 400
    assert "未知语言" in res.json()["error"]


def test_columns_out_of_range_is_rejected(client):
    assert post(client, "txt", columns=1).status_code == 400
    assert post(client, "txt", columns=5000).status_code == 400


def test_non_image_upload_is_rejected(client):
    res = post(client, "txt", payload=b"<html>not an image</html>", filename="x.png")
    assert res.status_code == 400
    assert "图片" in res.json()["error"]


def test_empty_upload_is_rejected(client):
    res = post(client, "txt", payload=b"")
    assert res.status_code == 400


def test_upload_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr(app_module, "MAX_UPLOAD_BYTES", 200)
    res = post(client, "txt", payload=png_bytes(400, 400))
    assert res.status_code == 413


def test_rate_limit_returns_429(client, monkeypatch):
    monkeypatch.setattr(app_module, "RATE_LIMIT", 2)
    monkeypatch.setattr(app_module, "RATE_WINDOW", 60)
    app_module._hits.clear()

    assert post(client, "txt", columns=20).status_code == 200
    assert post(client, "txt", columns=20).status_code == 200
    blocked = post(client, "txt", columns=20)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


# --------------------------------------------------------- enhanced features

def make_gif_bytes(frames=3):
    imgs = [Image.new("RGB", (80, 60), (i * 70, 50, 180 - i * 40)) for i in range(frames)]
    buf = io.BytesIO()
    imgs[0].save(
        buf, format="GIF", save_all=True, append_images=imgs[1:],
        duration=[100, 150, 200][:frames], loop=0,
    )
    return buf.getvalue()


def test_inspect_endpoint_reports_animation(client):
    res = client.post(
        "/api/inspect",
        files={"file": ("anim.gif", make_gif_bytes(), "image/gif")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["animated"] is True
    assert body["frames"] == 3
    assert body["width"] == 80


def test_gif_and_webp_animation_outputs(client):
    files = {"file": ("anim.gif", make_gif_bytes(), "image/gif")}
    for fmt, mime in (("gif", "image/gif"), ("webp", "image/webp")):
        res = client.post(
            "/api/render", files=files,
            data={"format": fmt, "columns": "20", "scale": "1", "color": "true"},
        )
        assert res.status_code == 200, res.text
        assert res.headers["content-type"] == mime
        assert res.headers["x-ascify-frames"] == "3"
        assert res.headers["x-ascify-animated"] == "true"
        img = Image.open(io.BytesIO(res.content))
        assert getattr(img, "n_frames", 1) == 3
        assert img.width > 0 and img.height > 0


def test_static_image_can_be_saved_as_single_frame_gif(client):
    res = post(client, "gif", columns=20, scale=1)
    assert res.status_code == 200
    assert res.headers["x-ascify-frames"] == "1"
    assert res.headers["x-ascify-animated"] == "false"


def test_options_exposes_animation_limit(client):
    body = client.get("/api/options").json()
    assert body["limits"]["max_frames"] >= 1
    assert "chars_max" not in body["limits"]
    assert "rotate" not in body["defaults"]
