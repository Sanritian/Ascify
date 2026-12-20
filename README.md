# Ascify · 图片转字符画

Ascify 是一个自托管的图片转字符画服务。上传一张照片或动图，返回字符网格（纯文本）、字符图（PNG）或字符动图（GIF / WebP）。默认使用宿主机的 **8002** 端口，不占用 8000 和 8001。

- 支持 11 种字符集：英语、德语、法语、西班牙语、意大利语、葡萄牙语、波兰语、俄语、中文、日语、韩语。
- 每套字符集有 10 个字符（simple）和 70 个字符（complex）两档，按字形的实际墨量排序，灰度过渡均匀。
- 输出可以选墨黑底（默认）或米白纸底，可以按原图取色，可以放大 1–4 倍。
- 网页端上传静态图片时自动开启原图取色，并按浏览器语言自动选择字符集。
- 动图输入（GIF / WebP）会逐帧渲染成字符动图，网页直接预览并下载 GIF；纯文本和 PNG 取第一帧。
- 网页端实时预览：调列数、切字符集、换纸色都会立刻重排；支持拖拽、粘贴和示例图。
- 服务端全程在内存里处理，不落盘；同一套引擎也提供命令行。

## Docker Compose 部署

### 1. 准备环境

确保 Docker 已启动、当前用户有权限访问 Docker，并安装了 Compose 插件。以下命令使用 `docker compose`（中间是空格）：

```sh
docker version
docker compose version
```

镜像自带 Python 3.14、DejaVu Sans Mono（拉丁字母）和 Noto Sans CJK（中文、日文、韩文），不需要在宿主机安装 Python，也不需要额外配置字体。

### 2. 构建并启动

首次部署：

```sh
git clone <你的仓库地址> Ascify
cd Ascify
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

已有源码的用户直接进入项目根目录，从 `docker compose config --quiet` 开始运行。默认把宿主机的 `0.0.0.0:8002` 映射到容器的 `8000` 端口，接受本机和外部 IPv4 连接。远程访问时，把下表地址里的 `127.0.0.1` 换成服务器的公网 IP；服务器需要有可达的公网 IP，防火墙和云安全组也要允许可信来源访问 TCP 8002。

| 用途 | 默认地址 |
| --- | --- |
| 网页 | `http://127.0.0.1:8002/` |
| 网页（带示例图） | `http://127.0.0.1:8002/?sample=1` |
| 健康检查 | `http://127.0.0.1:8002/health` |
| API 基础地址 | `http://127.0.0.1:8002/api/` |

### 3. 验证服务

```sh
curl -fsS http://127.0.0.1:8002/health
curl -fsS -F file=@static/sample.jpg -F columns=60 -F mode=simple http://127.0.0.1:8002/api/render | head
```

第一条命令返回的 JSON 中应包含 `"status":"ok"`，`fonts` 里的 `latin` 和 `cjk` 都不应为 `null`。第二条应输出 60 列宽的字符画。还可以另存一张不依赖外部网络的渲染图：

```sh
curl -fsS -o sheet.png -F file=@static/sample.jpg -F language=chinese -F color=true -F format=png http://127.0.0.1:8002/api/render
```

### 4. 更换端口或限制监听地址（可选）

若本机的 8002 已被占用，在项目根目录创建 `.env`（已有则只修改对应项）：

```dotenv
ASCIFY_PORT=8083
```

如果只给同机应用或宿主机上的反向代理使用，可在 `.env` 设置 `ASCIFY_HOST=127.0.0.1`。修改后执行 `docker compose up -d --build` 使配置生效。当前 shell 中的同名变量优先于 `.env`。

### 5. 查看日志、更新与停止

以下命令均在项目根目录执行：

| 操作 | 命令 |
| --- | --- |
| 查看容器和端口 | `docker compose ps` |
| 跟踪最近的日志（按 Ctrl+C 退出，不会停止服务） | `docker compose logs --tail=100 -f ascify` |
| 拉取仓库更新并重建 | `git pull --ff-only`，然后执行 `docker compose up -d --build` |
| 本地修改源码后重新部署 | `docker compose up -d --build` |
| 停止并移除容器 | `docker compose down` |

## 网页使用

打开 `http://127.0.0.1:8002/`，把图片拖进左侧虚线框、直接粘贴，或点击选择文件。右侧是当前字符集对应的字符画预览；没有图片时会显示这套字符集从浅到深的全部字符。

- **字符数量**：10 或 70 个字符。
- **列数**：字符画宽度，16–320 列。图片本身小于这个列数时会被自动收窄到图片宽度。
- **纸张**：墨黑（默认，深底浅字）或米白纸（浅底深字）。
- **颜色**：开启后按原图取色，预览和下载都是渲染好的图片；上传静态图片时会自动开启，动图保持当前开关。
- **语言**：11 种语言，首次打开按浏览器语言自动选择，切换后立即重排。
- **动图**：选中 GIF / WebP 动图后，左侧显示原始动图与帧信息，右侧自动预览渲染后的字符动图，并出现`下载 GIF`按钮；字符数量、纸张、颜色同样作用于每一帧。
- **下载**：`下载 PNG` 下载字符图，`下载 GIF` 下载动图，`下载 TXT` 下载字符网格文本（动图为第一帧）。

