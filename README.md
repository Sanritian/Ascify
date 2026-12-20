# Ascify

**Turn images into character art.** Ascify is a self-hosted web app and Python CLI for converting photos and animated GIF/WebP files into text, PNG, SVG, GIF, or WebP output.

[Developer: CBA](https://cba.li)

## Features

- 11 language-aware character sets, each with simple and detailed density ramps.
- Live preview with adjustable columns, paper color, color output, brightness, contrast, inversion, and custom characters.
- GIF and animated WebP input with frame progress and GIF download.
- TXT, PNG, SVG, GIF, and WebP export; copy text as plain text, Markdown, or HTML.
- Presets, shareable settings links, and a local list of recent images.
- In-memory image processing, bounded render cache, upload and pixel limits, and per-client rate limiting.

## Run with Docker Compose

Requirements: Docker Engine and the Compose plugin.

```sh
git clone <repository-url> Ascify
cd Ascify
docker compose up -d --build
```

Open <http://127.0.0.1:8002/>. Add `?sample=1` to load the included sample image. Check service health at <http://127.0.0.1:8002/health>.

By default, Compose listens on `0.0.0.0:8002` and forwards to the container's port `8000`. To change the host port, create or edit `.env`:

```dotenv
ASCIFY_PORT=8083
```

To bind only on the local machine, also set:

```dotenv
ASCIFY_HOST=127.0.0.1
```

Apply Compose setting changes with `docker compose up -d --build`. View logs with `docker compose logs --tail=100 -f ascify`; stop the service with `docker compose down`.

## Run locally

Requires Python 3.10+ and DejaVu Sans Mono and Noto Sans CJK system fonts (Debian/Ubuntu: `fonts-dejavu-core fonts-noto-cjk`).

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn ascify.app:app --reload --port 8002
```

The font resolver checks `ASCIFY_FONT_DIR`, `./fonts`, and system font directories. `/health` reports the fonts currently selected.

## Use the CLI

The CLI writes text or PNG files:

```sh
python -m ascify.cli static/sample.jpg -o out.txt --columns 120
python -m ascify.cli static/sample.jpg -o out.png --language chinese --color
```

Use `ascify --help` to see available arguments after installing the package.

## HTTP API

Interactive documentation is available at `/api/docs`.

### Render

`POST /api/render` accepts a multipart form with the required `file` field and these options:

| Field | Values | Default |
| --- | --- | --- |
| `format` | `txt`, `png`, `svg`, `gif`, `webp` | `txt` |
| `mode` | `simple`, `complex` | `complex` |
| `language` | `english`, `german`, `french`, `spanish`, `italian`, `portuguese`, `polish`, `russian`, `chinese`, `japanese`, `korean` | `english` |
| `columns` | 16–400 | `150` |
| `paper` | `bone`, `ink` | `ink` |
| `color` | `true`, `false` | `false` |
| `scale` | 1–4 | `2` |
| `brightness`, `contrast` | -100–100 | `0` |
| `invert` | `true`, `false` | `false` |
| `charset` | Custom characters, up to 120 characters | Empty (use language ramp) |

Example:

```sh
curl -fsS -o sheet.png \
  -F file=@static/sample.jpg \
  -F language=chinese -F color=true -F format=png \
  http://127.0.0.1:8002/api/render
```

`POST /api/inspect` accepts `file` and returns image dimensions, frame count, animation status, and duration. `GET /api/options` returns supported settings, and `GET /api/ramp` returns the character ramp for a language and mode.

The web app uses `POST /api/render-job`, `GET /api/render-job/{id}`, and `GET /api/render-job/{id}/result` for animated progress. Send `DELETE /api/render-job/{id}` to cancel an active task. Direct GIF/WebP rendering through `/api/render` is also supported. Animated TXT and PNG output use the first frame.

Successful render responses include `X-Ascify-Columns`, `X-Ascify-Rows`, and `X-Ascify-Ms`. Animated output also includes `X-Ascify-Frames` and `X-Ascify-Animated`. `X-Ascify-Cache` indicates a cache hit or miss.

## Configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `ASCIFY_PORT` | `8002` | Host port in Compose |
| `ASCIFY_HOST` | `0.0.0.0` | Host bind address in Compose |
| `ASCIFY_MAX_UPLOAD_MB` | `12` | Maximum uploaded file size |
| `ASCIFY_MAX_PIXELS` | `24000000` | Maximum decoded image pixels |
| `ASCIFY_MAX_FRAMES` | `72` | Maximum animation frames |
| `ASCIFY_MAX_RENDER_SECONDS` | `45` | Render wait timeout |
| `ASCIFY_RENDER_CACHE_ITEMS` | `32` | Maximum cached render results; `0` disables cache |
| `ASCIFY_RENDER_CACHE_MB` | `128` | Render cache memory limit; `0` disables cache |
| `ASCIFY_RATE_LIMIT` | `40` | Requests per client per window; `0` disables limiting |
| `ASCIFY_RATE_WINDOW` | `60` | Rate limit window in seconds |
| `ASCIFY_FONT_DIR` | — | Optional font directory for local runs |

The rate limiter and render cache are in-process. For multiple workers or public deployments, put shared rate limiting at a reverse proxy.

## Development

Install development dependencies and run the test suite:

```sh
pip install -e '.[dev]'
pytest -q
```

See [DEVELOPMENT.md](DEVELOPMENT.md) for local setup, smoke checks, and Docker workflows.

## Notes

- Ascify does not persist uploaded images; request uploads may be temporarily buffered by the web framework and are discarded after the request.
- Ascify handles still images and GIF/WebP animations; it does not process video or audio.
- Docker installs redistributable DejaVu and Noto fonts. The repository does not bundle fonts.
- Animation rendering is CPU intensive; the frame limit and render timeout can be adjusted with the environment variables above.
