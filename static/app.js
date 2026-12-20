/* Ascify front end. No framework, no build step.
   The server owns the rendering; this script only holds the settings,
   sends them, and puts the answer on the sheet. */

(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const els = {
    health: $("health"),
    drop: $("drop"),
    file: $("file"),
    figure: $("source-figure"),
    preview: $("preview"),
    sourceNote: $("source-note"),
    outpane: $("outpane"),
    outLabel: $("out-label"),
    outNote: $("out-note"),
    sheet: $("sheet"),
    legend: $("legend"),
    ascii: $("ascii"),
    sheetImg: $("sheet-img"),
    modeSeg: $("mode-seg"),
    paperSeg: $("paper-seg"),
    langChips: $("lang-chips"),
    columns: $("columns"),
    colsOut: $("cols-out"),
    color: $("color"),
    dlPng: $("dl-png"),
    dlGif: $("dl-gif"),
    dlTxt: $("dl-txt"),
    version: $("version"),
    trySample: $("try-sample"),
  };

  const state = {
    cfg: null,
    file: null,
    info: null,
    previewUrl: null,
    sheetUrl: null,
    text: "",
    family: {},
    rendered: false,
    busy: false,
    seq: 0,
    timer: 0,
    legendSeq: 0,
    dragDepth: 0,
    opts: {
      mode: "complex",
      language: "english",
      columns: 150,
      paper: "bone",
      color: false,
      scale: 2,
    },
  };

  // Browser locale -> Ascify charset language.
  const LOCALE_LANGUAGE = {
    en: "english",
    de: "german",
    fr: "french",
    es: "spanish",
    it: "italian",
    pt: "portuguese",
    pl: "polish",
    ru: "russian",
    zh: "chinese",
    ja: "japanese",
    ko: "korean",
  };

  function detectLanguage(languages) {
    if (typeof navigator === "undefined") return null;
    const available = new Set((languages || []).map((lang) => lang.key));
    const preferred = [];
    if (navigator.languages) preferred.push(...Array.from(navigator.languages));
    if (navigator.language) preferred.push(navigator.language);
    for (const tag of preferred) {
      const primary = String(tag || "").toLowerCase().split(/[-_]/)[0];
      const key = LOCALE_LANGUAGE[primary];
      if (key && available.has(key)) return key;
    }
    return null;
  }

  // ------------------------------------------------------------------ boot

  async function boot() {
    try {
      const [optRes, healthRes] = await Promise.all([
        fetch("/api/options"),
        fetch("/api/health"),
      ]);
      state.cfg = await optRes.json();
      const health = await healthRes.json();
      applyHealth(health);
    } catch (err) {
      els.health.innerHTML = '<span class="warn">服务器未连接</span>';
      showError("服务器没有响应，请先启动服务，然后刷新页面。");
      return;
    }

    const cfg = state.cfg;
    Object.assign(state.opts, cfg.defaults);
    const detectedLanguage = detectLanguage(cfg.languages);
    if (detectedLanguage) state.opts.language = detectedLanguage;

    cfg.languages.forEach((l) => (state.family[l.key] = l.family));

    buildSeg(els.modeSeg, cfg.modes, (item) => String(item.count), "mode");
    buildSeg(els.paperSeg, cfg.papers, (item) => item.label, "paper");
    buildChips(els.langChips, cfg.languages, "language");

    els.columns.min = cfg.limits.columns_min;
    els.columns.max = Math.min(cfg.limits.columns_max, 320);

    els.version.textContent = health.version;

    syncControls();
    refreshLegend();

    // /?sample=1 opens with the demo photograph already loaded
    if (new URLSearchParams(location.search).has("sample")) loadSample();
  }

  function applyHealth(health) {
    const missing = Object.entries(health.fonts)
      .filter(([, v]) => !v)
      .map(([k]) => k);
    if (missing.length) {
      els.health.innerHTML =
        '<span class="warn">缺少字体：' + missing.join("、") + "</span>";
    } else {
      els.health.innerHTML = '<span class="ok">v' + health.version + " · 就绪</span>";
    }
  }

  // -------------------------------------------------------------- controls

  function buildSeg(container, items, labelOf, key) {
    container.textContent = "";
    items.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = labelOf(item);
      btn.dataset.value = item.key;
      btn.setAttribute("aria-pressed", "false");
      btn.addEventListener("click", () => setOption(key, item.key));
      container.appendChild(btn);
    });
  }

  function buildChips(container, languages, key) {
    container.textContent = "";
    languages.forEach((lang) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = lang.label;
      btn.dataset.value = lang.key;
      btn.setAttribute("aria-pressed", "false");
      btn.addEventListener("click", () => setOption(key, lang.key));
      container.appendChild(btn);
    });
  }

  function labelForOutput() {
    if (state.info && state.info.animated) return "动图";
    return state.opts.color ? "字符图" : "字符";
  }

  function syncControls() {
    [[els.modeSeg, "mode"], [els.paperSeg, "paper"], [els.langChips, "language"]].forEach(
      ([container, key]) => {
        container.querySelectorAll("button").forEach((btn) => {
          btn.setAttribute("aria-pressed", String(btn.dataset.value === state.opts[key]));
        });
      }
    );

    els.columns.value = state.opts.columns;
    els.colsOut.textContent = state.opts.columns;
    els.color.checked = Boolean(state.opts.color);
    els.sheet.dataset.paper = state.opts.paper;
    els.outLabel.textContent = state.file ? labelForOutput() : "字符";

    const animated = Boolean(state.info && state.info.animated);
    els.dlGif.hidden = !(state.file && animated);
  }

  function setOption(key, value) {
    if (state.opts[key] === value) return;
    state.opts[key] = value;
    syncControls();
    if (state.file) {
      scheduleRender();
    } else {
      refreshLegend();
    }
  }

  els.columns.addEventListener("input", () => {
    state.opts.columns = Number(els.columns.value);
    els.colsOut.textContent = state.opts.columns;
    scheduleRender();
  });

  els.columns.addEventListener("change", () => {
    state.opts.columns = Number(els.columns.value);
    els.colsOut.textContent = state.opts.columns;
    scheduleRender(0);
  });

  els.color.addEventListener("change", () => {
    state.opts.color = els.color.checked;
    syncControls();
    if (state.file) scheduleRender(0);
  });

  // ----------------------------------------------------------- legend (ramp)

  async function refreshLegend() {
    const seq = ++state.legendSeq;
    const params = new URLSearchParams({
      language: state.opts.language,
      mode: state.opts.mode,
    });
    try {
      const res = await fetch("/api/ramp?" + params.toString());
      if (!res.ok) return;
      const data = await res.json();
      if (seq !== state.legendSeq) return;
      els.legend.textContent = data.ramp;
      if (!state.file) showEmpty();
    } catch (_) {
      /* the legend is a nicety; never block on it */
    }
  }

  function showEmpty() {
    els.legend.hidden = false;
    els.ascii.hidden = true;
    els.sheetImg.hidden = true;
    els.outLabel.textContent = "字符";
    els.outNote.textContent = "尚未选择图片";
    els.outNote.classList.remove("error");
  }

  // ------------------------------------------------------------- file input

  function updateSourceNote() {
    if (!state.file) return;
    const info = state.info;
    if (info) {
      let text =
        info.width +
        " × " +
        info.height +
        " · " +
        formatBytes(state.file.size);
      if (info.animated) {
        text += " · 动图 " + info.frames + " 帧";
        if (info.duration_ms) {
          text += " · " + (info.duration_ms / 1000).toFixed(1) + " 秒";
        }
      }
      els.sourceNote.textContent = text;
    } else if (els.preview.naturalWidth) {
      els.sourceNote.textContent =
        els.preview.naturalWidth +
        " × " +
        els.preview.naturalHeight +
        " · " +
        formatBytes(state.file.size);
    }
  }

  async function acceptFile(file) {
    if (!file) return;
    if (!file.type || !file.type.startsWith("image/")) {
      showError("该文件不是图片，请选择 PNG、JPEG、WebP、GIF 或 BMP。");
      return;
    }
    if (!state.cfg) {
      showError("服务器没有响应，启动后请刷新页面。");
      return;
    }
    if (file.size > state.cfg.limits.max_upload_mb * 1024 * 1024) {
      showError("图片超过 " + state.cfg.limits.max_upload_mb + " MB 的大小限制。");
      return;
    }

    // a new file invalidates anything still rendering for the previous one
    state.seq++;
    state.file = file;
    state.info = null;
    state.text = "";
    els.dlPng.disabled = true;
    els.dlTxt.disabled = true;
    els.dlGif.disabled = true;
    els.dlGif.hidden = true;
    els.outNote.classList.remove("error");
    els.outNote.textContent = "正在读取图片…";

    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = URL.createObjectURL(file);
    els.preview.onload = () => {
      if (!state.info) updateSourceNote();
    };
    els.preview.src = state.previewUrl;
    els.drop.hidden = true;
    els.figure.hidden = false;
    els.sourceNote.textContent = "正在读取…";
    syncControls();

    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await fetch("/api/inspect", { method: "POST", body: fd });
      if (state.file !== file) return;
      if (!res.ok) {
        failRender(await errorText(res));
        return;
      }
      state.info = await res.json();
      // Still images open with source colours on; animations keep the toggle.
      if (state.info && !state.info.animated) state.opts.color = true;
    } catch (_) {
      if (state.file !== file) return;
      state.info = null;
    }
    if (state.file !== file) return;

    updateSourceNote();
    els.outNote.textContent = state.info && state.info.animated
      ? "动图 " + state.info.frames + " 帧，正在渲染…"
      : "正在渲染…";
    syncControls();
    scheduleRender(0);
  }

  els.file.addEventListener("change", () => {
    acceptFile(els.file.files && els.file.files[0]);
    els.file.value = "";
  });

  async function loadSample() {
    try {
      const res = await fetch("/static/sample.jpg");
      if (!res.ok) return;
      const blob = await res.blob();
      acceptFile(new File([blob], "sample.jpg", { type: "image/jpeg" }));
    } catch (_) {
      showError("示例图片加载失败。");
    }
  }

  els.trySample.addEventListener("click", (e) => {
    // the button lives inside the <label>; keep it from opening the file picker
    e.preventDefault();
    e.stopPropagation();
    loadSample();
  });

  // drag and drop over the whole window
  window.addEventListener("dragenter", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    state.dragDepth++;
    els.drop.classList.add("dragover");
  });
  window.addEventListener("dragover", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
  });
  window.addEventListener("dragleave", () => {
    state.dragDepth = Math.max(0, state.dragDepth - 1);
    if (state.dragDepth === 0) els.drop.classList.remove("dragover");
  });
  window.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    state.dragDepth = 0;
    els.drop.classList.remove("dragover");
    const file = e.dataTransfer.files && e.dataTransfer.files[0];
    acceptFile(file);
  });
  function hasFiles(e) {
    return e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  }

  // paste from clipboard
  window.addEventListener("paste", (e) => {
    const items = (e.clipboardData && e.clipboardData.items) || [];
    for (const item of items) {
      if (item.type && item.type.startsWith("image/")) {
        acceptFile(item.getAsFile());
        break;
      }
    }
  });

  // ---------------------------------------------------------------- render

  function scheduleRender(delay) {
    clearTimeout(state.timer);
    const wait = delay === undefined ? 180 : delay;
    state.timer = setTimeout(render, wait);
  }

  function formData(format) {
    const fd = new FormData();
    fd.append("file", state.file);
    fd.append("mode", state.opts.mode);
    fd.append("language", state.opts.language);
    fd.append("columns", String(state.opts.columns));
    fd.append("paper", state.opts.paper);
    fd.append("color", String(state.opts.color));
    fd.append("scale", String(state.opts.scale));
    fd.append("format", format);
    return fd;
  }

  function setBusy(on) {
    state.busy = on;
    els.outpane.classList.toggle("busy", on);
  }

  function failRender(message) {
    state.text = "";
    state.rendered = false;
    els.dlPng.disabled = true;
    els.dlTxt.disabled = true;
    els.dlGif.disabled = true;
    showError(message);
  }

  async function render() {
    if (!state.file) return;
    const seq = ++state.seq;
    setBusy(true);

    try {
      const res = await fetch("/api/render", { method: "POST", body: formData("txt") });
      if (seq !== state.seq) return;

      if (!res.ok) {
        failRender(await errorText(res));
        return;
      }

      const text = await res.text();
      if (seq !== state.seq) return;

      const cols = Number(res.headers.get("X-Ascify-Columns") || state.opts.columns);
      const rows = Number(res.headers.get("X-Ascify-Rows") || 0);
      const ms = Number(res.headers.get("X-Ascify-Ms") || 0);
      const animated = Boolean(state.info && state.info.animated);

      if (state.opts.color || animated) {
        const error = await showSheet(seq, animated ? "gif" : "png");
        if (seq !== state.seq) return;
        if (error) {
          failRender(error);
          return;
        }
      } else {
        showAscii(text, cols, rows);
      }

      state.text = text;
      els.outLabel.textContent = labelForOutput();
      let note = cols + " × " + rows + " · " + ms + " ms";
      if (animated) {
        note = "动图 " + ((state.info && state.info.frames) || 1) + " 帧 · " + note;
      }
      els.outNote.textContent = note;
      els.outNote.classList.remove("error");
      state.rendered = true;
      els.dlPng.disabled = false;
      els.dlTxt.disabled = false;
      if (animated) {
        els.dlGif.hidden = false;
        els.dlGif.disabled = false;
      } else {
        els.dlGif.hidden = true;
        els.dlGif.disabled = true;
      }
    } catch (err) {
      if (seq === state.seq) failRender("服务器没有响应，请检查网络后重试。");
    } finally {
      if (seq === state.seq) setBusy(false);
    }
  }

  async function showSheet(seq, format) {
    const res = await fetch("/api/render", { method: "POST", body: formData(format) });
    if (!res.ok) return await errorText(res);
    const blob = await res.blob();
    if (seq !== state.seq) return "";
    if (state.sheetUrl) URL.revokeObjectURL(state.sheetUrl);
    state.sheetUrl = URL.createObjectURL(blob);
    els.sheetImg.src = state.sheetUrl;
    els.sheetImg.hidden = false;
    els.ascii.hidden = true;
    els.legend.hidden = true;
    return "";
  }

  function showAscii(text, cols, rows) {
    els.ascii.textContent = text;
    els.ascii.hidden = false;
    els.sheetImg.hidden = true;
    els.legend.hidden = true;
    fitAscii(cols, rows);
  }

  // Size the <pre> so the character grid fills the sheet and mirrors the
  // aspect ratio of the PNG the server would draw for the same settings.
  function fitAscii(cols, rows) {
    const family = state.family[state.opts.language] || "latin";
    const advance = family === "cjk" ? 1.0 : 0.6; // glyph width in em
    const aspect = family === "cjk" ? 1.0 : 2.0; // cell height / width
    const width = Math.max(120, els.sheet.clientWidth - 36);
    const maxHeight = 620;

    let size = width / (cols * advance);
    if (rows > 0) size = Math.min(size, maxHeight / (rows * aspect));
    size = Math.max(1.6, Math.floor(size * 10) / 10);

    els.ascii.style.fontSize = size + "px";
    els.ascii.style.lineHeight = size * aspect + "px";
  }

  window.addEventListener("resize", () => {
    if (state.file && state.rendered && !state.opts.color && els.sheetImg.hidden) {
      const lines = els.ascii.textContent.split("\n");
      const cols = lines.reduce((m, l) => Math.max(m, l.length), 0);
      fitAscii(cols || state.opts.columns, lines.length - 1);
    }
  });

  // ----------------------------------------------------------------- errors

  async function errorText(res) {
    try {
      const data = await res.json();
      if (data && data.error) return data.error;
    } catch (_) {}
    if (res.status === 413) return "图片太大了。";
    if (res.status === 429) return "转换次数过多，请稍后再试。";
    return "无法转换该图片（" + res.status + "）。";
  }

  function showError(message) {
    els.outNote.textContent = message;
    els.outNote.classList.add("error");
  }

  // -------------------------------------------------------------- downloads

  async function download(kind) {
    if (!state.file) return;
    const btn = kind === "png" ? els.dlPng : kind === "gif" ? els.dlGif : els.dlTxt;
    const label = btn.textContent;
    btn.disabled = true;
    btn.textContent = "生成中…";
    try {
      const res = await fetch("/api/render", { method: "POST", body: formData(kind) });
      if (!res.ok) {
        showError(await errorText(res));
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download =
        "ascify-" +
        state.opts.columns +
        "col-" +
        state.opts.mode +
        "-" +
        state.opts.language +
        "." +
        kind;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch (err) {
      showError("无法准备下载，请重试。");
    } finally {
      btn.disabled = false;
      btn.textContent = label;
    }
  }

  els.dlPng.addEventListener("click", () => download("png"));
  els.dlGif.addEventListener("click", () => download("gif"));
  els.dlTxt.addEventListener("click", () => download("txt"));

  // ------------------------------------------------------------------ utils

  function formatBytes(n) {
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(0) + " KB";
    return (n / 1024 / 1024).toFixed(1) + " MB";
  }

  showEmpty();
  boot();
})();
