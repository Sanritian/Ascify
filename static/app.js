/* Ascify front end. No framework, no build step.
   The server owns the rendering; this script only holds the settings,
   sends them, and puts the answer on the sheet. */

(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const els = {
    health: $("health"),
    drop: $("drop"),
    dropPick: $("drop-pick"),
    file: $("file"),
    figure: $("source-figure"),
    preview: $("preview"),
    sourceNote: $("source-note"),
    replaceImage: $("replace-image"),
    clearImage: $("clear-image"),
    outpane: $("outpane"),
    outLabel: $("out-label"),
    outNote: $("out-note"),
    sheet: $("sheet"),
    legend: $("legend"),
    ascii: $("ascii"),
    sheetImg: $("sheet-img"),
    sheetState: $("sheet-state"),
    sheetStateText: $("sheet-state-text"),
    renderProgress: $("render-progress"),
    renderProgressFill: $("render-progress-fill"),
    retryRender: $("retry-render"),
    cancelRender: $("cancel-render"),
    modeSeg: $("mode-seg"),
    paperSeg: $("paper-seg"),
    langChips: $("lang-chips"),
    columns: $("columns"),
    columnsNumber: $("columns-number"),
    colsOut: $("cols-out"),
    color: $("color"),
    brightness: $("brightness"),
    brightnessOut: $("brightness-out"),
    contrast: $("contrast"),
    contrastOut: $("contrast-out"),
    invert: $("invert"),
    customCharset: $("custom-charset"),
    copyText: $("copy-text"),
    copyMarkdown: $("copy-markdown"),
    copyHtml: $("copy-html"),
    dlPng: $("dl-png"),
    dlSvg: $("dl-svg"),
    dlGif: $("dl-gif"),
    dlTxt: $("dl-txt"),
    version: $("version"),
    trySample: $("try-sample"),
    themeToggle: $("theme-toggle"),
    resetDefaults: $("reset-defaults"),
    presetSelect: $("preset-select"),
    shareSettings: $("share-settings"),
    history: $("history"),
    historyList: $("history-list"),
    clearHistory: $("clear-history"),
    expandOutput: $("expand-output"),
    previewModal: $("preview-modal"),
    closePreview: $("close-preview"),
    modalAscii: $("modal-ascii"),
    modalImg: $("modal-img"),
  };

  const state = {
    cfg: null,
    file: null,
    info: null,
    previewUrl: null,
    sheetUrl: null,
    blob: null,
    text: "",
    family: {},
    rendered: false,
    busy: false,
    seq: 0,
    timer: 0,
    legendSeq: 0,
    dragDepth: 0,
    controller: null,
    copyController: null,
    copyTimer: 0,
    historyKey: "",
    jobId: "",
    prefsColorSet: false,
    defaults: null,
    legendController: null,
    modalPreviousFocus: null,
    opts: {
      mode: "complex",
      language: "english",
      columns: 150,
      paper: "bone",
      color: false,
      scale: 2,
      brightness: 0,
      contrast: 0,
      invert: false,
      charset: "",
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

  // ------------------------------------------------------------------ theme

  const THEME_KEY = "ascify-theme";
  const PREFS_KEY = "ascify-prefs";
  const HISTORY_KEY = "ascify-history";

  const PRESETS = {
    portrait: {
      label: "Portrait · 人像",
      mode: "complex", columns: 120, paper: "bone", color: false,
      brightness: 4, contrast: 16, invert: false, charset: "",
    },
    terminal: {
      label: "Terminal · 终端",
      mode: "simple", columns: 100, paper: "ink", color: false,
      brightness: 0, contrast: 8, invert: false, charset: " .:-=+*#%@",
    },
    poster: {
      label: "Poster · 海报",
      mode: "complex", columns: 180, paper: "bone", color: true,
      brightness: 0, contrast: 12, invert: false, charset: "",
    },
    minimal: {
      label: "Minimal · 极简",
      mode: "simple", columns: 88, paper: "bone", color: false,
      brightness: 0, contrast: 0, invert: false, charset: " ·•",
    },
    neon: {
      label: "Neon · 反色",
      mode: "complex", columns: 140, paper: "ink", color: true,
      brightness: 0, contrast: 20, invert: true, charset: "",
    },
  };

  function currentTheme() {
    return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  }

  function syncTheme() {
    const dark = currentTheme() === "dark";
    const label = dark ? "切换到日间模式" : "切换到夜间模式";
    els.themeToggle.setAttribute("aria-pressed", String(dark));
    els.themeToggle.setAttribute("aria-label", label);
    els.themeToggle.title = label;
  }

  function setTheme(theme, persist) {
    document.documentElement.dataset.theme = theme;
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, theme);
      } catch (_) {
        /* private mode or storage disabled: the toggle still works */
      }
    }
    syncTheme();
  }

  function initTheme() {
    syncTheme();
    els.themeToggle.addEventListener("click", () => {
      setTheme(currentTheme() === "dark" ? "light" : "dark", true);
    });
    const media = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)");
    if (media && media.addEventListener) {
      media.addEventListener("change", (event) => {
        try {
          if (localStorage.getItem(THEME_KEY)) return;
        } catch (_) {}
        setTheme(event.matches ? "dark" : "light", false);
      });
    }
  }

  // ------------------------------------------------------------------ prefs

  function loadPrefs() {
    try {
      const raw = JSON.parse(localStorage.getItem(PREFS_KEY) || "null");
      return raw && typeof raw === "object" ? raw : {};
    } catch (_) {
      return {};
    }
  }

  function savePrefs() {
    try {
      localStorage.setItem(
        PREFS_KEY,
        JSON.stringify({
          mode: state.opts.mode,
          language: state.opts.language,
          columns: state.opts.columns,
          paper: state.opts.paper,
          color: state.opts.color,
          brightness: state.opts.brightness,
          contrast: state.opts.contrast,
          invert: state.opts.invert,
          charset: state.opts.charset,
        })
      );
    } catch (_) {
      /* the settings still work for this visit */
    }
  }

  function settingsSnapshot() {
    return {
      mode: state.opts.mode,
      language: state.opts.language,
      columns: state.opts.columns,
      paper: state.opts.paper,
      color: state.opts.color,
      brightness: state.opts.brightness,
      contrast: state.opts.contrast,
      invert: state.opts.invert,
      charset: state.opts.charset,
    };
  }

  function encodeSettings(settings) {
    const bytes = new TextEncoder().encode(JSON.stringify(settings));
    let binary = "";
    bytes.forEach((byte) => (binary += String.fromCharCode(byte)));
    return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function decodeSettings(value) {
    try {
      const raw = String(value).replace(/-/g, "+").replace(/_/g, "/");
      const base64 = raw + "=".repeat((4 - (raw.length % 4)) % 4);
      const binary = atob(base64);
      const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
      return JSON.parse(new TextDecoder().decode(bytes));
    } catch (_) {
      return null;
    }
  }

  function sharedSettings() {
    const value = new URLSearchParams(location.hash.replace(/^#/, "")).get("settings");
    return value ? decodeSettings(value) : null;
  }

  function applySettingsPatch(patch, minCols, maxCols, languages, modes, papers) {
    if (!patch || typeof patch !== "object") return;
    if (modes.has(patch.mode)) state.opts.mode = patch.mode;
    if (papers.has(patch.paper)) state.opts.paper = patch.paper;
    if (languages.has(patch.language)) state.opts.language = patch.language;
    if (Object.prototype.hasOwnProperty.call(patch, "color")) state.opts.color = Boolean(patch.color);
    if (Object.prototype.hasOwnProperty.call(patch, "invert")) state.opts.invert = Boolean(patch.invert);
    if (Number.isFinite(Number(patch.columns))) {
      state.opts.columns = Math.min(maxCols, Math.max(minCols, Math.round(Number(patch.columns))));
    }
    ["brightness", "contrast"].forEach((key) => {
      if (Number.isFinite(Number(patch[key]))) {
        state.opts[key] = Math.min(100, Math.max(-100, Math.round(Number(patch[key]))));
      }
    });
    if (typeof patch.charset === "string") state.opts.charset = patch.charset.slice(0, 120);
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
    state.defaults = { ...cfg.defaults };

    const detectedLanguage = detectLanguage(cfg.languages);
    if (detectedLanguage) state.opts.language = detectedLanguage;

    // Restore saved preferences when they are still valid for this server.
    const saved = loadPrefs();
    const modes = new Set(cfg.modes.map((item) => item.key));
    const papers = new Set(cfg.papers.map((item) => item.key));
    const languages = new Set(cfg.languages.map((item) => item.key));
    if (modes.has(saved.mode)) state.opts.mode = saved.mode;
    if (papers.has(saved.paper)) state.opts.paper = saved.paper;
    if (languages.has(saved.language)) state.opts.language = saved.language;
    if (Object.prototype.hasOwnProperty.call(saved, "color")) {
      state.prefsColorSet = true;
      state.opts.color = Boolean(saved.color);
    }

    const minCols = Number(cfg.limits.columns_min) || 16;
    const maxCols = Math.min(Number(cfg.limits.columns_max) || 320, 320);
    const savedCols = Number(saved.columns);
    if (Number.isFinite(savedCols) && saved.columns !== undefined && saved.columns !== null) {
      state.opts.columns = Math.min(maxCols, Math.max(minCols, Math.round(savedCols)));
    }
    applySettingsPatch(saved, minCols, maxCols, languages, modes, papers);
    applySettingsPatch(sharedSettings(), minCols, maxCols, languages, modes, papers);

    cfg.languages.forEach((l) => (state.family[l.key] = l.family));

    buildSeg(els.modeSeg, cfg.modes, (item) => String(item.count), "mode");
    buildSeg(els.paperSeg, cfg.papers, (item) => item.label, "paper");
    buildChips(els.langChips, cfg.languages, "language");
    buildPresets();

    els.columns.min = minCols;
    els.columns.max = maxCols;
    els.columnsNumber.min = minCols;
    els.columnsNumber.max = maxCols;

    els.version.textContent = health.version;

    syncControls();
    refreshLegend();
    renderHistory();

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

  function buildPresets() {
    Object.entries(PRESETS).forEach(([key, preset]) => {
      const option = document.createElement("option");
      option.value = key;
      option.textContent = preset.label;
      els.presetSelect.appendChild(option);
    });
  }

  function labelForOutput() {
    if (state.info && state.info.animated) return "字符 GIF";
    return state.opts.color ? "彩色 PNG" : "字符文本";
  }

  function isAnimated() {
    return Boolean(state.file && state.info && state.info.animated);
  }

  function resetCopyLabel() {
    if (state.copyTimer) {
      clearTimeout(state.copyTimer);
      state.copyTimer = 0;
    }
    if (els.copyText) {
      els.copyText.textContent = "复制字符";
      els.copyText.classList.remove("is-done");
    }
    [els.copyMarkdown, els.copyHtml].forEach((button) => {
      if (button) {
        button.classList.remove("is-done");
        button.textContent = button === els.copyMarkdown ? "复制 Markdown" : "复制 HTML";
      }
    });
  }

  function syncActionButtons() {
    const ready = Boolean(state.file && state.rendered && !state.busy);
    els.dlPng.disabled = !ready;
    els.dlSvg.disabled = !ready || isAnimated();
    els.dlTxt.disabled = !ready;
    els.copyText.disabled = !ready;
    els.copyMarkdown.disabled = !ready;
    els.copyHtml.disabled = !ready;
    els.expandOutput.disabled = !ready;
    els.dlGif.hidden = !isAnimated();
    els.dlGif.disabled = !ready;
    if (!ready) resetCopyLabel();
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
    els.columnsNumber.value = state.opts.columns;
    els.colsOut.textContent = state.opts.columns;
    syncSliderFill();
    els.color.checked = Boolean(state.opts.color);
    els.brightness.value = state.opts.brightness;
    els.brightnessOut.textContent = state.opts.brightness;
    els.contrast.value = state.opts.contrast;
    els.contrastOut.textContent = state.opts.contrast;
    els.invert.checked = Boolean(state.opts.invert);
    els.customCharset.value = state.opts.charset;
    els.sheet.dataset.paper = state.opts.paper;
    els.outLabel.textContent = state.file ? labelForOutput() : "字符";
    syncActionButtons();
  }

  function setOption(key, value) {
    if (state.opts[key] === value) return;
    state.opts[key] = value;
    savePrefs();
    syncControls();
    if (state.file) {
      scheduleRender();
    } else {
      refreshLegend();
    }
  }

  function applyPreset(key) {
    const preset = PRESETS[key];
    if (!preset) return;
    const { label, ...settings } = preset;
    Object.assign(state.opts, settings);
    savePrefs();
    syncControls();
    if (state.file) scheduleRender(0);
    else refreshLegend();
  }

  function syncSliderFill() {
    const min = Number(els.columns.min);
    const max = Number(els.columns.max);
    const value = Number(els.columns.value);
    const pct = max > min ? ((value - min) / (max - min)) * 100 : 0;
    els.columns.style.setProperty("--fill", pct.toFixed(1) + "%");
  }

  els.columns.addEventListener("input", () => {
    state.opts.columns = Number(els.columns.value);
    els.colsOut.textContent = state.opts.columns;
    syncSliderFill();
    savePrefs();
    scheduleRender();
  });

  els.columns.addEventListener("change", () => {
    state.opts.columns = Number(els.columns.value);
    els.colsOut.textContent = state.opts.columns;
    syncSliderFill();
    savePrefs();
    scheduleRender(0);
  });

  function setColumnsFromInput(value, delay) {
    const min = Number(els.columns.min) || 16;
    const max = Number(els.columns.max) || 320;
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) return;
    state.opts.columns = Math.min(max, Math.max(min, Math.round(parsed)));
    els.columns.value = state.opts.columns;
    els.columnsNumber.value = state.opts.columns;
    els.colsOut.textContent = state.opts.columns;
    syncSliderFill();
    savePrefs();
    scheduleRender(delay);
  }

  els.columnsNumber.addEventListener("change", () => {
    setColumnsFromInput(els.columnsNumber.value, 0);
  });

  els.columnsNumber.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      setColumnsFromInput(els.columnsNumber.value, 0);
      els.columnsNumber.blur();
    }
  });

  els.columnsNumber.addEventListener("blur", () => {
    if (!Number.isFinite(Number(els.columnsNumber.value))) syncControls();
  });

  els.color.addEventListener("change", () => {
    state.opts.color = els.color.checked;
    state.prefsColorSet = true;
    savePrefs();
    syncControls();
    if (state.file) scheduleRender(0);
  });

  ["brightness", "contrast"].forEach((key) => {
    els[key].addEventListener("input", () => {
      state.opts[key] = Number(els[key].value);
      els[key + "Out"].textContent = state.opts[key];
      savePrefs();
      scheduleRender();
    });
    els[key].addEventListener("change", () => scheduleRender(0));
  });

  els.invert.addEventListener("change", () => {
    state.opts.invert = els.invert.checked;
    savePrefs();
    if (state.file) scheduleRender(0);
  });

  let charsetTimer = 0;
  els.customCharset.addEventListener("input", () => {
    clearTimeout(charsetTimer);
    state.opts.charset = els.customCharset.value.replace(/[\r\n]/g, "").slice(0, 120);
    savePrefs();
    charsetTimer = setTimeout(() => {
      if (state.file) scheduleRender(0);
      else refreshLegend();
    }, 260);
  });

  els.presetSelect.addEventListener("change", () => {
    applyPreset(els.presetSelect.value);
    els.presetSelect.value = "";
  });

  async function shareSettings() {
    const url = new URL(location.href);
    url.hash = "settings=" + encodeSettings(settingsSnapshot());
    history.replaceState(null, "", url);
    try {
      await writeClipboard(url.toString());
      els.shareSettings.textContent = "链接已复制";
      els.shareSettings.classList.add("is-done");
      setTimeout(() => {
        els.shareSettings.textContent = "分享设置";
        els.shareSettings.classList.remove("is-done");
      }, 1800);
    } catch (_) {
      els.shareSettings.textContent = "链接已生成";
      setTimeout(() => (els.shareSettings.textContent = "分享设置"), 1800);
    }
  }

  els.shareSettings.addEventListener("click", shareSettings);

  // ----------------------------------------------------------- legend (ramp)

  async function refreshLegend() {
    if (state.legendController) state.legendController.abort();
    const seq = ++state.legendSeq;
    const controller = new AbortController();
    state.legendController = controller;
    const params = new URLSearchParams({
      language: state.opts.language,
      mode: state.opts.mode,
      charset: state.opts.charset,
    });
    try {
      const res = await fetch("/api/ramp?" + params.toString(), {
        signal: controller.signal,
      });
      if (!res.ok) return;
      const data = await res.json();
      if (seq !== state.legendSeq) return;
      els.legend.textContent = data.ramp;
      if (!state.file && els.sheetState.hidden) showEmpty();
    } catch (_) {
      /* the legend is a nicety; never block on it */
    } finally {
      if (state.legendController === controller) state.legendController = null;
    }
  }

  function showEmpty() {
    els.legend.hidden = false;
    els.ascii.hidden = true;
    els.sheetImg.hidden = true;
    hideSheetState();
    els.outLabel.textContent = "字符";
    els.outNote.textContent = "尚未选择图片";
    els.outNote.classList.remove("error");
    state.rendered = false;
    syncActionButtons();
  }

  // ------------------------------------------------------- loading & errors

  function showSheetState(kind, message) {
    els.sheetState.dataset.kind = kind;
    els.sheetStateText.textContent = message;
    els.retryRender.hidden = kind !== "error" && kind !== "cancelled";
    els.cancelRender.hidden = kind !== "loading";
    els.renderProgress.hidden = kind !== "loading";
    els.sheetState.hidden = false;
  }

  function hideSheetState() {
    els.sheetState.hidden = true;
    els.sheetState.dataset.kind = "";
    els.sheetStateText.textContent = "";
    els.retryRender.hidden = true;
    els.cancelRender.hidden = true;
    els.renderProgress.hidden = true;
    els.renderProgressFill.style.width = "0%";
  }

  function updateRenderProgress(frame, total, message) {
    const safeTotal = Math.max(0, Number(total) || 0);
    const safeFrame = Math.max(0, Number(frame) || 0);
    const percent = safeTotal ? Math.min(100, (safeFrame / safeTotal) * 100) : 0;
    els.renderProgress.hidden = false;
    els.renderProgressFill.style.width = percent.toFixed(1) + "%";
    els.renderProgress.setAttribute("aria-valuenow", String(Math.round(percent)));
    els.renderProgress.setAttribute(
      "aria-valuetext",
      safeTotal ? safeFrame + " / " + safeTotal + " 帧" : "准备中"
    );
    if (message) {
      els.sheetStateText.textContent = message;
      els.outNote.textContent = message;
    }
  }

  function setBusy(on, label) {
    state.busy = on;
    els.outpane.classList.toggle("busy", on);
    els.outpane.setAttribute("aria-busy", String(on));
    if (on) {
      showSheetState("loading", label || "正在渲染…");
    } else if (els.sheetState.dataset.kind === "loading") {
      hideSheetState();
    }
    syncActionButtons();
  }

  function clearOutput() {
    closePreview(false);
    state.rendered = false;
    state.text = "";
    state.blob = null;
    els.ascii.hidden = true;
    els.ascii.textContent = "";
    els.sheetImg.hidden = true;
    els.sheetImg.removeAttribute("src");
    if (state.sheetUrl) {
      URL.revokeObjectURL(state.sheetUrl);
      state.sheetUrl = null;
    }
    els.legend.hidden = true;
    hideSheetState();
    syncActionButtons();
  }

  function failRender(message) {
    clearOutput();
    els.outLabel.textContent = "字符";
    showError(message);
    showSheetState("error", message);
    syncActionButtons();
  }

  function showError(message) {
    els.outNote.textContent = message;
    els.outNote.classList.add("error");
  }

  function resetDefaults() {
    if (!state.cfg) return;
    abortRender();
    Object.assign(state.opts, state.defaults || state.cfg.defaults);
    state.prefsColorSet = true;
    savePrefs();
    syncControls();
    if (state.file) {
      clearOutput();
      els.outNote.classList.remove("error");
      els.outNote.textContent = "正在应用默认设置…";
      scheduleRender(0);
    } else {
      showEmpty();
      refreshLegend();
    }
  }

  function cancelRender() {
    if (!state.busy) return;
    abortRender();
    setBusy(false);
    clearOutput();
    els.outLabel.textContent = "输出";
    els.outNote.classList.remove("error");
    els.outNote.textContent = "已取消渲染";
    showSheetState("cancelled", "已取消渲染");
    syncActionButtons();
  }

  function openPreview() {
    if (!state.file || !state.rendered || state.busy) return;
    state.modalPreviousFocus = document.activeElement;
    if (state.text) {
      els.modalAscii.textContent = state.text;
      els.modalAscii.hidden = false;
      els.modalImg.hidden = true;
      els.modalImg.removeAttribute("src");
    } else if (state.sheetUrl) {
      els.modalImg.src = state.sheetUrl;
      els.modalImg.hidden = false;
      els.modalAscii.hidden = true;
      els.modalAscii.textContent = "";
    }
    els.previewModal.hidden = false;
    document.body.classList.add("modal-open");
    els.closePreview.focus();
  }

  function closePreview(restoreFocus = true) {
    if (els.previewModal.hidden) return;
    els.previewModal.hidden = true;
    document.body.classList.remove("modal-open");
    if (restoreFocus && state.modalPreviousFocus && state.modalPreviousFocus.focus) {
      state.modalPreviousFocus.focus();
    }
    state.modalPreviousFocus = null;
  }

  els.retryRender.addEventListener("click", () => {
    if (state.file) scheduleRender(0);
  });
  els.cancelRender.addEventListener("click", cancelRender);
  els.resetDefaults.addEventListener("click", resetDefaults);
  els.expandOutput.addEventListener("click", openPreview);
  els.closePreview.addEventListener("click", () => closePreview());
  els.previewModal.addEventListener("click", (event) => {
    if (event.target.closest("[data-close-preview]")) closePreview();
  });
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closePreview();
  });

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

  function abortRender() {
    clearTimeout(state.timer);
    state.timer = 0;
    if (state.controller) {
      const controller = state.controller;
      state.controller = null;
      controller.abort();
    }
    const jobId = state.jobId;
    if (jobId) {
      fetch("/api/render-job/" + encodeURIComponent(jobId), {
        method: "DELETE",
        keepalive: true,
      }).catch(() => {});
    }
    if (state.copyController) {
      const controller = state.copyController;
      state.copyController = null;
      controller.abort();
    }
    state.jobId = "";
    state.seq++;
  }

  function resetSource() {
    if (state.previewUrl) {
      URL.revokeObjectURL(state.previewUrl);
      state.previewUrl = null;
    }
    els.preview.onload = null;
    els.preview.removeAttribute("src");
    els.figure.hidden = true;
    els.drop.hidden = false;
    els.sourceNote.textContent = "尚未载入";
  }

  function clearFile(keepError) {
    abortRender();
    setBusy(false);
    state.file = null;
    state.info = null;
    resetSource();
    clearOutput();
    showEmpty();
    syncControls();
    syncActionButtons();
    if (!keepError) refreshLegend();
  }

  function rejectUpload(message) {
    abortRender();
    setBusy(false);
    state.file = null;
    state.info = null;
    resetSource();
    clearOutput();
    showEmpty();
    els.legend.hidden = true;
    showError(message);
    showSheetState("error", message);
    syncControls();
    syncActionButtons();
  }

  async function acceptFile(file) {
    if (!file) return;
    const hasImageType = Boolean(file.type && file.type.startsWith("image/"));
    const hasImageExtension = /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name || "");
    if (!hasImageType && !hasImageExtension) {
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

    // a new file invalidates anything still loading or rendering for the old one
    abortRender();
    setBusy(false);
    state.file = file;
    state.info = null;
    state.historyKey = "";
    state.rendered = false;
    state.text = "";
    state.blob = null;
    clearOutput();

    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = URL.createObjectURL(file);
    els.preview.onload = () => {
      if (!state.info) updateSourceNote();
    };
    els.preview.src = state.previewUrl;
    els.drop.hidden = true;
    els.figure.hidden = false;
    els.sourceNote.textContent = "正在读取…";
    els.outLabel.textContent = "字符";
    els.outNote.classList.remove("error");
    els.outNote.textContent = "正在读取图片…";
    syncControls();
    syncActionButtons();
    setBusy(true, "读取图片…");

    const controller = new AbortController();
    state.controller = controller;
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await fetch("/api/inspect", {
        method: "POST",
        body: fd,
        signal: controller.signal,
      });
      if (state.file !== file) return;
      if (!res.ok) {
        const message = await errorText(res);
        if (state.file !== file) return;
        rejectUpload(message);
        return;
      }
      state.info = await res.json();
      if (state.file !== file) return;
      // Still images open with source colours on; animations keep the toggle.
      if (state.info && !state.info.animated && !state.prefsColorSet) state.opts.color = true;
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (state.file !== file) return;
      rejectUpload("服务器没有响应，请检查网络后重试。");
      return;
    } finally {
      if (state.controller === controller) state.controller = null;
    }
    if (state.file !== file) return;

    updateSourceNote();
    els.outNote.textContent = isAnimated()
      ? "动图 " + state.info.frames + " 帧，正在准备渲染…"
      : "正在准备渲染…";
    syncControls();
    scheduleRender(0);
  }

  els.file.addEventListener("change", () => {
    acceptFile(els.file.files && els.file.files[0]);
    els.file.value = "";
  });

  els.dropPick.addEventListener("click", (event) => {
    event.stopPropagation();
    els.file.click();
  });

  els.drop.addEventListener("click", (event) => {
    if (event.target.closest("button")) return;
    els.file.click();
  });

  els.replaceImage.addEventListener("click", () => els.file.click());
  els.clearImage.addEventListener("click", () => {
    clearFile();
    els.dropPick.focus();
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

  function loadHistory() {
    try {
      const raw = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
      return Array.isArray(raw) ? raw.slice(0, 5) : [];
    } catch (_) {
      return [];
    }
  }

  function saveHistory(items) {
    const next = items.slice(0, 5);
    while (next.length) {
      try {
        localStorage.setItem(HISTORY_KEY, JSON.stringify(next));
        return true;
      } catch (_) {
        next.pop();
      }
    }
    try {
      localStorage.removeItem(HISTORY_KEY);
    } catch (_) {}
    return false;
  }

  function renderHistory() {
    const items = loadHistory();
    els.historyList.textContent = "";
    els.history.hidden = items.length === 0;
    items.forEach((item) => {
      const card = document.createElement("div");
      card.className = "history-card";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "history-open";
      if (item.preview) {
        const image = document.createElement("img");
        image.src = item.preview;
        image.alt = "";
        button.appendChild(image);
      }
      const copy = document.createElement("span");
      copy.className = "history-copy";
      copy.innerHTML = "<strong></strong><small></small>";
      copy.querySelector("strong").textContent = item.name || "未命名图片";
      copy.querySelector("small").textContent =
        (item.opts && item.opts.columns ? item.opts.columns + " 列" : "") +
        " · " + new Date(item.created || Date.now()).toLocaleDateString();
      button.appendChild(copy);
      button.addEventListener("click", () => restoreHistory(item));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "history-remove";
      remove.textContent = "×";
      remove.setAttribute("aria-label", "移除这条记录");
      remove.addEventListener("click", () => {
        const next = loadHistory().filter((entry) => entry.id !== item.id);
        saveHistory(next);
        renderHistory();
      });
      card.append(button, remove);
      els.historyList.appendChild(card);
    });
  }

  function readDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
  }

  function dataUrlToFile(dataUrl, name) {
    const [header, encoded] = dataUrl.split(",");
    const mime = (header.match(/data:([^;]+)/) || ["", "image/jpeg"])[1];
    const binary = atob(encoded);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return new File([bytes], name || "history.jpg", { type: mime });
  }

  async function makeHistorySource(file) {
    if (file.size <= 900 * 1024) return readDataUrl(file);
    if (state.info && state.info.animated) return "";
    if (!els.preview.naturalWidth) return "";
    const max = 1200;
    const ratio = Math.min(1, max / Math.max(els.preview.naturalWidth, els.preview.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(els.preview.naturalWidth * ratio));
    canvas.height = Math.max(1, Math.round(els.preview.naturalHeight * ratio));
    canvas.getContext("2d").drawImage(els.preview, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", .82);
  }

  async function recordHistory() {
    const file = state.file;
    const seq = state.seq;
    const opts = settingsSnapshot();
    if (!file || !state.rendered) return;
    const key = JSON.stringify([file.name, file.size, opts]);
    if (key === state.historyKey) return;
    state.historyKey = key;
    const source = await makeHistorySource(file);
    if (state.file !== file || state.seq !== seq || !state.rendered) return;
    const item = {
      id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
      name: file.name || "未命名图片",
      created: Date.now(),
      preview: source || "",
      source,
      opts,
    };
    const items = [item, ...loadHistory().filter((entry) => entry.name !== item.name || JSON.stringify(entry.opts) !== JSON.stringify(item.opts))];
    if (!saveHistory(items)) return;
    renderHistory();
  }

  function restoreHistory(item) {
    if (!item || !item.source) {
      showError("这条记录没有可恢复的图片，请重新选择原图。");
      return;
    }
    const cfg = state.cfg;
    applySettingsPatch(
      item.opts,
      Number(cfg.limits.columns_min) || 16,
      Math.min(Number(cfg.limits.columns_max) || 320, 320),
      new Set(cfg.languages.map((entry) => entry.key)),
      new Set(cfg.modes.map((entry) => entry.key)),
      new Set(cfg.papers.map((entry) => entry.key))
    );
    syncControls();
    acceptFile(dataUrlToFile(item.source, item.name || "history.jpg"));
  }

  els.clearHistory.addEventListener("click", () => {
    saveHistory([]);
    renderHistory();
  });

  els.trySample.addEventListener("click", (e) => {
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
    abortRender();
    const wait = delay === undefined ? 180 : delay;
    if (state.file) {
      state.rendered = false;
      syncActionButtons();
    }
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
    fd.append("brightness", String(state.opts.brightness));
    fd.append("contrast", String(state.opts.contrast));
    fd.append("invert", String(state.opts.invert));
    fd.append("charset", state.opts.charset);
    fd.append("format", format);
    return fd;
  }

  async function fetchAnimatedRender(seq, controller) {
    const create = await fetch("/api/render-job", {
      method: "POST",
      body: formData("gif"),
      signal: controller.signal,
    });
    if (!create.ok) throw new Error(await errorText(create));
    const data = await create.json();
    state.jobId = data.id || "";
    while (seq === state.seq && state.jobId) {
      await new Promise((resolve) => setTimeout(resolve, 220));
      const statusRes = await fetch("/api/render-job/" + encodeURIComponent(state.jobId), {
        signal: controller.signal,
      });
      if (!statusRes.ok) throw new Error(await errorText(statusRes));
      const status = await statusRes.json();
      if (seq !== state.seq) return null;
      updateRenderProgress(
        status.frame,
        status.total,
        status.message ||
          (status.total ? "正在渲染动图 · " + status.frame + " / " + status.total + " 帧…" : "正在读取动图…")
      );
      if (status.status === "error") throw new Error(status.error || "动图渲染失败。");
      if (status.status === "cancelled") return null;
      if (status.status === "done") {
        state.jobId = "";
        return fetch(status.result_url, { signal: controller.signal });
      }
    }
    return null;
  }

  async function render() {
    if (!state.file) return;
    clearTimeout(state.timer);
    state.timer = 0;
    if (state.controller) {
      const previous = state.controller;
      state.controller = null;
      previous.abort();
    }
    const seq = ++state.seq;
    const controller = new AbortController();
    state.controller = controller;

    const animated = isAnimated();
    const kind = animated ? "gif" : state.opts.color ? "png" : "txt";

    const renderLabel = animated
      ? "正在渲染动图 · " + ((state.info && state.info.frames) || 1) + " 帧…"
      : "正在渲染…";
    setBusy(true, renderLabel);
    els.outNote.classList.remove("error");
    els.outNote.textContent = renderLabel;

    try {
      const res = animated
        ? await fetchAnimatedRender(seq, controller)
        : await fetch("/api/render", {
            method: "POST",
            body: formData(kind),
            signal: controller.signal,
          });
      if (!res) return;
      if (seq !== state.seq) return;

      if (!res.ok) {
        const message = await errorText(res);
        if (seq !== state.seq) return;
        failRender(message);
        return;
      }

      const cols = Number(res.headers.get("X-Ascify-Columns") || state.opts.columns);
      const rows = Number(res.headers.get("X-Ascify-Rows") || 0);
      const ms = Number(res.headers.get("X-Ascify-Ms") || 0);

      if (kind === "txt") {
        const text = await res.text();
        if (seq !== state.seq) return;
        state.text = text;
        state.blob = null;
        showAscii(text, cols, rows);
      } else {
        const blob = await res.blob();
        if (seq !== state.seq) return;
        state.text = "";
        state.blob = { format: kind, blob };
        showSheetImage(blob);
      }
      if (seq !== state.seq) return;

      state.rendered = true;
      els.outLabel.textContent = labelForOutput();
      let note = cols + " × " + rows + " · " + ms + " ms";
      if (animated) {
        note = "动图 " + ((state.info && state.info.frames) || 1) + " 帧 · " + note;
      }
      els.outNote.textContent = note;
      els.outNote.classList.remove("error");
      syncControls();
      recordHistory();
    } catch (err) {
      if (seq !== state.seq || (err && err.name === "AbortError")) return;
      failRender("服务器没有响应，请检查网络后重试。");
    } finally {
      if (state.controller === controller) state.controller = null;
      if (seq === state.seq) setBusy(false);
    }
  }

  function showSheetImage(blob) {
    if (state.sheetUrl) URL.revokeObjectURL(state.sheetUrl);
    state.sheetUrl = URL.createObjectURL(blob);
    els.sheetImg.src = state.sheetUrl;
    els.sheetImg.hidden = false;
    els.ascii.hidden = true;
    els.ascii.textContent = "";
    els.legend.hidden = true;
    hideSheetState();
  }

  function showAscii(text, cols, rows) {
    if (state.sheetUrl) {
      URL.revokeObjectURL(state.sheetUrl);
      state.sheetUrl = null;
    }
    els.ascii.textContent = text;
    els.ascii.hidden = false;
    els.sheetImg.hidden = true;
    els.sheetImg.removeAttribute("src");
    els.legend.hidden = true;
    hideSheetState();
    fitAscii(cols, rows);
  }

  // Size the <pre> so the character grid fills the sheet and mirrors the
  // aspect ratio of the PNG the server would draw for the same settings.
  function fitAscii(cols, rows) {
    const family = state.family[state.opts.language] || "latin";
    const advance = family === "cjk" ? 1.0 : 0.6; // glyph width in em
    const aspect = family === "cjk" ? 1.0 : 2.0; // cell height / width
    const width = Math.max(120, els.sheet.clientWidth - 56);
    const sheetHeight = els.sheet.clientHeight || 440;
    const maxHeight = Math.max(160, Math.min(440, sheetHeight - 48));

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
      fitAscii(cols || state.opts.columns, lines.length);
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
    if (res.status === 504) return "渲染超时，请减少列数或动图帧数后重试。";
    return "无法转换该图片（" + res.status + "）。";
  }

  // -------------------------------------------------------------- downloads

  async function fetchRenderBlob(kind) {
    const res = await fetch("/api/render", { method: "POST", body: formData(kind) });
    if (!res.ok) throw new Error(await errorText(res));
    return await res.blob();
  }

  function saveBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }

  async function download(kind) {
    if (!state.file || !state.rendered || state.busy) return;
    const btn = kind === "png"
      ? els.dlPng
      : kind === "svg"
        ? els.dlSvg
        : kind === "gif"
          ? els.dlGif
          : els.dlTxt;
    const label = btn.textContent;
    const filename =
      "ascify-" +
      state.opts.columns +
      "col-" +
      state.opts.mode +
      "-" +
      state.opts.language +
      "." +
      kind;
    btn.disabled = true;
    btn.textContent = "生成中…";
    try {
      let blob;
      if (kind === "txt" && state.text) {
        blob = new Blob([state.text], { type: "text/plain;charset=utf-8" });
      } else if (state.blob && state.blob.format === kind) {
        blob = state.blob.blob;
      } else {
        blob = await fetchRenderBlob(kind);
      }
      saveBlob(blob, filename);
    } catch (err) {
      showError((err && err.message) || "无法准备下载，请重试。");
    } finally {
      btn.textContent = label;
      syncActionButtons();
    }
  }

  els.dlPng.addEventListener("click", () => download("png"));
  els.dlSvg.addEventListener("click", () => download("svg"));
  els.dlGif.addEventListener("click", () => download("gif"));
  els.dlTxt.addEventListener("click", () => download("txt"));

  async function writeClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return;
      } catch (_) {
        /* fall through to the selection-based fallback */
      }
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand && document.execCommand("copy");
    } catch (_) {
      ok = false;
    }
    area.remove();
    if (!ok) throw new Error("当前浏览器不允许复制，请下载 TXT。");
  }

  function escapeHtml(text) {
    return text.replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[char]));
  }

  async function getAsciiText(controller, seq) {
    if (state.text) return state.text;
    const res = await fetch("/api/render", {
      method: "POST",
      body: formData("txt"),
      signal: controller.signal,
    });
    if (seq !== state.seq) return "";
    if (!res.ok) throw new Error(await errorText(res));
    const text = await res.text();
    if (seq === state.seq) state.text = text;
    return text;
  }

  async function copyAscii(kind = "text") {
    if (!state.file || !state.rendered || state.busy) return;
    const seq = state.seq;
    const btn = kind === "markdown" ? els.copyMarkdown : kind === "html" ? els.copyHtml : els.copyText;
    const controller = new AbortController();
    state.copyController = controller;
    btn.disabled = true;
    try {
      const text = await getAsciiText(controller, seq);
      if (kind === "markdown") {
        await writeClipboard("```text\n" + text.replace(/\n$/, "") + "\n```");
      } else if (kind === "html") {
        await writeClipboard('<pre class="ascify-output">' + escapeHtml(text) + "</pre>");
      } else {
        await writeClipboard(text);
      }
      if (seq !== state.seq) return;
      btn.textContent = "已复制";
      btn.classList.add("is-done");
      if (state.copyTimer) clearTimeout(state.copyTimer);
      state.copyTimer = setTimeout(() => {
        state.copyTimer = 0;
        btn.textContent = kind === "markdown" ? "复制 Markdown" : kind === "html" ? "复制 HTML" : "复制字符";
        btn.classList.remove("is-done");
      }, 1600);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      showError((err && err.message) || "复制失败，请重试。");
    } finally {
      if (state.copyController === controller) state.copyController = null;
      syncActionButtons();
    }
  }

  els.copyText.addEventListener("click", () => copyAscii("text"));
  els.copyMarkdown.addEventListener("click", () => copyAscii("markdown"));
  els.copyHtml.addEventListener("click", () => copyAscii("html"));

  // ------------------------------------------------------------------ utils

  function formatBytes(n) {
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(0) + " KB";
    return (n / 1024 / 1024).toFixed(1) + " MB";
  }

  initTheme();
  showEmpty();
  boot();
})();
