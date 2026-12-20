# Ascify

**把图片转换成字符画。** Ascify 是一个可自行部署的网页应用和 Python 命令行工具，支持将照片及 GIF / WebP 动图转换为文本、PNG、SVG、GIF 或 WebP。

开发者：[CBA](https://cba.li)

## 功能

- 支持 11 种语言字符集，每种语言提供简洁和细腻两档字符密度。
- 实时预览，可调整列数、纸张颜色、彩色输出、亮度、对比度、反色和自定义字符。
- 支持 GIF 与动态 WebP 输入；动图渲染显示帧进度，可下载为 GIF。
- 支持导出 TXT、PNG、SVG、GIF 和 WebP；字符结果可复制为纯文本、Markdown 或 HTML。
- 提供预设、可分享的设置链接，以及保存在本机浏览器中的最近作品。
- 服务端不保存上传图片；提供有容量限制的渲染缓存、上传与像素限制，以及客户端限速。

## Docker Compose 部署

需要安装 Docker Engine 和 Docker Compose 插件。

```sh
git clone <仓库地址> Ascify
cd Ascify
docker compose up -d --build
```

打开 <http://127.0.0.1:8002/> 使用工具。添加 `?sample=1` 可自动载入项目示例图。健康检查地址为 <http://127.0.0.1:8002/health>。

默认监听 `0.0.0.0:8002`，并映射到容器的 `8000` 端口。修改宿主机端口时，在项目根目录创建或编辑 `.env`：

```dotenv
ASCIFY_PORT=8083
```

如只需本机访问，可同时设置：

```dotenv
ASCIFY_HOST=127.0.0.1
```

修改 Compose 配置后执行 `docker compose up -d --build`。查看日志：`docker compose logs --tail=100 -f ascify`；停止服务：`docker compose down`。

## 本地运行

需要 Python 3.10 或更新版本，以及 DejaVu Sans Mono 和 Noto Sans CJK 字体。Debian / Ubuntu 可安装 `fonts-dejavu-core` 与 `fonts-noto-cjk`。

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn ascify.app:app --reload --port 8002
```

字体会依次从 `ASCIFY_FONT_DIR`、项目内的 `./fonts` 和系统字体目录中查找。访问 `/health` 可查看当前选中的字体。

## 命令行

CLI 支持输出 TXT 或 PNG：

```sh
python -m ascify.cli static/sample.jpg -o out.txt --columns 120
python -m ascify.cli static/sample.jpg -o out.png --language chinese --color
```

安装项目后可运行 `ascify --help` 查看所有参数。

## HTTP API

交互式接口文档位于 `/api/docs`。

### 图片渲染

`POST /api/render` 接收 multipart 表单，必须提供 `file` 字段，并可使用以下参数：

| 参数 | 取值 | 默认值 |
| --- | --- | --- |
| `format` | `txt`、`png`、`svg`、`gif`、`webp` | `txt` |
| `mode` | `simple`、`complex` | `complex` |
| `language` | `english`、`german`、`french`、`spanish`、`italian`、`portuguese`、`polish`、`russian`、`chinese`、`japanese`、`korean` | `english` |
| `columns` | 16–400 | `150` |
| `paper` | `bone`、`ink` | `ink` |
| `color` | `true`、`false` | `false` |
| `scale` | 1–4 | `2` |
| `brightness`、`contrast` | -100–100 | `0` |
| `invert` | `true`、`false` | `false` |
| `charset` | 最多 120 个字符的自定义字符集 | 空（使用语言字符集） |

示例：

```sh
curl -fsS -o sheet.png \
  -F file=@static/sample.jpg \
  -F language=chinese -F color=true -F format=png \
  http://127.0.0.1:8002/api/render
```

`POST /api/inspect` 接收 `file`，返回图片尺寸、帧数、动画状态和时长。`GET /api/options` 返回支持的选项，`GET /api/ramp` 返回指定语言和模式的字符梯度。

网页端通过 `POST /api/render-job`、`GET /api/render-job/{id}` 和 `GET /api/render-job/{id}/result` 获取动图渲染进度；发送 `DELETE /api/render-job/{id}` 可取消任务。也可以直接通过 `/api/render` 同步渲染 GIF / WebP。动图输入的 TXT 和 PNG 输出只使用第一帧。

渲染成功时，响应头包含 `X-Ascify-Columns`、`X-Ascify-Rows` 和 `X-Ascify-Ms`。动图结果还包含 `X-Ascify-Frames` 和 `X-Ascify-Animated`。`X-Ascify-Cache` 表示缓存命中或未命中。

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `ASCIFY_PORT` | `8002` | Compose 映射到宿主机的端口 |
| `ASCIFY_HOST` | `0.0.0.0` | Compose 宿主机监听地址 |
| `ASCIFY_MAX_UPLOAD_MB` | `12` | 上传文件大小上限 |
| `ASCIFY_MAX_PIXELS` | `24000000` | 图片解码像素上限 |
| `ASCIFY_MAX_FRAMES` | `72` | 动图最大帧数 |
| `ASCIFY_MAX_RENDER_SECONDS` | `45` | 渲染等待超时 |
| `ASCIFY_RENDER_CACHE_ITEMS` | `32` | 缓存结果数量上限；设为 `0` 关闭缓存 |
| `ASCIFY_RENDER_CACHE_MB` | `128` | 渲染缓存内存上限；设为 `0` 关闭缓存 |
| `ASCIFY_RATE_LIMIT` | `40` | 每个客户端在一个限速窗口内的请求数；设为 `0` 关闭限速 |
| `ASCIFY_RATE_WINDOW` | `60` | 限速窗口，单位为秒 |
| `ASCIFY_FONT_DIR` | — | 本地运行时的可选字体目录 |

限速器和渲染缓存仅在当前进程内共享。使用多个 worker 或面向公网部署时，建议在反向代理层配置共享限速。

## 开发与测试

安装开发依赖并运行测试：

```sh
pip install -e '.[dev]'
pytest -q
```

本地开发、冒烟检查和 Docker 操作详见 [DEVELOPMENT.md](DEVELOPMENT.md)。

## 说明

- Ascify 不会持久保存上传图片。Web 框架可能会在请求期间临时缓冲上传内容，请求结束后会丢弃。
- 支持静态图片和 GIF / WebP 动图，不处理视频或音频。
- Docker 镜像安装可再分发的 DejaVu 和 Noto 字体；项目仓库不包含字体文件。
- 动图渲染需要较多 CPU 资源，可通过上述环境变量调整帧数和渲染超时。