## HTTP API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/health`、`/api/health` | 版本、实际使用的字体、限制 |
| `GET` | `/api/options` | 字符集、模式、纸张、默认值、限制 |
| `GET` | `/api/ramp?language=&mode=` | 某套设置使用的字符表（浅到深） |
| `POST` | `/api/inspect` | 读取图片元信息：宽高、帧数、是否动图、总时长 |
| `POST` | `/api/render` | 转换接口，返回 `text/plain`、`image/png`、`image/gif` 或 `image/webp` |
| `GET` | `/api/docs` | OpenAPI / Swagger 页面 |

`POST /api/render` 的表单字段：

| 字段 | 取值 | 默认 |
| --- | --- | --- |
| `file` | PNG、JPEG、WebP、GIF、BMP | 必填 |
| `format` | `txt`、`png`、`gif`、`webp` | `txt` |
| `mode` | `simple`（10 个字符）、`complex`（70 个字符） | `complex` |
| `language` | `english`、`german`、`french`、`spanish`、`italian`、`portuguese`、`polish`、`russian`、`chinese`、`japanese`、`korean` | `english`（网页端按浏览器语言自动识别） |
| `columns` | 16–400 | `150` |
| `paper` | `bone`（浅底）、`ink`（深底） | `ink` |
| `color` | `true` / `false`，按原图取色（仅 png） | `false` |
| `scale` | 1–4，输出放大倍数 | `2` |

响应头 `X-Ascify-Columns`、`X-Ascify-Rows`、`X-Ascify-Ms` 分别给出列数、行数和耗时；`gif` / `webp` 输出还带 `X-Ascify-Frames` 和 `X-Ascify-Animated`。错误统一返回 `{"error": "..."}`，状态码 400（输入有误）、413（文件过大）、422（字段格式错误）、429（限速）。

`/api/inspect` 同样接收 `file` 字段，返回：

```json
{"width": 240, "height": 160, "frames": 8, "animated": true, "duration_ms": 960}
```

动图输入超过 `ASCIFY_MAX_FRAMES`（默认 72 帧）会返回 400；`txt` 和 `png` 对动图只取第一帧。

```bash
curl -fsS -F file=@static/sample.jpg -F columns=100 -F format=txt \
     http://127.0.0.1:8002/api/render

curl -fsS -F file=@static/sample.jpg -F language=chinese -F paper=ink \
     -F color=true -F format=png http://127.0.0.1:8002/api/render -o sheet.png
```

## 配置项

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `ASCIFY_MAX_UPLOAD_MB` | `12` | 上传字节数上限 |
| `ASCIFY_MAX_PIXELS` | `24000000` | 解码像素上限，防解压炸弹 |
| `ASCIFY_MAX_FRAMES` | `72` | 动图最多渲染帧数 |
| `ASCIFY_RATE_LIMIT` | `40` | 每个客户端 IP 每窗口的转换次数，`0` 关闭 |
| `ASCIFY_RATE_WINDOW` | `60` | 限速窗口长度（秒） |
| `ASCIFY_FONT_DIR` | — | 额外字体目录，优先搜索 |

`ASCIFY_PORT`、`ASCIFY_HOST` 只被 `compose.yaml` 使用，其余变量都在 `compose.yaml` 里透传（`ASCIFY_FONT_DIR` 除外，容器内字体来自镜像）。

## 工作原理

1. 上传的图片用 Pillow 解码，按 EXIF 旋转，透明通道合成到白底。
2. 用 `Image.BOX` 把图片按面积平均缩到 `列数 × 行数`，每个格子就是它覆盖像素的真实均值。
3. 字符梯度由字体实测得出：把字符池里每个字按真实字体渲染一遍，测墨量，再按密度排序，再按密度等距取样出 10 或 70 个字符。结果按 `(语言, 模式)` 缓存。
4. 文本输出把每个格子的亮度映射成字符并去掉行尾空格；图片输出用同一套字体和度量把网格画出来，可选灰度或取色；动图对每一帧重复同样流程，再按原帧时长编码成循环 GIF / WebP。

单元格比例跟随文字系统：拉丁字母高宽比 2:1，中日韩字符 1:1。网页预览用的也是同样的比例，所以预览和下载的 PNG 形状一致。

## 字体与许可

Ascify 不分发任何字体文件。Docker 镜像从 Debian 安装 **DejaVu Sans Mono**（拉丁字母）和 **Noto Sans CJK**（中日韩），两者都可以自由再分发和商用。

原版 `ASCII-generator` 仓库里附带的 `simsun.ttc`、`arial-unicode.ttf` 不可再分发，这里仅在 `ascify/fonts.py` 中作为「本机已装才用」的末位候选，不会被打包进项目或镜像。

## 已知限制

- 只处理图片和 GIF / WebP 动图，不处理视频，也不输出带音频的动图。
- 动图最多 72 帧（可用 `ASCIFY_MAX_FRAMES` 调整），帧数越多渲染耗时越长；动图的 TXT / PNG 输出只取第一帧。
- 渲染图不自动裁掉墨迹外的留白，留白会按原样保留；这样输出尺寸可预期。
- 限速在进程内、按实例计数；有真实流量需求时请在反向代理层再加一层。
- 默认单 uvicorn worker，渲染是 CPU 密集型，需要更多吞吐时用多容器或多实例。

本地开发、命令行和测试说明见 [DEVELOPMENT.md](DEVELOPMENT.md)。
