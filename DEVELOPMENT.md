# 本地二开

## Docker Compose

安装 Docker 和 Compose 插件后，在项目根目录运行：

```sh
docker compose config --quiet
docker compose up -d --build
```

- 网页：`http://127.0.0.1:8002/`（加 `?sample=1` 会直接载入示例图）
- 健康检查：`http://127.0.0.1:8002/health`
- 端口冲突时：`ASCIFY_PORT=8083 docker compose up -d --build`
- 查看日志：`docker compose logs --tail=100 -f ascify`；停止并移除容器：`docker compose down`。

镜像自带 Python、DejaVu 与 Noto Sans CJK 字体，无需在宿主机安装 Python 或字体。修改源码后重新执行 `docker compose up -d --build` 即可。Compose 默认监听 `0.0.0.0:8002`；只在本机开发时，可在 `.env` 中设 `ASCIFY_HOST=127.0.0.1` 再启动。

容器以非 root 用户运行、根文件系统只读，服务端只在内存中处理图片，不写磁盘，因此重建容器不会丢任何数据。

## 本机运行

需要 Python 3.10+ 与系统字体：

```sh
sudo apt-get install fonts-dejavu-core fonts-noto-cjk      # Debian / Ubuntu
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn ascify.app:app --reload --port 8002
```

字体搜索顺序：`$ASCIFY_FONT_DIR` → `./fonts` → 系统字体目录。`/health` 的 `fonts` 字段会显示实际选中的字体文件；如果显示 `null`，说明对应脚本的字体没装（拉丁字母或中日韩）。

没有系统字体时，可把任意 `.ttf`/`.otf`/`.ttc` 放进 `./fonts` 或用 `ASCIFY_FONT_DIR` 指定目录。不要使用 `simsun.ttc`、`arial-unicode.ttf` 等不可再分发的商业字体。

不依赖上游的冒烟检查：

```sh
curl -fsS http://127.0.0.1:8002/health
curl -fsS -F file=@static/sample.jpg -F columns=60 -F mode=simple http://127.0.0.1:8002/api/render | head
curl -fsS -o sheet.png -F file=@static/sample.jpg -F language=chinese -F color=true -F format=png http://127.0.0.1:8002/api/render
curl -fsS -F file=@anim.gif -F format=gif -F columns=80 http://127.0.0.1:8002/api/render -o anim-out.gif
```

`/api/inspect` 返回图片宽高、帧数、是否动图与总时长；`/api/render` 的 `format` 支持 `txt`、`png`、`svg`、`gif`、`webp`，动图超过 `ASCIFY_MAX_FRAMES`（默认 72）会拒绝。网页端动图使用 `/api/render-job`、`/api/render-job/{id}` 和 `/api/render-job/{id}/result` 显示帧进度；`DELETE /api/render-job/{id}` 请求取消任务。直接调用 `/api/render` 仍然同步返回结果。相同图片和设置会使用短期内存缓存，单次渲染超过 `ASCIFY_MAX_RENDER_SECONDS`（默认 45 秒）会返回 504。

## 命令行

同一套引擎也可以直接跑命令行：

```sh
python -m ascify.cli static/sample.jpg -o out.txt --columns 120
python -m ascify.cli static/sample.jpg -o out.png --language chinese --color
```

## 测试

```sh
pip install pytest httpx
pytest -q
```

引擎、HTTP 接口和 CLI 都有覆盖；`tests/test_api.py` 用 FastAPI 的 `TestClient`，不需要启动服务。
