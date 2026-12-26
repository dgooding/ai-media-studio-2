const state = {
  viewMode: ['simple', 'advanced', 'enhance'].includes(localStorage.getItem('studio_view_mode'))
    ? localStorage.getItem('studio_view_mode')
    : 'simple',
  status: null,
  models: [],
  history: [],
  discovered: [],
  scanPreset: 'unfiltered_video',
  imgDraft: true,
  vidDraft: true,
  imgI2IPath: '',
  vidI2VPath: '',
  vidI2VUrl: '',
  lastImgItem: null,
  lastVidItem: null,
  activeSource: null,
  // Simple view state
  dockPos: ['left', 'right', 'top', 'bottom'].includes(localStorage.getItem('studio_dock_pos'))
    ? localStorage.getItem('studio_dock_pos')
    : 'left',
  progressStartedAt: null,
  progressPct: 0,
  progressPhase: '',
  progressRate: '--',
  progressEtaSec: null,
  progressEtaUpdatedAt: null,
  progressTimer: null,
  simpleMedia: ['image', 'video', 'i2v'].includes(localStorage.getItem('studio_simple_media'))
    ? localStorage.getItem('studio_simple_media')
    : 'image',
  simpleStyle: 'unfiltered',
  simpleDraft: true,
  simpleFrames: Math.min(361, Math.max(25, Number(localStorage.getItem('studio_simple_frames')) || 49)),
  simpleEnhance: true,
  simpleFramePath: '',
  simpleFrameUrl: '',
  simpleHeroItem: null,
  simpleRecDownloadId: '',
  presets: { image: [], video: [] },
  undoSimplePrompt: null,
  undoImgPrompt: null,
  undoVidPrompt: null,
  lbItem: null,
  lbZoomMode: 'fit',
  lbScale: 1.0,
  promptModalItem: null,
  // Photo Enhance 10,000x view state
  enhanceSourcePath: '',
  enhanceSourceUrl: '',
  enhanceSourceName: '',
  enhanceSourceMeta: '',
  enhanceSourceWidth: 0,
  enhanceSourceHeight: 0,
  enhanceMode: 'ultra',
  enhanceScale: 2,
  enhancePreset: 'ultra_10000x',
  enhanceVision: true,
  enhanceCompareView: 'split',
  enhanceSplitPct: 50,
  enhanceResultItem: null,
  activeTab: 'image',
  statusInFlight: false,
};

const $ = (id) => document.getElementById(id);

function appendLog(line) {
  const el = $('console-log');
  if (!el) return;
  el.textContent += (el.textContent.endsWith('\n') ? '' : '\n') + line;
  el.scrollTop = el.scrollHeight;
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `HTTP ${res.status}`);
  }
  return data;
}

function modelById(id) {
  return state.models.find((m) => m.id === id || m.repo_id === id);
}

function formatSizeMb(item) {
  const bytes = Number(item?.file_size_bytes);
  const mb = Number.isFinite(bytes) && bytes > 0 ? bytes / (1024 * 1024) : Number(item?.file_size_mb);
  if (!Number.isFinite(mb) || mb <= 0) return '';
  return `${mb >= 10 ? mb.toFixed(1) : mb.toFixed(2)} MB`;
}

function thumbUrl(outputUrl, w = 360) {
  if (!outputUrl) return '';
  if (outputUrl.startsWith('/outputs/')) {
    return `/api/thumb/${outputUrl.slice('/outputs/'.length)}?w=${w}`;
  }
  return outputUrl;
}

function stageImgUrl(item) {
  if (!item?.output_url) return '';
  if ((Number(item.file_size_mb) || 0) > 2.5 || Math.max(item.width || 0, item.height || 0) > 1600) {
    return thumbUrl(item.output_url, 1600);
  }
  return item.output_url;
}

function setDockPos(pos) {
  const valid = ['left', 'right', 'top', 'bottom'].includes(pos) ? pos : 'left';
  state.dockPos = valid;
  localStorage.setItem('studio_dock_pos', valid);
  const ws = $('simple-workspace');
  if (ws) ws.className = `simple-only workspace dock-${valid}`;
  document.querySelectorAll('#dock-snap-group .snap-btn').forEach((b) => {
    b.classList.toggle('active', b.dataset.pos === valid);
  });
}

function setViewMode(mode) {
  const valid = ['simple', 'advanced', 'enhance'].includes(mode) ? mode : 'simple';
  state.viewMode = valid;
  localStorage.setItem('studio_view_mode', valid);
  document.body.classList.toggle('mode-simple', valid === 'simple');
  document.body.classList.toggle('mode-advanced', valid === 'advanced');
  document.body.classList.toggle('mode-enhance', valid === 'enhance');
  $('view-mode-simple')?.classList.toggle('active', valid === 'simple');
  $('view-mode-advanced')?.classList.toggle('active', valid === 'advanced');
  $('view-mode-enhance')?.classList.toggle('active', valid === 'enhance');
  if (valid === 'simple') renderSimpleFilmstrip();
  else if (valid === 'enhance') renderEnhanceFilmstrip();
  else if (valid === 'advanced' && state.activeTab === 'gallery') renderGallery();
}

function formatOptionLabel(m) {
  const star = m.recommended && m.role !== 'lora' ? '★ ' : '';
  const tag = m.downloaded ? `[Already Downloaded · ${m.disk_size_human}]` : '[Download Now]';
  const ram = m.role !== 'lora' && m.est_ram_gb ? ` · ~${m.est_ram_gb}GB` : '';
  const gated = m.gated ? ' · GATED' : '';
  return `${star}${m.name} — ${tag}${ram}${gated}`;
}

function hwBadgeHtml(m) {
  if (!m) return '';
  let cls = 'badge-fits';
  if (m.hw_fit === 'recommended') cls = 'badge-rec';
  else if (m.hw_fit === 'heavy') cls = 'badge-heavy';
  const fit = m.hw_badge ? `<span class="badge ${cls}" title="${m.hw_note || ''}">${m.hw_badge}</span>` : '';
  const unf = m.unfiltered ? `<span class="badge badge-unfiltered">Unfiltered</span>` : '';
  const auto = m.auto_discovered ? `<span class="badge badge-olive">Auto-Discovered</span>` : '';
  return `${fit}${unf}${auto}`;
}

function renderStatusBadgeRow(container, m, allowHide = false) {
  if (!m) {
    if (allowHide) container.classList.add('hidden');
    container.innerHTML = '';
    return;
  }
  container.classList.remove('hidden');
  const statusBadge = m.downloaded
    ? `<span class="badge badge-olive">Already Downloaded · ${m.disk_size_human}</span>`
    : `<span class="badge badge-cobalt">Not Cached</span>`;
  const gatedBadge = m.gated
    ? `<span class="badge ${m.hf_token_present ? 'badge-muted' : 'badge-warn'}">${m.hf_token_present ? 'Gated · Token OK' : 'Gated · Needs HF_TOKEN'}</span>`
    : '';
  const actionBtn = m.downloaded
    ? ''
    : `<button class="btn btn-sm btn-cobalt" onclick="triggerDownload('${m.repo_id}')">Download Now</button>`;

  container.innerHTML = `
    <div style="display:flex;flex-direction:column;gap:4px;">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        ${statusBadge}
        ${hwBadgeHtml(m)}
        ${gatedBadge}
        <span class="mono" style="font-size:11px;color:var(--muted);">${m.repo_id}</span>
      </div>
      ${m.hw_note ? `<div style="font-size:11px;color:var(--muted);">${m.hw_note}</div>` : ''}
    </div>
    <div>${actionBtn}</div>
  `;
}

function populateSelectors() {
  const imgBaseSel = $('img-base-select');
  const imgUnfSel = $('img-unfiltered-select');
  const vidBaseSel = $('vid-base-select');
  const vidUnfSel = $('vid-unfiltered-select');

  const prevImgBase = imgBaseSel.value;
  const prevImgUnf = imgUnfSel.value;
  const prevVidBase = vidBaseSel.value;
  const prevVidUnf = vidUnfSel.value;

  const imgModels = state.models.filter((m) => m.category === 'image' && m.role === 'checkpoint');
  const unfImgModels = state.models.filter((m) => m.category === 'unfiltered' && m.role === 'checkpoint');
  const vidModels = state.models.filter((m) => (m.category === 'video_audio' || m.category === 'video') && m.role === 'checkpoint');
  const unfVidModels = state.models.filter((m) => m.category === 'unfiltered_video' && m.role === 'checkpoint');

  imgBaseSel.innerHTML = imgModels.map((m) => `<option value="${m.id}">${formatOptionLabel(m)}</option>`).join('');
  imgUnfSel.innerHTML = `<option value="">None (Use Base Image Model)</option>` +
    unfImgModels.map((m) => `<option value="${m.id}">${formatOptionLabel(m)}</option>`).join('');
  vidBaseSel.innerHTML = vidModels.map((m) => `<option value="${m.id}">${formatOptionLabel(m)}</option>`).join('');
  vidUnfSel.innerHTML = `<option value="">None (Use Base Video Model)</option>` +
    unfVidModels.map((m) => `<option value="${m.id}">${formatOptionLabel(m)}</option>`).join('');

  // Default to the uncensored same-family checkpoints when available.
  const defaultImgUnf =
    unfImgModels.find((m) => m.downloaded && m.id === 'mlx-community/Z-Image-Turbo-bf16') ||
    unfImgModels.find((m) => m.downloaded);
  const defaultVidUnf =
    unfVidModels.find((m) => m.downloaded && m.id === 'MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4') ||
    unfVidModels.find((m) => m.downloaded && m.family === 'ltx-2.3') ||
    unfVidModels.find((m) => m.downloaded);

  if (prevImgBase && imgModels.some((m) => m.id === prevImgBase)) imgBaseSel.value = prevImgBase;
  if (prevImgUnf && unfImgModels.some((m) => m.id === prevImgUnf)) imgUnfSel.value = prevImgUnf;
  else if (defaultImgUnf) imgUnfSel.value = defaultImgUnf.id;
  if (prevVidBase && vidModels.some((m) => m.id === prevVidBase)) {
    vidBaseSel.value = prevVidBase;
  } else if (state.status?.config?.ltx_default_quant === 'q4') {
    vidBaseSel.value = 'dgrauet/ltx-2.3-mlx-q4';
  }
  if (prevVidUnf && unfVidModels.some((m) => m.id === prevVidUnf)) vidUnfSel.value = prevVidUnf;
  else if (defaultVidUnf) vidUnfSel.value = defaultVidUnf.id;

  refreshImageSelectionMeta();
  refreshVideoSelectionMeta();
  populateSimpleModels();
  if (typeof renderEnhanceSeedvr2Banner === 'function') renderEnhanceSeedvr2Banner();
}

/* ---------- SIMPLE VIEW LOGIC ---------- */
function populateSimpleModels() {
  const sel = $('simple-model-select');
  const dlBtn = $('simple-download-rec-btn');
  const isVideo = state.simpleMedia !== 'image';
  const wantUnfiltered = state.simpleStyle === 'unfiltered';

  // STRICT: ONLY downloaded checkpoints matching current media mode
  const downloaded = state.models.filter((m) => {
    if (!m.downloaded || m.role !== 'checkpoint') return false;
    if (state.simpleMedia === 'image') return !!m.supports_t2i;
    if (state.simpleMedia === 'i2v') return !!m.supports_i2v;
    return !!m.supports_t2v;
  });

  // Sort style-matching and recommended models first
  downloaded.sort((a, b) => {
    const aMatch = (!!a.unfiltered === wantUnfiltered) ? 0 : 1;
    const bMatch = (!!b.unfiltered === wantUnfiltered) ? 0 : 1;
    if (aMatch !== bMatch) return aMatch - bMatch;
    if (a.recommended !== b.recommended) return a.recommended ? -1 : 1;
    return (a.est_ram_gb || 16) - (b.est_ram_gb || 16);
  });

  const prev = sel.value;
  if (downloaded.length === 0) {
    sel.innerHTML = `<option value="">No downloaded ${isVideo ? 'video' : 'image'} models yet</option>`;
    sel.disabled = true;
    // Suggest best recommended model to download
    const recCandidate = state.models.find((m) =>
      m.role === 'checkpoint' &&
      !m.gated &&
      (isVideo ? (wantUnfiltered ? m.category === 'unfiltered_video' : m.category === 'video_audio') : m.category === 'image') &&
      m.recommended
    );
    if (recCandidate) {
      state.simpleRecDownloadId = recCandidate.repo_id;
      dlBtn.textContent = `Download ${recCandidate.name.split('(')[0].trim()} (~${recCandidate.est_ram_gb} GB)`;
      dlBtn.classList.remove('hidden');
    } else {
      dlBtn.classList.add('hidden');
    }
  } else {
    sel.disabled = false;
    dlBtn.classList.add('hidden');
    sel.innerHTML = downloaded.map((m) => {
      const star = m.recommended ? '★ ' : '';
      const unf = m.unfiltered ? '[Unfiltered] ' : '';
      const aud = m.supports_audio ? ' · 48kHz Audio' : '';
      return `<option value="${m.id}">${star}${unf}${m.name} (${m.disk_size_human}${aud})</option>`;
    }).join('');
    if (prev && downloaded.some((m) => m.id === prev)) {
      sel.value = prev;
    } else {
      sel.value = downloaded[0].id;
    }
  }
  updateSimpleRoutingSummary();
}

function updateSimpleRoutingSummary() {
  const kf = $('simple-keyframe-chip');
  kf.classList.toggle('hidden', !state.simpleFramePath);
  if (state.simpleFrameUrl) $('simple-keyframe-img').src = state.simpleFrameUrl;
  $('simple-length-wrap')?.classList.toggle('hidden', state.simpleMedia === 'image');

  const selId = $('simple-model-select').value;
  const m = modelById(selId);
  const autoOffload = state.status?.config?.auto_offload_omlx ?? true;
  const omlxMem = state.status?.omlx?.model_memory_gb || 0;

  if (!m) {
    if ($('simple-model-meta')) $('simple-model-meta').textContent = '--';
    $('simple-routing-summary').innerHTML =
      `<span style="color:var(--warn);">No downloaded model selected — click <strong>Download Recommended</strong> or switch to <strong>Advanced → Model Manager</strong>.</span>`;
    $('simple-audio-note').textContent = state.simpleMedia === 'image' ? 'Image Mode' : 'Video Mode';
    return;
  }

  if ($('simple-model-meta')) {
    $('simple-model-meta').textContent = `${m.disk_size_human} · ~${m.est_ram_gb || 12} GB`;
  }

  // The small uncensored LLM (~6 GB) stays resident next to renders; only big
  // oMLX models get force-offloaded (mirrors studio_core/omlx.py).
  const smallMax = state.status?.config?.small_llm_max_gb ?? 12;
  const bigLlm = omlxMem > smallMax;
  const willOffload = autoOffload && omlxMem > 1 && (bigLlm || m.hw_fit === 'heavy' || state.simpleMedia !== 'image' || !state.simpleDraft);
  const ramMsg = willOffload
    ? `Auto-Offloads LLM (${omlxMem} GB) if needed → Restores After`
    : `~${m.est_ram_gb || 12} GB peak · Coexists with local LLM`;

  $('simple-routing-summary').innerHTML =
    `<strong style="color:var(--olive);">✓ ${m.name}</strong> · ${m.disk_size_human} · ${ramMsg}`;

  if (state.simpleMedia === 'image') {
    $('simple-audio-note').textContent = state.simpleDraft ? '512×512 Fast Draft' : '1024×1024 Full HD';
  } else {
    const res = state.simpleDraft ? '512×288 Draft' : '1280×704 HQ';
    const secs = Math.max(1, Math.round((state.simpleFrames - 1) / 24));
    $('simple-audio-note').textContent = m.supports_audio
      ? `${res} · ~${secs}s (${state.simpleFrames}f) · 48kHz Sync Audio`
      : `${res} · ~${secs}s (${state.simpleFrames}f) · Silent Video`;
  }
}

function renderSimpleHero(item) {
  state.simpleHeroItem = item || null;
  const mediaEl = $('simple-hero-media');
  const actionsEl = $('simple-hero-actions');
  $('simple-qa-card').classList.add('hidden');

  if (!item) {
    mediaEl.innerHTML = `<div class="stage-placeholder">Pick a <strong>Downloaded Model</strong> and describe what you want to create.</div>`;
    const capEl = $('simple-hero-caption');
    capEl.textContent = 'Ready to create locally on Apple Silicon MLX.';
    capEl.classList.remove('clickable');
    capEl.removeAttribute('title');
    $('simple-hero-meta').textContent = 'Ready';
    actionsEl.classList.add('hidden');
    return;
  }

  const mediaTag = item.media_type === 'video'
    ? `<video src="${item.output_url}" controls preload="metadata" loop></video>`
    : `<img src="${stageImgUrl(item)}" decoding="async" alt="Render" />`;
  const modelName = modelById(item.model)?.name || item.model;
  const qLabel = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width}×${item.height}`;

  mediaEl.innerHTML = `
    ${mediaTag}
    <div class="hero-badge-top">
      <span class="glass-chip olive">${qLabel}</span>
      <span class="glass-chip">${modelName}</span>
    </div>
    <button type="button" class="media-delete-btn" title="Delete from disk" aria-label="Delete render" onclick="deleteHistoryItem('${item.id}', event)">×</button>
    <span class="expand-hint">⤢ Click to Scale</span>
  `;
  const heroMedia = mediaEl.querySelector('img, video');
  if (heroMedia && item.media_type === 'image') {
    heroMedia.onclick = () => openLightbox(item);
  }
  const capEl = $('simple-hero-caption');
  capEl.textContent = item.prompt || '';
  capEl.classList.toggle('clickable', !!item.prompt);
  if (item.prompt) capEl.title = 'Click to view & copy full prompt';
  else capEl.removeAttribute('title');
  const sz = formatSizeMb(item);
  $('simple-hero-meta').textContent = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width}×${item.height}${sz ? ` · ${sz}` : ''} · seed ${item.seed}`;

  actionsEl.classList.remove('hidden');
  $('simple-upgrade-btn').classList.toggle('hidden', !item.draft_preview);
  $('simple-enhance-photo-btn')?.classList.toggle('hidden', item.media_type !== 'image');
  $('simple-edit-btn')?.classList.toggle('hidden', item.media_type !== 'image');
  $('simple-animate-btn').classList.toggle('hidden', item.media_type !== 'image');
  renderSimpleFilmstrip();
}

function renderSimpleFilmstrip() {
  const strip = $('simple-filmstrip');
  if (!strip) return;
  if (state.viewMode !== 'simple') return;
  if (!state.history.length) {
    strip.classList.add('hidden');
    strip.innerHTML = '';
    return;
  }
  strip.classList.remove('hidden');
  const recent = state.history.slice(0, 14);
  strip.innerHTML = `<span class="filmstrip-label">Recent</span>` + recent.map((item) => {
    const active = state.simpleHeroItem?.id === item.id ? 'active' : '';
    const thumb = `<img src="${thumbUrl(item.output_url, 240)}" loading="lazy" decoding="async" alt="Thumb" />`;
    const shortTitle = (item.prompt || 'Render').replace(/^["']/, '').slice(0, 18);
    const sz = formatSizeMb(item);
    return `
      <div class="thumb-btn ${active}" role="button" tabindex="0" onclick="selectSimpleHistory('${item.id}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();selectSimpleHistory('${item.id}');}">
        ${thumb}
        <div class="thumb-meta">
          <strong>${shortTitle}…</strong>
          <span>${item.media_type === 'video' ? '▶ ' : ''}${item.draft_preview ? 'Draft' : 'HQ'} · ${item.width}×${item.height}${sz ? ` · ${sz}` : ''}</span>
        </div>
        <button type="button" class="thumb-delete-btn" title="Delete from disk" aria-label="Delete render" onclick="deleteHistoryItem('${item.id}', event)">×</button>
      </div>
    `;
  }).join('');
}

window.selectSimpleHistory = (id) => {
  const item = state.history.find((x) => x.id === id);
  if (item) renderSimpleHero(item);
};

function setSimpleKeyframe(path, url) {
  state.simpleFramePath = path;
  state.simpleFrameUrl = url;
  state.simpleMedia = 'i2v';
  document.querySelectorAll('#simple-media-group .chip-opt').forEach((b) =>
    b.classList.toggle('active', b.dataset.media === 'i2v')
  );
  populateSimpleModels();
  populateSimplePresets();
}

function _formatDuration(sec) {
  const total = Math.max(0, Math.round(sec || 0));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

function _renderProgressTime() {
  const timeEl = $('simple-progress-time');
  const enhTimeEl = $('enhance-progress-time');
  const nowSec = Date.now() / 1000;
  const elapsed = state.progressStartedAt ? Math.max(0, nowSec - state.progressStartedAt) : 0;
  let txt = '';
  if (state.progressPct >= 100) {
    txt = `${_formatDuration(elapsed)} elapsed · Done`;
  } else {
    let etaTxt = '';
    if (typeof state.progressEtaSec === 'number' && state.progressEtaSec >= 0) {
      const drift = state.progressEtaUpdatedAt ? Math.max(0, nowSec - state.progressEtaUpdatedAt) : 0;
      const rem = Math.max(0, state.progressEtaSec - drift);
      etaTxt = ` · ~${_formatDuration(rem)} left`;
    }
    txt = `${_formatDuration(elapsed)} elapsed${etaTxt}`;
  }
  if (timeEl) timeEl.textContent = txt;
  if (enhTimeEl) enhTimeEl.textContent = txt;
}

function isJobActive() {
  return !!(state.activeSource || state.status?.active_job?.status === 'running');
}

function setEnhanceNotice(msg) {
  const el = $('enhance-notice');
  if (!el) return;
  if (!msg) {
    el.classList.add('hidden');
    el.textContent = '';
  } else {
    el.textContent = msg;
    el.classList.remove('hidden');
  }
}

function syncActiveJobButtons(forceRunning = null) {
  const running = forceRunning === null ? isJobActive() : !!forceRunning;
  const runBtn = $('enhance-run-btn');
  if (runBtn) {
    runBtn.disabled = running;
    runBtn.textContent = running ? '⏳ Job Running · Click Stop Above' : '✦ Enhance Photo 10,000×';
  }
}

function setSimpleProgress(visible, optsOrLabel = '', pctArg = 0) {
  const strip = $('simple-progress-strip');
  const enhStrip = $('enhance-progress-strip');
  const topPill = $('topbar-active-job');
  const topTxt = $('topbar-job-text');
  if (!visible) {
    if (strip) strip.classList.add('hidden');
    if (enhStrip) enhStrip.classList.add('hidden');
    if (topPill) topPill.classList.add('hidden');
    if (state.progressTimer) {
      clearInterval(state.progressTimer);
      state.progressTimer = null;
    }
    state.progressStartedAt = null;
    state.progressEtaSec = null;
    state.progressEtaUpdatedAt = null;
    state.progressPct = 0;
    const bar = $('simple-progress-bar');
    if (bar) bar.style.width = '0%';
    const eBar = $('enhance-progress-bar');
    if (eBar) eBar.style.width = '0%';
    syncActiveJobButtons(false);
    return;
  }

  const opts = typeof optsOrLabel === 'object' && optsOrLabel !== null
    ? optsOrLabel
    : { phase: optsOrLabel, pct: pctArg };
  const pct = Math.max(0, Math.min(100, Number(opts.pct ?? opts.progress ?? state.progressPct ?? 0)));
  const phase = opts.phase || state.progressPhase || 'Working…';
  const rate = opts.rate !== undefined ? (opts.rate || '--') : (state.progressRate || '--');

  if (opts.startedAt) {
    state.progressStartedAt = Number(opts.startedAt);
  } else if (!state.progressStartedAt) {
    state.progressStartedAt = Date.now() / 1000;
  }
  state.progressPct = pct;
  state.progressPhase = phase;
  state.progressRate = rate;

  if (opts.etaSec !== undefined) {
    state.progressEtaSec = opts.etaSec === null ? null : Number(opts.etaSec);
    state.progressEtaUpdatedAt = Date.now() / 1000;
  }

  if (strip) {
    strip.classList.remove('hidden');
    $('simple-progress-phase').textContent = phase;
    $('simple-progress-pct').textContent = `${Math.round(pct)}%`;
    $('simple-progress-bar').style.width = `${pct}%`;
    $('simple-progress-rate').textContent = rate;
  }
  if (enhStrip) {
    enhStrip.classList.remove('hidden');
    $('enhance-progress-phase').textContent = phase;
    $('enhance-progress-pct').textContent = `${Math.round(pct)}%`;
    $('enhance-progress-bar').style.width = `${pct}%`;
    $('enhance-progress-rate').textContent = rate;
  }
  if (topPill && topTxt) {
    topPill.classList.remove('hidden');
    topTxt.textContent = `${Math.round(pct)}% · ${phase}`;
    topPill.title = `${Math.round(pct)}% · ${phase}`;
  }
  syncActiveJobButtons(true);
  _renderProgressTime();

  if (!state.progressTimer && pct < 100) {
    state.progressTimer = setInterval(_renderProgressTime, 1000);
  } else if (pct >= 100 && state.progressTimer) {
    clearInterval(state.progressTimer);
    state.progressTimer = null;
  }
}

/* ---------- DYNAMIC PROMPT PRESETS & REWRITER ---------- */
async function refreshPresets() {
  try {
    const data = await api('/api/presets');
    state.presets = {
      image: data.image || [],
      video: data.video || [],
    };
    const renderOpts = (list) =>
      list.map((p) => `<option value="${p.id}" title="${p.short_desc}">${p.name}</option>`).join('');
    $('img-preset-select').innerHTML = renderOpts(state.presets.image);
    $('vid-preset-select').innerHTML = renderOpts(state.presets.video);
    populateSimplePresets();
  } catch (err) {
    console.error('Failed to load presets:', err);
  }
}

function populateSimplePresets() {
  const sel = $('simple-preset-select');
  if (!sel) return;
  const list = state.simpleMedia === 'image' ? (state.presets.image || []) : (state.presets.video || []);
  const prev = sel.value;
  sel.innerHTML = list.map((p) => `<option value="${p.id}" title="${p.short_desc}">${p.name}</option>`).join('');
  if (prev && list.some((p) => p.id === prev)) {
    sel.value = prev;
  }
}

const _REWRITE_SCOPES = {
  simple: { promptId: 'simple-prompt', presetId: 'simple-preset-select', btnId: 'simple-rewrite-btn', undoId: 'simple-undo-btn', undoKey: 'undoSimplePrompt' },
  img: { promptId: 'img-prompt', presetId: 'img-preset-select', btnId: 'img-enhance-btn', undoId: 'img-undo-btn', undoKey: 'undoImgPrompt' },
  vid: { promptId: 'vid-prompt', presetId: 'vid-preset-select', btnId: 'vid-enhance-btn', undoId: 'vid-undo-btn', undoKey: 'undoVidPrompt' },
};

async function runPresetRewrite(scope) {
  const cfg = _REWRITE_SCOPES[scope];
  const promptEl = $(cfg.promptId);
  const raw = promptEl.value.trim();
  if (!raw) return alert('Enter a short description first.');

  const btn = $(cfg.btnId);
  btn.disabled = true;
  if (scope === 'simple') setSimpleProgress(true, 'Rewriting prompt with local LLM…', 30);

  let mediaType = 'image';
  let syncAudio = false;
  if (scope === 'simple') {
    mediaType = state.simpleMedia === 'image' ? 'image' : (state.simpleFramePath ? 'i2v' : 'video');
    const m = modelById($('simple-model-select').value);
    syncAudio = mediaType !== 'image' ? (m ? !!m.supports_audio : true) : false;
  } else if (scope === 'vid') {
    mediaType = state.vidI2VPath ? 'i2v' : 'video';
    syncAudio = $('vid-sync-audio').checked;
  }

  try {
    // Preserve original rough seed when auditioning multiple presets on the same prompt
    if (!state[cfg.undoKey] || promptEl.dataset.lastRewritten !== raw) {
      state[cfg.undoKey] = raw;
    }
    const baseInput = state[cfg.undoKey];
    const presetId = $(cfg.presetId).value || 'auto';
    const res = await api('/api/enhance', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        raw_prompt: baseInput,
        media_type: mediaType,
        sync_audio: syncAudio,
        preset_id: presetId,
      }),
    });
    const nextPrompt = res.enhanced_prompt || raw;
    promptEl.value = nextPrompt;
    promptEl.dataset.lastRewritten = nextPrompt;
    $(cfg.undoId).classList.remove('hidden');
    appendLog(
      res.fallback
        ? `Preset "${res.preset_name}" applied via offline template (${res.reason || 'oMLX offline'})`
        : `Rewrote with "${res.preset_name}" via local ${res.model_id}`
    );
  } finally {
    btn.disabled = false;
    if (scope === 'simple') setSimpleProgress(false);
  }
}

function undoPromptRewrite(scope) {
  const cfg = _REWRITE_SCOPES[scope];
  if (state[cfg.undoKey] !== null) {
    $(cfg.promptId).value = state[cfg.undoKey];
    delete $(cfg.promptId).dataset.lastRewritten;
    state[cfg.undoKey] = null;
  }
  $(cfg.undoId).classList.add('hidden');
}

/* ---------- ADVANCED VIEW LOGIC ---------- */
function populateLoraSelect(selectEl, family) {
  const prev = selectEl.value;
  const loras = state.models.filter((m) => m.role === 'lora' && (!family || m.family === family));
  selectEl.innerHTML = `<option value="">None</option>` +
    loras.map((m) => `<option value="${m.id}">${m.unfiltered ? '[Unfiltered] ' : ''}${formatOptionLabel(m)}</option>`).join('');
  if (prev && loras.some((m) => m.id === prev)) selectEl.value = prev;
}

function activeImageModelEntry() {
  const unf = $('img-unfiltered-select').value;
  const base = $('img-base-select').value;
  return modelById(unf || base);
}

function activeVideoModelEntry() {
  const unf = $('vid-unfiltered-select').value;
  const base = $('vid-base-select').value;
  return modelById(unf || base);
}

function refreshImageSelectionMeta() {
  const base = modelById($('img-base-select').value);
  const unf = modelById($('img-unfiltered-select').value);
  renderStatusBadgeRow($('img-base-status'), base, false);
  renderStatusBadgeRow($('img-unfiltered-status'), unf, true);

  const active = unf || base;
  populateLoraSelect($('img-lora-select'), active?.family);
  renderStatusBadgeRow($('img-lora-status'), modelById($('img-lora-select').value), true);
}

function refreshVideoSelectionMeta() {
  const base = modelById($('vid-base-select').value);
  const unf = modelById($('vid-unfiltered-select').value);
  renderStatusBadgeRow($('vid-base-status'), base, false);
  renderStatusBadgeRow($('vid-unfiltered-status'), unf, true);

  const active = unf || base;
  populateLoraSelect($('vid-lora-select'), active?.family);
  renderStatusBadgeRow($('vid-lora-status'), modelById($('vid-lora-select').value), true);

  const syncBox = $('vid-sync-audio');
  if (active && !active.supports_audio) {
    syncBox.checked = false;
    syncBox.disabled = true;
  } else {
    syncBox.disabled = false;
  }
}

function renderModelsGrid() {
  const filter = $('model-filter-cat').value;
  const items = state.models.filter((m) => {
    if (filter === 'all') return true;
    if (filter === 'recommended') return !!m.recommended;
    return m.category === filter;
  });
  $('models-grid').innerHTML = items.map((m) => `
    <div class="model-card">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
          <strong style="font-size:13px;">${m.name}</strong>
          <span class="badge ${m.downloaded ? 'badge-olive' : 'badge-cobalt'}">
            ${m.downloaded ? `Already Downloaded · ${m.disk_size_human}` : 'Not Cached'}
          </span>
        </div>
        <div class="mono" style="font-size:11px;color:var(--muted);margin:4px 0 6px;">${m.repo_id}</div>
        <div style="font-size:12px;color:var(--muted);">${m.description || ''}</div>
        ${m.hw_note ? `<div style="font-size:11px;color:var(--ink);margin-top:5px;">${m.hw_note}</div>` : ''}
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
        <div style="display:flex;gap:4px;flex-wrap:wrap;">
          ${hwBadgeHtml(m)}
          <span class="badge badge-muted">${m.family}</span>
          <span class="badge badge-muted">${m.engine}</span>
          ${m.supports_audio ? `<span class="badge badge-olive">48kHz Audio</span>` : ''}
          ${m.gated ? `<span class="badge ${m.hf_token_present ? 'badge-muted' : 'badge-warn'}">${m.hf_token_present ? 'Gated · Token OK' : 'Gated · Needs Token'}</span>` : ''}
        </div>
        ${m.downloaded ? '' : `<button class="btn btn-sm btn-cobalt" onclick="triggerDownload('${m.repo_id}')">Download Now</button>`}
      </div>
    </div>
  `).join('');
}

function renderDiscoveredModels() {
  const box = $('hf-scan-results');
  if (!state.discovered.length) {
    box.classList.add('hidden');
    box.innerHTML = '';
    return;
  }
  box.classList.remove('hidden');
  box.innerHTML = state.discovered.map((m, idx) => `
    <div class="model-card">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
          <strong style="font-size:13px;">${m.name}</strong>
          <span class="mono" style="font-size:11px;color:var(--muted);">↓ ${(m.downloads || 0).toLocaleString()}</span>
        </div>
        <div class="mono" style="font-size:11px;color:var(--muted);margin:4px 0 6px;">${m.repo_id}</div>
        <div style="font-size:12px;color:var(--muted);">${m.hw_note || m.description || ''}</div>
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
        <div style="display:flex;gap:4px;flex-wrap:wrap;">
          ${hwBadgeHtml(m)}
          <span class="badge badge-muted">${m.family}</span>
          ${m.supports_audio ? `<span class="badge badge-olive">Audio+Video</span>` : ''}
        </div>
        ${m.already_in_catalog
          ? `<span class="badge badge-olive">In Studio</span>`
          : `<button class="btn btn-sm btn-cobalt" onclick="importDiscovered(${idx})">+ Add to Studio</button>`}
      </div>
    </div>
  `).join('');
}

window.importDiscovered = async (idx) => {
  const entry = state.discovered[idx];
  if (!entry) return;
  try {
    const data = await api('/api/models/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(entry),
    });
    state.models = data.models || [];
    entry.already_in_catalog = true;
    populateSelectors();
    renderModelsGrid();
    renderDiscoveredModels();
    appendLog(`Imported ${entry.repo_id} into models.json (${entry.hw_badge})`);
  } catch (err) {
    alert(err.message);
  }
};

async function runHfDiscovery(preset, query) {
  $('hf-scan-btn').disabled = true;
  $('hf-scan-status').textContent = `Scanning Hugging Face Hub (${query ? `query="${query}"` : preset})…`;
  try {
    const data = await api('/api/models/discover', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ preset, query: query || '', limit: 24 }),
    });
    state.discovered = data.results || [];
    $('hf-scan-status').textContent = `Found ${state.discovered.length} MLX media models/LoRAs (${state.discovered.filter((x) => x.recommended).length} ★ Recommended for 64 GB).`;
    renderDiscoveredModels();
  } catch (err) {
    $('hf-scan-status').textContent = `HF scan failed: ${err.message}`;
  } finally {
    $('hf-scan-btn').disabled = false;
  }
}

function renderGallery() {
  const grid = $('gallery-grid');
  if (!grid) return;
  if (state.viewMode !== 'advanced' || state.activeTab !== 'gallery') return;
  if (!state.history.length) {
    grid.innerHTML = `<div style="color:var(--muted);font-size:13px;">No renders saved yet. Generate a Draft Preview to populate your local gallery.</div>`;
    return;
  }
  grid.innerHTML = state.history.map((item) => {
    const sz = formatSizeMb(item);
    const isVid = item.media_type === 'video';
    const media = `<img src="${thumbUrl(item.output_url, 480)}" loading="lazy" decoding="async" alt="Render" />${isVid ? `<span class="video-play-pill">▶ Video</span>` : ''}`;
    return `
      <div class="gallery-item">
        <div class="gallery-thumb" onclick="openLightboxById('${item.id}')">
          ${media}
          <button type="button" class="media-delete-btn" title="Delete from disk" aria-label="Delete render" onclick="deleteHistoryItem('${item.id}', event)">×</button>
          <span class="expand-hint">⤢ Expand</span>
        </div>
        <div class="gallery-body">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span class="badge ${item.draft_preview ? 'badge-muted' : 'badge-olive'}">
              ${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width}×${item.height}
            </span>
            <span class="mono" style="font-size:11px;color:var(--muted);">${sz ? `${sz} · ` : ''}s:${item.seed}</span>
          </div>
          <div class="gallery-prompt-preview" title="Click to view & copy full prompt" onclick="openPromptModalById('${item.id}')">${item.prompt}</div>
          <div class="mono" style="font-size:10.5px;color:var(--muted);">${item.model}</div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            ${item.draft_preview ? `<button class="btn btn-sm btn-primary" onclick="promoteItem('${item.id}')">Promote to HQ</button>` : ''}
            ${item.media_type === 'image' ? `<button class="btn btn-sm btn-cobalt" onclick="sendHistoryToI2V('${item.id}')">Send to I2V</button>` : ''}
            <button class="btn btn-sm btn-olive" onclick="inspectHistoryItem('${item.id}')">LLM Inspect</button>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

async function refreshModels() {
  const data = await api('/api/models');
  state.models = data.models || [];
  populateSelectors();
  renderModelsGrid();
}

async function refreshHistory() {
  const data = await api('/api/history');
  state.history = data.items || [];
  renderGallery();
  if (!state.simpleHeroItem && state.history.length) {
    renderSimpleHero(state.history[0]);
  } else {
    renderSimpleFilmstrip();
  }
  if (typeof renderEnhanceFilmstrip === 'function') renderEnhanceFilmstrip();
}

async function refreshStatus() {
  if (state.statusInFlight) return;
  state.statusInFlight = true;
  try {
    const data = await api('/api/status');
    state.status = data;

    const locked = !!data.config?.offline_lock;
    const lockPill = $('offline-lock-pill');
    lockPill.className = `pill clickable ${locked ? 'olive' : 'warn'}`;
    $('offline-lock-text').textContent = locked ? '100% Local' : 'Offline Lock: OFF';

    const autoOff = data.config?.auto_offload_omlx ?? true;
    const autoPill = $('auto-offload-pill');
    autoPill.className = `pill clickable ${autoOff ? 'olive' : 'warn'}`;
    $('auto-offload-text').textContent = autoOff ? 'Offload LLM: ON' : 'Offload LLM: OFF';

    const omlx = data.omlx || {};
    const omlxPill = $('omlx-pill');
    if (omlx.online) {
      omlxPill.className = 'pill olive';
      const memStr = omlx.model_memory_gb ? `${omlx.model_memory_gb} GB` : 'Ready';
      omlxPill.textContent = `Local LLM · ${memStr}`;
      omlxPill.title = omlx.model_id ? `Local oMLX Model: ${omlx.model_id}` : 'Local oMLX Vision/Language Server';
    } else {
      omlxPill.className = 'pill warn';
      omlxPill.textContent = 'Local LLM: Offloaded';
      omlxPill.title = 'Local oMLX Vision/Language Server';
    }

    const mem = data.memory || {};
    $('ram-text').textContent = `RAM ${mem.used_gb ?? '--'} / ${mem.total_gb ?? '--'} GB`;
    const fill = $('ram-fill');
    fill.style.width = `${Math.min(100, mem.percent || 0)}%`;
    fill.className = `ram-fill ${(mem.percent || 0) > 80 ? 'high' : ''}`;

    if (data.config?.ltx_default_quant) {
      $('quant-switch').value = data.config.ltx_default_quant;
    }

    const badge = $('job-status-badge');
    if (data.active_job && data.active_job.status === 'running') {
      badge.className = 'badge badge-warn';
      badge.textContent = `RUNNING · ${data.active_job.summary}`;
      if (!state.activeSource && data.active_job.id) {
        setSimpleProgress(true, {
          phase: data.active_job.phase || data.active_job.summary || 'Rendering…',
          pct: data.active_job.progress ?? 12,
          rate: data.active_job.rate || '--',
          etaSec: data.active_job.eta_sec ?? null,
          startedAt: data.active_job.started_at,
        });
        attachJobStream(data.active_job.id);
      } else {
        syncActiveJobButtons(true);
      }
    } else {
      badge.className = 'badge badge-muted';
      badge.textContent = 'IDLE';
      if (!state.activeSource) {
        setSimpleProgress(false);
        setEnhanceNotice('');
      }
    }
    updateSimpleRoutingSummary();
  } catch (err) {
    console.error(err);
  } finally {
    state.statusInFlight = false;
  }
}

function attachJobStream(jobId, onDone) {
  if (state.activeSource) {
    state.activeSource.close();
  }
  $('console-log').textContent = '';
  $('job-status-badge').className = 'badge badge-warn';
  $('job-status-badge').textContent = `RUNNING · ${jobId}`;
  setSimpleProgress(true, { phase: 'Starting local MLX job…', pct: 5, rate: '--' });

  const es = new EventSource(`/api/jobs/${jobId}/events`);
  state.activeSource = es;

  es.onmessage = async (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === 'progress') {
      setSimpleProgress(true, {
        phase: msg.phase || 'Working…',
        pct: msg.progress ?? 0,
        rate: msg.rate || '--',
        etaSec: msg.eta_sec ?? null,
        startedAt: msg.started_at,
      });
    } else if (msg.type === 'log') {
      appendLog(msg.line);
      if (msg.line.includes('[AUTO-RAM]') && state.progressPct < 10) {
        setSimpleProgress(true, { phase: msg.line.replace('[AUTO-RAM]', '').trim(), pct: 8, rate: '--' });
      }
    } else if (msg.type === 'done') {
      es.close();
      state.activeSource = null;
      $('job-status-badge').className = 'badge badge-olive';
      $('job-status-badge').textContent = 'DONE';
      setSimpleProgress(true, { phase: 'Complete · 0 GB idle RAM', pct: 100, rate: state.progressRate || '--', etaSec: 0 });
      setTimeout(() => setSimpleProgress(false), 1200);
      await refreshStatus();
      await refreshModels();
      await refreshHistory();
      if (msg.result && msg.result.output_url) {
        if (msg.result.mode === 'enhance' && typeof renderEnhanceResult === 'function') {
          renderEnhanceResult(msg.result);
        }
        renderSimpleHero(msg.result);
      }
      if (onDone) onDone(msg.result);
    } else if (msg.type === 'error' || msg.type === 'killed') {
      es.close();
      state.activeSource = null;
      $('job-status-badge').className = 'badge badge-warn';
      $('job-status-badge').textContent = msg.type.toUpperCase();
      setSimpleProgress(false);
      appendLog(`[${msg.type.toUpperCase()}] ${msg.error || ''}`);
      await refreshStatus();
      alert(`${msg.type === 'killed' ? 'Render killed' : 'Job failed'}: ${msg.error || ''}`);
    }
  };
}

window.triggerDownload = async (repoId) => {
  try {
    appendLog(`Starting explicit download for ${repoId}…`);
    const { job_id } = await api('/api/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ repo_id: repoId }),
    });
    attachJobStream(job_id, () => {
      appendLog(`Download complete: ${repoId}`);
    });
  } catch (err) {
    alert(err.message);
  }
};

function renderImageResult(item) {
  state.lastImgItem = item;
  const sz = formatSizeMb(item);
  $('img-stage-meta').textContent = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width}×${item.height}${sz ? ` · ${sz}` : ''} · seed ${item.seed}`;
  $('img-stage-frame').innerHTML = `<img src="${stageImgUrl(item)}" decoding="async" alt="Generated image" /><span class="expand-hint">⤢ Click to Scale</span>`;
  const imgEl = $('img-stage-frame').querySelector('img');
  if (imgEl) imgEl.onclick = () => openLightbox(item);
  $('img-stage-actions').classList.remove('hidden');
  $('img-promote-btn').classList.toggle('hidden', !item.draft_preview);
  $('img-qwen-box').classList.add('hidden');
}

/* ---------- SCALABLE LIGHTBOX ---------- */
function renderLightboxMedia() {
  const item = state.lbItem;
  if (!item) return;
  const stage = $('lb-stage');
  const isFit = state.lbZoomMode === 'fit';
  stage.classList.toggle('fit', isFit);
  stage.classList.toggle('zoomed', !isFit);

  if (item.media_type === 'video') {
    stage.innerHTML = `<video src="${item.output_url}" controls autoplay loop></video>`;
  } else {
    const imgSrc = isFit ? stageImgUrl(item) : item.output_url;
    stage.innerHTML = `<img src="${imgSrc}" decoding="async" alt="Scalable preview" />`;
    const imgEl = stage.querySelector('img');
    if (imgEl) {
      if (!isFit) {
        const targetW = Math.round((item.width || 1024) * state.lbScale);
        imgEl.style.width = `${targetW}px`;
        imgEl.style.height = 'auto';
      } else {
        imgEl.style.width = '';
        imgEl.style.height = '';
      }
      imgEl.onclick = () => {
        if (state.lbZoomMode === 'fit') {
          state.lbZoomMode = 'zoom';
          state.lbScale = 1.0;
        } else {
          state.lbZoomMode = 'fit';
        }
        renderLightboxMedia();
      };
    }
  }

  $('lb-zoom-readout').textContent = isFit ? 'Fit' : `${Math.round(state.lbScale * 100)}%`;
  $('lb-zoom-fit').classList.toggle('btn-cobalt', isFit);
  $('lb-zoom-100').classList.toggle('btn-cobalt', !isFit && Math.abs(state.lbScale - 1.0) < 0.01);
}

window.openLightbox = (item) => {
  if (!item) return;
  state.lbItem = item;
  state.lbZoomMode = 'fit';
  state.lbScale = 1.0;

  const sz = formatSizeMb(item);
  $('lb-title').textContent = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width}×${item.height}`;
  $('lb-meta').textContent = `${modelById(item.model)?.name || item.model}${sz ? ` · ${sz}` : ''} · seed ${item.seed}`;
  $('lb-caption').textContent = item.prompt || '';
  $('lb-open-raw').href = item.output_url;
  $('lb-upgrade').classList.toggle('hidden', !item.draft_preview);
  $('lb-enhance')?.classList.toggle('hidden', item.media_type !== 'image');
  $('lb-animate').classList.toggle('hidden', item.media_type !== 'image');

  $('media-lightbox').classList.remove('hidden');
  renderLightboxMedia();
};

window.openLightboxById = (id) => {
  const item = state.history.find((x) => x.id === id);
  if (item) openLightbox(item);
};

function closeLightbox() {
  $('media-lightbox').classList.add('hidden');
  state.lbItem = null;
}

function _escHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatRenderMinutes(item) {
  const secVal = Number(item?.render_time_sec);
  const minVal = Number(item?.render_time_min);
  const sec = Number.isFinite(secVal) && secVal > 0
    ? secVal
    : (Number.isFinite(minVal) && minVal > 0 ? minVal * 60 : 0);
  if (sec <= 0) return 'Not recorded';
  const minsText = `${(sec / 60).toFixed(2)} min`;
  const totalSec = Math.round(sec);
  const clockText = totalSec >= 60
    ? `${Math.floor(totalSec / 60)}m ${totalSec % 60}s`
    : `${totalSec}s`;
  return `${minsText} (${clockText})`;
}

function openPromptModal(item) {
  if (!item || !item.prompt) return;
  state.promptModalItem = item;
  const modelName = modelById(item.model)?.name || item.model;
  const sz = formatSizeMb(item);
  $('prompt-modal-meta').textContent = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width}×${item.height}${sz ? ` · ${sz}` : ''} · seed ${item.seed}`;

  const paramParts = [];
  if (item.steps) paramParts.push(`${item.steps} steps`);
  if (item.media_type === 'video' && item.frames) {
    paramParts.push(`${item.frames}f · ${item.sync_audio ? '48kHz Audio' : 'Silent'}`);
  }
  if (item.lora) paramParts.push(`LoRA: ${item.lora}`);
  const modelDisplay = modelName !== item.model ? `${modelName} (${item.model})` : modelName;
  const modelSpec = paramParts.length ? `${modelDisplay} · ${paramParts.join(' · ')}` : modelDisplay;
  const machineSpec = item.machine?.summary || (state.status?.machine?.summary ? `${state.status.machine.summary} (this Mac)` : 'Apple Silicon (Local MLX)');

  const specsEl = $('prompt-modal-specs');
  if (specsEl) {
    specsEl.innerHTML = [
      ['Model', modelSpec],
      ['Render Time', formatRenderMinutes(item)],
      ['Machine', machineSpec],
    ].map(([k, v]) => `<span class="spec-k">${k}</span><span class="spec-v">${_escHtml(v)}</span>`).join('');
  }

  $('prompt-modal-text').textContent = item.prompt;
  const copyBtn = $('prompt-modal-copy');
  if (copyBtn) copyBtn.textContent = 'Copy Prompt';
  $('prompt-modal').classList.remove('hidden');
}

function closePromptModal() {
  $('prompt-modal')?.classList.add('hidden');
  state.promptModalItem = null;
}

window.openPromptModalById = (id) => {
  const item = state.history.find((x) => x.id === id);
  if (item) openPromptModal(item);
};

window.deleteHistoryItem = async (id, ev) => {
  if (ev) {
    ev.stopPropagation();
    ev.preventDefault();
  }
  const target = state.history.find((x) => x.id === id);
  try {
    const res = await api(`/api/history/${encodeURIComponent(id)}`, { method: 'DELETE' });
    state.history = state.history.filter((x) => x.id !== id);

    if (state.lbItem?.id === id) closeLightbox();
    if (state.promptModalItem?.id === id) closePromptModal();

    const deletedPath = target?.output_path;
    if (deletedPath && state.simpleFramePath === deletedPath) {
      state.simpleFramePath = '';
      state.simpleFrameUrl = '';
      updateSimpleRoutingSummary();
    }
    if (deletedPath && state.imgI2IPath === deletedPath) {
      state.imgI2IPath = '';
      $('img-i2i-drop').classList.remove('has-image');
      $('img-i2i-drop').textContent = 'Drop image here or click to attach (optional I2I)';
      $('img-i2i-clear').classList.add('hidden');
    }
    if (deletedPath && state.vidI2VPath === deletedPath) {
      state.vidI2VPath = '';
      state.vidI2VUrl = '';
      $('vid-i2v-drop').classList.remove('has-image');
      $('vid-i2v-drop').textContent = 'Drop start keyframe image for I2V, click to upload, or use "Send to I2V" from Image Studio';
      $('vid-i2v-controls').classList.add('hidden');
    }
    if (state.lastImgItem?.id === id) state.lastImgItem = null;
    if (state.lastVidItem?.id === id) state.lastVidItem = null;
    if (state.enhanceResultItem?.id === id) {
      state.enhanceResultItem = null;
      if (typeof renderEnhanceStage === 'function') renderEnhanceStage();
    }
    if (deletedPath && state.enhanceSourcePath === deletedPath) {
      if (typeof clearEnhanceSource === 'function') clearEnhanceSource();
    }

    renderGallery();
    if (state.simpleHeroItem?.id === id) {
      renderSimpleHero(state.history[0] || null);
    }
    renderSimpleFilmstrip();
    if (typeof renderEnhanceFilmstrip === 'function') renderEnhanceFilmstrip();
    appendLog(`Deleted render ${id}${res.deleted_file ? ` (${res.deleted_file})` : ''}`);
  } catch (err) {
    alert(err.message);
  }
};

function stepLightbox(delta) {
  if (!state.lbItem || !state.history.length) return;
  const idx = state.history.findIndex((x) => x.id === state.lbItem.id);
  if (idx === -1) return;
  const nextIdx = (idx + delta + state.history.length) % state.history.length;
  openLightbox(state.history[nextIdx]);
}

function renderVideoResult(item) {
  state.lastVidItem = item;
  const sz = formatSizeMb(item);
  $('vid-stage-meta').textContent = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width}×${item.height} · ${item.frames}f · ${item.sync_audio ? '48kHz Audio' : 'Silent'}${sz ? ` · ${sz}` : ''} · seed ${item.seed}`;
  $('vid-stage-frame').innerHTML = `<video src="${item.output_url}" controls preload="metadata" loop></video>`;
  $('vid-stage-actions').classList.remove('hidden');
  $('vid-promote-btn').classList.toggle('hidden', !item.draft_preview);
  $('vid-qwen-box').classList.add('hidden');
}

window.promoteItem = async (historyId) => {
  try {
    const item = state.history.find((x) => x.id === historyId);
    const { job_id } = await api('/api/promote-hq', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ history_id: historyId, use_seedvr2: true }),
    });
    attachJobStream(job_id, (res) => {
      if (item?.media_type === 'video') renderVideoResult(res);
      else renderImageResult(res);
    });
  } catch (err) {
    alert(err.message);
  }
};

function setVideoKeyframe(path, url) {
  state.vidI2VPath = path;
  state.vidI2VUrl = url;
  const drop = $('vid-i2v-drop');
  drop.classList.add('has-image');
  drop.innerHTML = `<img src="${url}" alt="I2V Keyframe" /><div class="mono" style="font-size:11px;">${path}</div>`;
  $('vid-i2v-controls').classList.remove('hidden');
}

window.sendHistoryToI2V = (historyId) => {
  const item = state.history.find((x) => x.id === historyId);
  if (!item) return;
  setVideoKeyframe(item.output_path, item.output_url);
  switchTab('video');
};

async function runQwenInspection(mediaPath, prompt, boxEl, targetPromptEl) {
  boxEl.classList.remove('hidden');
  boxEl.innerHTML = 'Analyzing frame with local vision LLM…';
  try {
    const res = await api('/api/qwen/inspect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ media_path: mediaPath, original_prompt: prompt }),
    });
    boxEl.innerHTML = `
      <div><strong>Local LLM QA</strong> (Score: <span class="mono">${res.score_1_to_10 ?? '--'}/10</span> · Promote HQ: <span class="mono">${res.recommend_promote_hq ? 'YES' : 'Refine First'}</span>)</div>
      <div style="margin-top:4px;"><strong>Strengths:</strong> ${res.strengths || '—'}</div>
      <div><strong>Notes:</strong> ${res.issues || '—'}</div>
      ${res.refined_prompt ? `<div style="margin-top:6px;"><button class="btn btn-sm btn-olive" id="apply-refined-tmp">Apply Refined Prompt</button></div>` : ''}
    `;
    const btn = boxEl.querySelector('#apply-refined-tmp');
    if (btn && targetPromptEl && res.refined_prompt) {
      btn.onclick = () => {
        targetPromptEl.value = res.refined_prompt;
      };
    }
  } catch (err) {
    boxEl.innerHTML = `Inspection failed: ${err.message}`;
  }
}

window.inspectHistoryItem = (historyId) => {
  const item = state.history.find((x) => x.id === historyId);
  if (!item) return;
  if (item.media_type === 'video') {
    renderVideoResult(item);
    switchTab('video');
    runQwenInspection(item.output_path, item.prompt, $('vid-qwen-box'), $('vid-prompt'));
  } else {
    renderImageResult(item);
    switchTab('image');
    runQwenInspection(item.output_path, item.prompt, $('img-qwen-box'), $('img-prompt'));
  }
};

function renderCustomDrawer(containerEl) {
  containerEl.innerHTML = `
    <div style="font-weight:700;font-size:12px;margin-bottom:8px;">Add Custom Hugging Face Repo or LoRA</div>
    <div class="row">
      <input id="c-repo-${containerEl.id}" type="text" placeholder="owner/repo-name" />
      <input id="c-file-${containerEl.id}" type="text" placeholder="optional .safetensors filename" />
    </div>
    <div class="row" style="margin-top:8px;">
      <select id="c-family-${containerEl.id}">
        <option value="ltx-2.3">ltx-2.3</option>
        <option value="ltx-2.5">ltx-2.5</option>
        <option value="wan2.2">wan2.2</option>
        <option value="bernini">bernini</option>
        <option value="minimax-h3">minimax-h3</option>
        <option value="z-image">z-image</option>
        <option value="flux">flux (FLUX.1-dev / Schnell)</option>
        <option value="flux2">flux2</option>
        <option value="flux3">flux3</option>
        <option value="qwen">qwen</option>
      </select>
      <select id="c-type-${containerEl.id}">
        <option value="Unfiltered Video + Audio">Unfiltered Video + Audio</option>
        <option value="Unfiltered Video">Unfiltered Video</option>
        <option value="Unfiltered Model">Unfiltered Image Model</option>
        <option value="LoRA">LoRA</option>
        <option value="Text Encoder">Text Encoder</option>
      </select>
      <button class="btn btn-sm btn-cobalt" id="c-save-${containerEl.id}">Save to models.json</button>
    </div>
  `;
  containerEl.querySelector(`#c-save-${containerEl.id}`).onclick = async () => {
    const repo_id = containerEl.querySelector(`#c-repo-${containerEl.id}`).value.trim();
    const filename = containerEl.querySelector(`#c-file-${containerEl.id}`).value.trim() || null;
    const family = containerEl.querySelector(`#c-family-${containerEl.id}`).value;
    const entry_type = containerEl.querySelector(`#c-type-${containerEl.id}`).value;
    try {
      const data = await api('/api/models/custom', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_id, filename, family, entry_type }),
      });
      state.models = data.models || [];
      populateSelectors();
      renderModelsGrid();
      containerEl.classList.add('hidden');
    } catch (err) {
      alert(err.message);
    }
  };
}

function setupDropzone(dropEl, fileInputEl, onUploaded) {
  dropEl.addEventListener('click', () => fileInputEl.click());
  dropEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      fileInputEl.click();
    }
  });
  dropEl.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropEl.style.borderColor = 'var(--cobalt)';
  });
  dropEl.addEventListener('dragleave', () => {
    dropEl.style.borderColor = '';
  });
  const handleFile = async (file) => {
    if (!file) return;
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await api('/api/upload', { method: 'POST', body: fd });
      onUploaded(res);
    } catch (err) {
      alert(err.message);
    } finally {
      fileInputEl.value = '';
    }
  };
  dropEl.addEventListener('drop', (e) => {
    e.preventDefault();
    dropEl.style.borderColor = '';
    if (e.dataTransfer?.files?.[0]) handleFile(e.dataTransfer.files[0]);
  });
  fileInputEl.addEventListener('change', () => {
    if (fileInputEl.files?.[0]) handleFile(fileInputEl.files[0]);
  });
}

function switchTab(name) {
  state.activeTab = name;
  document.querySelectorAll('.tab-btn').forEach((b) => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab-panel').forEach((p) => p.classList.toggle('active', p.id === `tab-${name}`));
  if (name === 'gallery') renderGallery();
}

/* ---------- PHOTO ENHANCE 10,000X WORKSPACE ---------- */
function renderEnhanceSeedvr2Banner() {
  const banner = $('enhance-seedvr2-banner');
  if (!banner) return;
  const seedvr2 = modelById('AbstractFramework/seedvr2-3b-8bit');
  const cached = !!seedvr2?.downloaded;
  if (cached) {
    banner.className = 'enhance-seedvr2-banner ready';
    banner.innerHTML = `
      <span>🚀 <strong>SeedVR2 3B</strong> cached (${_escHtml(seedvr2.disk_size_human || 'ready')}) · Active inside 10,000× Ultra &amp; SeedVR2</span>
    `;
    return;
  }
  if (state.enhanceMode === 'seedvr2' || state.enhanceMode === 'ultra') {
    banner.className = 'enhance-seedvr2-banner';
    const note = state.enhanceMode === 'seedvr2'
      ? 'SeedVR2 3B (~9 GB) required for standalone SeedVR2 mode.'
      : 'Using cached Z-Image Turbo MLX now. Optional SeedVR2 3B (~9 GB):';
    banner.innerHTML = `
      <span>${note}</span>
      <button type="button" class="btn btn-sm btn-cobalt" onclick="triggerDownload('AbstractFramework/seedvr2-3b-8bit')">Download SeedVR2 3B</button>
    `;
  } else {
    banner.className = 'enhance-seedvr2-banner hidden';
    banner.innerHTML = '';
  }
}

function syncEnhanceModeUI() {
  const engineNotes = {
    ultra: 'Local Vision LLM + MLX + LAB',
    neural: 'Vision + Z-Image Turbo',
    seedvr2: 'SeedVR2 3B Super-Res',
    optical: 'Instant OpenCV LAB (1–3s)',
  };
  if ($('enhance-engine-note')) {
    $('enhance-engine-note').textContent = engineNotes[state.enhanceMode] || 'Local MLX';
  }
  $('enh-ai-wrap')?.classList.toggle('hidden', state.enhanceMode === 'optical' || state.enhanceMode === 'seedvr2');
  renderEnhanceSeedvr2Banner();
}

function updateEnhanceScaleNote() {
  const noteEl = $('enhance-scale-note');
  if (!noteEl) return;
  const sw = Number(state.enhanceSourceWidth) || 0;
  const sh = Number(state.enhanceSourceHeight) || 0;
  if (!sw || !sh) {
    noteEl.textContent = '';
    return;
  }
  const scale = Number(state.enhanceScale) || 2;
  let tw = Math.max(32, sw * scale);
  let th = Math.max(32, sh * scale);
  const longEdge = Math.max(tw, th);
  const capped = longEdge > 4096;
  if (capped) {
    const ratio = 4096 / longEdge;
    tw = Math.max(32, Math.round(tw * ratio));
    th = Math.max(32, Math.round(th * ratio));
  }
  noteEl.textContent = capped ? `→ ${tw}×${th} (4K cap)` : `→ ${tw}×${th}`;
}

function setEnhanceSource(path, url, name = 'photo.png', meta = '', w = 0, h = 0) {
  state.enhanceSourcePath = path || '';
  state.enhanceSourceUrl = url || '';
  state.enhanceSourceName = name || (path ? path.split('/').pop() : 'photo.png');
  state.enhanceSourceMeta = meta || '';
  state.enhanceSourceWidth = Number(w) || 0;
  state.enhanceSourceHeight = Number(h) || 0;
  state.enhanceResultItem = null;
  setEnhanceNotice('');

  const card = $('enhance-source-card');
  const drop = $('enhance-dropzone');
  const diagBox = $('enhance-diagnosis-box');
  if (diagBox) {
    diagBox.classList.add('hidden');
    diagBox.innerHTML = '';
  }

  if (state.enhanceSourceUrl) {
    card?.classList.remove('hidden');
    if ($('enhance-source-thumb')) $('enhance-source-thumb').src = thumbUrl(state.enhanceSourceUrl, 240);
    if ($('enhance-source-name')) $('enhance-source-name').textContent = state.enhanceSourceName;
    if ($('enhance-source-meta')) $('enhance-source-meta').textContent = state.enhanceSourceMeta || 'Loaded from studio';
  } else {
    card?.classList.add('hidden');
  }
  drop?.classList.remove('hidden');
  updateEnhanceScaleNote();
  renderEnhanceStage();
}

function clearEnhanceSource() {
  state.enhanceSourcePath = '';
  state.enhanceSourceUrl = '';
  state.enhanceSourceName = '';
  state.enhanceSourceMeta = '';
  state.enhanceSourceWidth = 0;
  state.enhanceSourceHeight = 0;
  state.enhanceResultItem = null;
  setEnhanceNotice('');
  $('enhance-source-card')?.classList.add('hidden');
  $('enhance-dropzone')?.classList.remove('hidden');
  $('enhance-diagnosis-box')?.classList.add('hidden');
  updateEnhanceScaleNote();
  renderEnhanceStage();
}

function attachCompareSliderDrag(wrapEl) {
  if (!wrapEl) return;
  let dragging = false;
  const setFromEvent = (e) => {
    const r = wrapEl.getBoundingClientRect();
    if (!r.width) return;
    const pct = Math.max(2, Math.min(98, ((e.clientX - r.left) / r.width) * 100));
    state.enhanceSplitPct = Math.round(pct * 10) / 10;
    wrapEl.style.setProperty('--split', `${state.enhanceSplitPct}%`);
  };
  wrapEl.addEventListener('pointerdown', (e) => {
    dragging = true;
    wrapEl.setPointerCapture?.(e.pointerId);
    setFromEvent(e);
  });
  wrapEl.addEventListener('pointermove', (e) => {
    if (dragging) setFromEvent(e);
  });
  const stop = (e) => {
    if (!dragging) return;
    dragging = false;
    wrapEl.releasePointerCapture?.(e.pointerId);
  };
  wrapEl.addEventListener('pointerup', stop);
  wrapEl.addEventListener('pointercancel', stop);
}

function renderEnhanceResult(item) {
  if (!item) return;
  state.enhanceResultItem = item;
  setEnhanceNotice('');
  if (item.source_image) state.enhanceSourcePath = item.source_image;
  if (item.source_url) {
    state.enhanceSourceUrl = item.source_url;
    state.enhanceSourceName = (item.source_image || '').split('/').pop() || 'Source photo';
    state.enhanceSourceWidth = Number(item.source_width) || 0;
    state.enhanceSourceHeight = Number(item.source_height) || 0;
    state.enhanceSourceMeta = item.source_width && item.source_height
      ? `${item.source_width}×${item.source_height}`
      : 'Source photo';
    $('enhance-source-card')?.classList.remove('hidden');
    $('enhance-dropzone')?.classList.remove('hidden');
    if ($('enhance-source-thumb')) $('enhance-source-thumb').src = thumbUrl(state.enhanceSourceUrl, 240);
    if ($('enhance-source-name')) $('enhance-source-name').textContent = state.enhanceSourceName;
    if ($('enhance-source-meta')) $('enhance-source-meta').textContent = state.enhanceSourceMeta;
  }
  updateEnhanceScaleNote();
  renderEnhanceStage();
  renderEnhanceFilmstrip();
}

function renderEnhanceStage() {
  const frame = $('enhance-stage-frame');
  const metricsBar = $('enhance-metrics-bar');
  const metricsText = $('enhance-metrics-text');
  const fullBtn = $('enhance-fullscreen-btn');
  const dlBtn = $('enhance-download-btn');
  if (!frame) return;

  const item = state.enhanceResultItem;
  const rawBefore = item?.source_url || state.enhanceSourceUrl;
  const srcLong = Math.max(item?.source_width || state.enhanceSourceWidth || 0, item?.source_height || state.enhanceSourceHeight || 0);
  const beforeUrl = rawBefore && rawBefore.startsWith('/outputs/') && srcLong > 1600
    ? thumbUrl(rawBefore, 1600)
    : rawBefore;
  const afterUrl = item ? stageImgUrl(item) : '';

  if (dlBtn) {
    if (item?.output_url) {
      dlBtn.href = item.output_url;
      dlBtn.setAttribute('download', (item.output_path || 'enhanced.png').split('/').pop());
      dlBtn.classList.remove('hidden');
    } else {
      dlBtn.classList.add('hidden');
    }
  }
  fullBtn?.classList.toggle('hidden', !item?.output_url);

  if (!beforeUrl && !afterUrl) {
    metricsBar?.classList.add('hidden');
    frame.innerHTML = `<div class="stage-placeholder">Drop any photo on the left or click a <strong>Recent Photo</strong> below to enhance it <strong>10,000×</strong> with live Before / After comparison.</div>`;
    return;
  }

  if (!item || !afterUrl) {
    metricsBar?.classList.add('hidden');
    frame.innerHTML = `<img class="enhance-stage-single" src="${beforeUrl}" alt="Source photo ready to enhance" />`;
    return;
  }

  const view = beforeUrl ? state.enhanceCompareView : 'after';
  if (view === 'before') {
    frame.innerHTML = `<img class="enhance-stage-single" src="${beforeUrl}" alt="Before photo" />`;
  } else if (view === 'after') {
    frame.innerHTML = `<img class="enhance-stage-single" src="${afterUrl}" alt="Enhanced photo" />`;
  } else if (view === 'side') {
    frame.innerHTML = `
      <div class="compare-side-by-side">
        <div class="compare-pane">
          <span class="compare-badge left">BEFORE · ${item.source_width || '?'}×${item.source_height || '?'}</span>
          <img src="${beforeUrl}" alt="Before photo" />
        </div>
        <div class="compare-pane">
          <span class="compare-badge right">AFTER · ${item.width}×${item.height}</span>
          <img src="${afterUrl}" alt="Enhanced photo" />
        </div>
      </div>
    `;
  } else {
    frame.innerHTML = `
      <div class="compare-wrap" id="enhance-compare-wrap" style="--split:${state.enhanceSplitPct}%">
        <img class="compare-after-img" src="${afterUrl}" alt="After enhancement" />
        <div class="compare-before-layer">
          <img src="${beforeUrl}" alt="Before enhancement" />
        </div>
        <div class="compare-divider"></div>
        <div class="compare-handle" aria-label="Drag to compare before and after">◀ ▶</div>
        <span class="compare-badge left">BEFORE</span>
        <span class="compare-badge right">AFTER · 10,000×</span>
      </div>
    `;
    attachCompareSliderDrag($('enhance-compare-wrap'));
  }

  if (metricsBar && metricsText) {
    const srcDims = item.source_width && item.source_height ? `${item.source_width}×${item.source_height}` : 'Original';
    const outDims = `${item.width}×${item.height}`;
    const sz = formatSizeMb(item);
    const gain = typeof item.sharpness_gain_pct === 'number'
      ? ` · Sharpness ${item.sharpness_gain_pct >= 0 ? '+' : ''}${item.sharpness_gain_pct}%`
      : '';
    const rTime = item.render_time_sec ? ` · ${item.render_time_sec.toFixed(1)}s` : '';
    metricsText.textContent = `${srcDims} → ${outDims}${sz ? ` (${sz})` : ''}${gain}${rTime} · ${item.model}`;
    metricsBar.classList.remove('hidden');
  }
}

function renderEnhanceFilmstrip() {
  const strip = $('enhance-filmstrip');
  if (!strip) return;
  if (state.viewMode !== 'enhance') return;
  const photos = state.history.filter((x) => x.media_type === 'image').slice(0, 14);
  if (!photos.length) {
    strip.classList.add('hidden');
    strip.innerHTML = '';
    return;
  }
  strip.classList.remove('hidden');
  strip.innerHTML = `<span class="filmstrip-label">Recent Photos</span>` + photos.map((item) => {
    const isActive = state.enhanceResultItem?.id === item.id || (!state.enhanceResultItem && state.enhanceSourcePath === item.output_path);
    const shortTitle = (item.prompt || 'Photo').replace(/^["']/, '').slice(0, 18);
    const sz = formatSizeMb(item);
    const tag = item.mode === 'enhance' ? '✦ ' : '';
    return `
      <div class="thumb-btn ${isActive ? 'active' : ''}" role="button" tabindex="0" onclick="selectEnhanceHistory('${item.id}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();selectEnhanceHistory('${item.id}');}">
        <img src="${thumbUrl(item.output_url, 240)}" loading="lazy" decoding="async" alt="Photo" />
        <div class="thumb-meta">
          <strong>${tag}${_escHtml(shortTitle)}…</strong>
          <span>${item.width}×${item.height}${sz ? ` · ${sz}` : ''}</span>
        </div>
        <button type="button" class="thumb-delete-btn" title="Delete from disk" aria-label="Delete photo" onclick="deleteHistoryItem('${item.id}', event)">×</button>
      </div>
    `;
  }).join('');
}

window.selectEnhanceHistory = (id) => {
  const item = state.history.find((x) => x.id === id);
  if (!item || item.media_type !== 'image') return;
  if (item.mode === 'enhance' && item.source_url) {
    renderEnhanceResult(item);
    return;
  }
  const sz = formatSizeMb(item);
  setEnhanceSource(
    item.output_path,
    item.output_url,
    (item.output_path || '').split('/').pop() || 'studio_photo.png',
    `${item.width}×${item.height}${sz ? ` · ${sz}` : ''}`,
    item.width,
    item.height,
  );
  renderEnhanceFilmstrip();
};

function sendImageToEnhance(item) {
  if (!item || item.media_type !== 'image') return;
  setViewMode('enhance');
  if (item.mode === 'enhance' && item.source_url) {
    renderEnhanceResult(item);
    return;
  }
  const sz = formatSizeMb(item);
  setEnhanceSource(
    item.output_path,
    item.output_url,
    (item.output_path || '').split('/').pop() || 'studio_photo.png',
    `${item.width}×${item.height}${sz ? ` · ${sz}` : ''}`,
    item.width,
    item.height,
  );
  renderEnhanceFilmstrip();
}

function initEvents() {
  $('view-mode-simple').addEventListener('click', () => setViewMode('simple'));
  $('view-mode-advanced').addEventListener('click', () => setViewMode('advanced'));
  $('view-mode-enhance')?.addEventListener('click', () => setViewMode('enhance'));

  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });

  $('offline-lock-pill').addEventListener('click', async () => {
    const next = !(state.status?.config?.offline_lock ?? true);
    await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ offline_lock: next }),
    });
    await refreshStatus();
  });

  $('auto-offload-pill').addEventListener('click', async () => {
    const next = !(state.status?.config?.auto_offload_omlx ?? true);
    await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ auto_offload_omlx: next }),
    });
    await refreshStatus();
  });

  $('quant-switch').addEventListener('change', async (e) => {
    const q = e.target.value;
    await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ltx_default_quant: q }),
    });
    $('vid-base-select').value = q === 'q4' ? 'dgrauet/ltx-2.3-mlx-q4' : 'dgrauet/ltx-2.3-mlx-q8';
    refreshVideoSelectionMeta();
    await refreshStatus();
  });

  $('panic-kill-btn').addEventListener('click', async () => {
    const res = await api('/api/jobs/kill', { method: 'POST' });
    appendLog(`Panic Flush executed. Killed=${res.killed}, RAM now ${res.ram_after_gb} GB used (${res.available_gb} GB free).`);
    setSimpleProgress(false);
    setEnhanceNotice('');
    await refreshStatus();
  });

  $('topbar-stop-btn')?.addEventListener('click', async () => {
    const res = await api('/api/jobs/kill', { method: 'POST' });
    appendLog(`Job stopped from topbar. Killed=${res.killed}, RAM now ${res.ram_after_gb} GB used.`);
    setSimpleProgress(false);
    setEnhanceNotice('');
    await refreshStatus();
  });

  // Simple view events & 4-edge docking
  document.querySelectorAll('#dock-snap-group .snap-btn').forEach((btn) => {
    btn.addEventListener('click', () => setDockPos(btn.dataset.pos));
  });

  const dockHandle = $('dock-drag-handle');
  const dropGuide = $('drop-guide');
  const simpleWs = $('simple-workspace');
  if (dockHandle && dropGuide && simpleWs) {
    let draggingDock = false;
    let hoveredZone = null;
    const cancelDrag = () => {
      if (!draggingDock) return;
      draggingDock = false;
      hoveredZone = null;
      dropGuide.classList.remove('active');
      dropGuide.querySelectorAll('.drop-zone-box').forEach((z) => z.classList.remove('hot'));
    };
    dockHandle.addEventListener('pointerdown', (e) => {
      draggingDock = true;
      hoveredZone = state.dockPos;
      dropGuide.classList.add('active');
      dropGuide.querySelectorAll('.drop-zone-box').forEach((z) => {
        z.classList.toggle('hot', z.dataset.zone === hoveredZone);
      });
      e.preventDefault();
    });
    window.addEventListener('pointermove', (e) => {
      if (!draggingDock) return;
      const r = simpleWs.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const nx = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
      const ny = Math.max(0, Math.min(1, (e.clientY - r.top) / r.height));
      const dists = { left: nx, right: 1 - nx, top: ny, bottom: 1 - ny };
      hoveredZone = Object.entries(dists).sort((a, b) => a[1] - b[1])[0][0];
      dropGuide.querySelectorAll('.drop-zone-box').forEach((z) => {
        z.classList.toggle('hot', z.dataset.zone === hoveredZone);
      });
    });
    window.addEventListener('pointerup', () => {
      if (!draggingDock) return;
      const targetZone = hoveredZone;
      cancelDrag();
      if (targetZone) setDockPos(targetZone);
    });
    window.addEventListener('pointercancel', cancelDrag);
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && draggingDock) cancelDrag();
    });
  }

  document.querySelectorAll('#simple-media-group .chip-opt').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.media === state.simpleMedia);
    btn.addEventListener('click', () => {
      document.querySelectorAll('#simple-media-group .chip-opt').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.simpleMedia = btn.dataset.media;
      localStorage.setItem('studio_simple_media', state.simpleMedia);
      populateSimpleModels();
      populateSimplePresets();
    });
  });

  document.querySelectorAll('#simple-style-group .chip-opt').forEach((btn) => {
    const isActive = btn.dataset.style === state.simpleStyle;
    btn.classList.toggle('active', isActive && state.simpleStyle !== 'unfiltered');
    btn.classList.toggle('active-unfiltered', isActive && state.simpleStyle === 'unfiltered');
    btn.addEventListener('click', () => {
      document.querySelectorAll('#simple-style-group .chip-opt').forEach((b) => b.classList.remove('active', 'active-unfiltered'));
      state.simpleStyle = btn.dataset.style;
      btn.classList.add(state.simpleStyle === 'unfiltered' ? 'active-unfiltered' : 'active');
      populateSimpleModels();
    });
  });

  document.querySelectorAll('#simple-quality-group .chip-opt').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#simple-quality-group .chip-opt').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.simpleDraft = btn.dataset.quality === 'draft';
      updateSimpleRoutingSummary();
    });
  });

  const syncSimpleLengthUI = () => {
    const secs = Math.min(15, Math.max(1, Math.round((state.simpleFrames - 1) / 24)));
    state.simpleFrames = secs * 24 + 1;
    const slider = $('simple-length-slider');
    if (slider) slider.value = String(secs);
    const valEl = $('simple-length-val');
    if (valEl) {
      valEl.textContent = secs > 8
        ? `${secs}s (${state.simpleFrames}f · heavy)`
        : `${secs}s (${state.simpleFrames}f)`;
    }
  };
  syncSimpleLengthUI();
  $('simple-length-slider')?.addEventListener('input', (e) => {
    const secs = Math.min(15, Math.max(1, Number(e.target.value) || 2));
    state.simpleFrames = secs * 24 + 1;
    localStorage.setItem('studio_simple_frames', String(state.simpleFrames));
    syncSimpleLengthUI();
    updateSimpleRoutingSummary();
  });

  $('simple-enhance-chip').addEventListener('click', () => {
    state.simpleEnhance = !state.simpleEnhance;
    $('simple-enhance-chip').classList.toggle('on', state.simpleEnhance);
    $('simple-enhance-chip').textContent = `✨ LLM Enhance: ${state.simpleEnhance ? 'ON' : 'OFF'}`;
  });

  $('simple-model-select').addEventListener('change', updateSimpleRoutingSummary);

  $('simple-download-rec-btn').addEventListener('click', () => {
    if (state.simpleRecDownloadId) window.triggerDownload(state.simpleRecDownloadId);
  });

  $('simple-attach-btn').addEventListener('click', () => $('simple-frame-file').click());
  $('simple-frame-file').addEventListener('change', async () => {
    const f = $('simple-frame-file').files?.[0];
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    const res = await api('/api/upload', { method: 'POST', body: fd });
    setSimpleKeyframe(res.path, res.url);
  });

  $('simple-clear-frame-btn').addEventListener('click', () => {
    state.simpleFramePath = '';
    state.simpleFrameUrl = '';
    updateSimpleRoutingSummary();
  });

  $('simple-stop-btn').addEventListener('click', async () => {
    await api('/api/jobs/kill', { method: 'POST' });
    setSimpleProgress(false);
    await refreshStatus();
  });

  $('simple-upgrade-btn').addEventListener('click', () => {
    if (state.simpleHeroItem) window.promoteItem(state.simpleHeroItem.id);
  });

  $('simple-enhance-photo-btn')?.addEventListener('click', () => {
    if (state.simpleHeroItem) sendImageToEnhance(state.simpleHeroItem);
  });

  $('simple-edit-btn')?.addEventListener('click', () => {
    const item = state.simpleHeroItem;
    if (!item || item.media_type !== 'image') return;
    state.simpleMedia = 'image';
    localStorage.setItem('studio_simple_media', 'image');
    document.querySelectorAll('#simple-media-group .chip-opt').forEach((b) =>
      b.classList.toggle('active', b.dataset.media === 'image')
    );
    state.simpleFramePath = item.output_path;
    state.simpleFrameUrl = item.output_url;
    populateSimpleModels();
    populateSimplePresets();
    if (item.prompt) $('simple-prompt').value = item.prompt;
    $('simple-prompt').focus();
  });

  $('simple-qa-btn').addEventListener('click', () => {
    if (state.simpleHeroItem) {
      runQwenInspection(state.simpleHeroItem.output_path, state.simpleHeroItem.prompt, $('simple-qa-card'), $('simple-prompt'));
    }
  });

  $('simple-animate-btn').addEventListener('click', async () => {
    if (!state.simpleHeroItem) return;
    setSimpleKeyframe(state.simpleHeroItem.output_path, state.simpleHeroItem.output_url);
    $('simple-animate-btn').disabled = true;
    setSimpleProgress(true, 'Analyzing keyframe with local vision LLM…', 25);
    try {
      const res = await api('/api/qwen/i2v-motion', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: state.simpleHeroItem.output_path,
          user_hint: $('simple-prompt').value.trim(),
          sync_audio: true,
        }),
      });
      if (res.motion_prompt) $('simple-prompt').value = res.motion_prompt;
    } finally {
      $('simple-animate-btn').disabled = false;
      setSimpleProgress(false);
    }
  });

  $('simple-create-btn').addEventListener('click', async () => {
    let prompt = $('simple-prompt').value.trim();
    if (!prompt) return alert('Enter a description first.');
    const modelId = $('simple-model-select').value;
    if (!modelId) return alert('No downloaded model available for this mode yet. Click Download Recommended or switch to Advanced.');
    const m = modelById(modelId);

    $('simple-create-btn').disabled = true;
    try {
      if (state.simpleEnhance && state.status?.omlx?.online) {
        setSimpleProgress(true, 'Enhancing prompt with local LLM…', 15);
        const mt = state.simpleMedia === 'image' ? 'image' : (state.simpleFramePath ? 'i2v' : 'video');
        const enh = await api('/api/enhance', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            raw_prompt: prompt,
            media_type: mt,
            sync_audio: !!m?.supports_audio,
            preset_id: $('simple-preset-select').value || 'auto',
          }),
        });
        if (enh.enhanced_prompt && !enh.fallback) {
          if (state.undoSimplePrompt === null) state.undoSimplePrompt = prompt;
          prompt = enh.enhanced_prompt;
          $('simple-prompt').value = prompt;
          $('simple-undo-btn').classList.remove('hidden');
        }
      }

      if (state.simpleMedia === 'image') {
        const { job_id } = await api('/api/generate/image', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            prompt,
            model: modelId,
            draft_preview: state.simpleDraft,
            input_image: state.simpleFramePath,
          }),
        });
        attachJobStream(job_id);
      } else {
        const { job_id } = await api('/api/generate/video', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            prompt,
            model: modelId,
            frames: state.simpleFrames,
            sync_audio: !!m?.supports_audio,
            draft_preview: state.simpleDraft,
            image_path: state.simpleFramePath,
          }),
        });
        attachJobStream(job_id);
      }
    } catch (err) {
      const hasActive = isJobActive() || /another job is currently active/i.test(err.message);
      if (!hasActive) setSimpleProgress(false);
      alert(err.message);
    } finally {
      $('simple-create-btn').disabled = false;
    }
  });

  // Advanced view events
  $('img-base-select').addEventListener('change', refreshImageSelectionMeta);
  $('img-unfiltered-select').addEventListener('change', refreshImageSelectionMeta);
  $('img-lora-select').addEventListener('change', refreshImageSelectionMeta);
  $('img-lora-scale').addEventListener('input', (e) => {
    $('img-lora-scale-val').textContent = Number(e.target.value).toFixed(2);
  });

  $('vid-base-select').addEventListener('change', refreshVideoSelectionMeta);
  $('vid-unfiltered-select').addEventListener('change', refreshVideoSelectionMeta);
  $('vid-lora-select').addEventListener('change', refreshVideoSelectionMeta);
  $('vid-lora-scale').addEventListener('input', (e) => {
    $('vid-lora-scale-val').textContent = Number(e.target.value).toFixed(2);
  });

  document.querySelectorAll('#img-mode-toggle .toggle-opt').forEach((b) => {
    b.addEventListener('click', () => {
      document.querySelectorAll('#img-mode-toggle .toggle-opt').forEach((x) => x.classList.remove('active'));
      b.classList.add('active');
      state.imgDraft = b.dataset.draft === 'true';
    });
  });

  document.querySelectorAll('#vid-mode-toggle .toggle-opt').forEach((b) => {
    b.addEventListener('click', () => {
      document.querySelectorAll('#vid-mode-toggle .toggle-opt').forEach((x) => x.classList.remove('active'));
      b.classList.add('active');
      state.vidDraft = b.dataset.draft === 'true';
    });
  });

  for (const [btnId, drawerId] of [
    ['toggle-custom-img', 'custom-drawer-img'],
    ['toggle-custom-vid', 'custom-drawer-vid'],
    ['toggle-custom-mgr', 'custom-drawer-mgr'],
  ]) {
    $(btnId).addEventListener('click', () => {
      const d = $(drawerId);
      if (d.classList.contains('hidden')) {
        renderCustomDrawer(d);
        d.classList.remove('hidden');
      } else {
        d.classList.add('hidden');
      }
    });
  }

  document.querySelectorAll('.preset-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.preset-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.scanPreset = btn.dataset.preset;
      $('hf-scan-query').value = '';
      runHfDiscovery(state.scanPreset, '');
    });
  });

  $('hf-scan-btn').addEventListener('click', () => {
    runHfDiscovery(state.scanPreset, $('hf-scan-query').value.trim());
  });

  $('simple-rewrite-btn').addEventListener('click', () => runPresetRewrite('simple'));
  $('simple-undo-btn').addEventListener('click', () => undoPromptRewrite('simple'));

  $('img-enhance-btn').addEventListener('click', () => runPresetRewrite('img'));
  $('img-undo-btn').addEventListener('click', () => undoPromptRewrite('img'));

  $('vid-enhance-btn').addEventListener('click', () => runPresetRewrite('vid'));
  $('vid-undo-btn').addEventListener('click', () => undoPromptRewrite('vid'));

  $('vid-qwen-motion-btn').addEventListener('click', async () => {
    if (!state.vidI2VPath) return;
    $('vid-qwen-motion-btn').disabled = true;
    try {
      const res = await api('/api/qwen/i2v-motion', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: state.vidI2VPath,
          user_hint: $('vid-prompt').value.trim(),
          sync_audio: $('vid-sync-audio').checked,
        }),
      });
      $('vid-prompt').value = res.motion_prompt || $('vid-prompt').value;
      appendLog(`Local vision LLM generated I2V motion prompt (${res.model_id || 'fallback'})`);
    } finally {
      $('vid-qwen-motion-btn').disabled = false;
    }
  });

  setupDropzone($('img-i2i-drop'), $('img-i2i-file'), (res) => {
    state.imgI2IPath = res.path;
    $('img-i2i-drop').classList.add('has-image');
    $('img-i2i-drop').innerHTML = `<img src="${res.url}" alt="Reference" /><div class="mono" style="font-size:11px;">${res.filename}</div>`;
    $('img-i2i-clear').classList.remove('hidden');
  });

  $('img-i2i-clear').addEventListener('click', () => {
    state.imgI2IPath = '';
    $('img-i2i-drop').classList.remove('has-image');
    $('img-i2i-drop').textContent = 'Drop image here or click to attach (optional I2I)';
    $('img-i2i-clear').classList.add('hidden');
  });

  setupDropzone($('vid-i2v-drop'), $('vid-i2i-file'), (res) => {
    setVideoKeyframe(res.path, res.url);
  });

  $('vid-i2v-clear').addEventListener('click', () => {
    state.vidI2VPath = '';
    state.vidI2VUrl = '';
    $('vid-i2v-drop').classList.remove('has-image');
    $('vid-i2v-drop').textContent = 'Drop start keyframe image for I2V, click to upload, or use "Send to I2V" from Image Studio';
    $('vid-i2v-controls').classList.add('hidden');
  });

  $('img-generate-btn').addEventListener('click', async () => {
    const prompt = $('img-prompt').value.trim();
    if (!prompt) return alert('Enter a prompt first.');
    const activeModel = activeImageModelEntry()?.id || $('img-base-select').value;
    try {
      const { job_id } = await api('/api/generate/image', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          model: activeModel,
          lora: $('img-lora-select').value,
          lora_scale: Number($('img-lora-scale').value),
          draft_preview: state.imgDraft,
          steps: Number($('img-steps').value),
          seed: Number($('img-seed').value),
          input_image: state.imgI2IPath,
        }),
      });
      attachJobStream(job_id, renderImageResult);
    } catch (err) {
      alert(err.message);
    }
  });

  $('vid-generate-btn').addEventListener('click', async () => {
    const prompt = $('vid-prompt').value.trim();
    if (!prompt) return alert('Enter a video or motion prompt first.');
    const activeModel = activeVideoModelEntry()?.id || $('vid-base-select').value;
    try {
      const { job_id } = await api('/api/generate/video', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          model: activeModel,
          lora: $('vid-lora-select').value,
          lora_scale: Number($('vid-lora-scale').value),
          sync_audio: $('vid-sync-audio').checked,
          draft_preview: state.vidDraft,
          frames: Number($('vid-frames').value),
          strength: Number($('vid-strength').value),
          seed: Number($('vid-seed').value),
          image_path: state.vidI2VPath,
        }),
      });
      attachJobStream(job_id, renderVideoResult);
    } catch (err) {
      alert(err.message);
    }
  });

  $('img-promote-btn').addEventListener('click', () => {
    if (state.lastImgItem) window.promoteItem(state.lastImgItem.id);
  });

  $('img-edit-btn')?.addEventListener('click', () => {
    const item = state.lastImgItem;
    if (!item) return;
    state.imgI2IPath = item.output_path;
    const fname = (item.output_path || '').split('/').pop() || 'Reference image';
    $('img-i2i-drop').classList.add('has-image');
    $('img-i2i-drop').innerHTML = `<img src="${item.output_url}" alt="Reference" /><div class="mono" style="font-size:11px;">${fname}</div>`;
    $('img-i2i-clear').classList.remove('hidden');
    if (item.prompt) $('img-prompt').value = item.prompt;
    $('img-prompt').focus();
  });
  $('vid-promote-btn').addEventListener('click', () => {
    if (state.lastVidItem) window.promoteItem(state.lastVidItem.id);
  });
  $('img-send-i2v-btn').addEventListener('click', () => {
    if (state.lastImgItem) {
      setVideoKeyframe(state.lastImgItem.output_path, state.lastImgItem.output_url);
      switchTab('video');
    }
  });
  $('img-inspect-btn').addEventListener('click', () => {
    if (state.lastImgItem) runQwenInspection(state.lastImgItem.output_path, state.lastImgItem.prompt, $('img-qwen-box'), $('img-prompt'));
  });
  $('vid-inspect-btn').addEventListener('click', () => {
    if (state.lastVidItem) runQwenInspection(state.lastVidItem.output_path, state.lastVidItem.prompt, $('vid-qwen-box'), $('vid-prompt'));
  });

  $('model-filter-cat').addEventListener('change', renderModelsGrid);
  $('refresh-models-btn').addEventListener('click', refreshModels);
  $('refresh-gallery-btn').addEventListener('click', refreshHistory);

  // Lightbox controls
  $('lb-close').addEventListener('click', closeLightbox);
  $('media-lightbox').addEventListener('click', (e) => {
    if (e.target === $('media-lightbox')) closeLightbox();
  });
  $('lb-prev').addEventListener('click', () => stepLightbox(-1));
  $('lb-next').addEventListener('click', () => stepLightbox(1));
  $('lb-zoom-fit').addEventListener('click', () => {
    state.lbZoomMode = 'fit';
    renderLightboxMedia();
  });
  $('lb-zoom-100').addEventListener('click', () => {
    state.lbZoomMode = 'zoom';
    state.lbScale = 1.0;
    renderLightboxMedia();
  });
  $('lb-zoom-in').addEventListener('click', () => {
    state.lbZoomMode = 'zoom';
    state.lbScale = Math.min(3.0, +(state.lbScale + 0.25).toFixed(2));
    renderLightboxMedia();
  });
  $('lb-zoom-out').addEventListener('click', () => {
    state.lbZoomMode = 'zoom';
    state.lbScale = Math.max(0.5, +(state.lbScale - 0.25).toFixed(2));
    renderLightboxMedia();
  });
  $('lb-upgrade').addEventListener('click', () => {
    const id = state.lbItem?.id;
    closeLightbox();
    if (id) window.promoteItem(id);
  });
  $('lb-enhance')?.addEventListener('click', () => {
    const item = state.lbItem;
    closeLightbox();
    if (item) sendImageToEnhance(item);
  });
  $('lb-animate').addEventListener('click', () => {
    const item = state.lbItem;
    closeLightbox();
    if (!item) return;
    if (state.viewMode === 'simple') {
      renderSimpleHero(item);
      $('simple-animate-btn').click();
    } else {
      window.sendHistoryToI2V(item.id);
    }
  });
  $('simple-hero-caption')?.addEventListener('click', () => {
    if (state.simpleHeroItem?.prompt) openPromptModal(state.simpleHeroItem);
  });

  // Full Prompt Pop-Out Modal controls
  $('prompt-modal-close')?.addEventListener('click', closePromptModal);
  $('prompt-modal')?.addEventListener('click', (e) => {
    if (e.target === $('prompt-modal')) closePromptModal();
  });
  $('prompt-modal-copy')?.addEventListener('click', async () => {
    const text = $('prompt-modal-text')?.textContent || '';
    if (!text) return;
    let copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      copied = document.execCommand('copy');
      ta.remove();
    }
    if (copied) {
      const btn = $('prompt-modal-copy');
      btn.textContent = '✓ Copied!';
      setTimeout(() => {
        if ($('prompt-modal-copy')) $('prompt-modal-copy').textContent = 'Copy Prompt';
      }, 1500);
    }
  });
  $('prompt-modal-use')?.addEventListener('click', () => {
    const item = state.promptModalItem;
    const text = $('prompt-modal-text')?.textContent || '';
    if (!text) return;
    closePromptModal();
    if (state.viewMode === 'simple') {
      $('simple-prompt').value = text;
      $('simple-prompt').focus();
    } else if (item?.media_type === 'video') {
      switchTab('video');
      $('vid-prompt').value = text;
      $('vid-prompt').focus();
    } else {
      switchTab('image');
      $('img-prompt').value = text;
      $('img-prompt').focus();
    }
  });

  // Photo Enhance 10,000x controls
  const applyUploadedEnhancePhoto = (res) => {
    const dims = res.width && res.height ? `${res.width}×${res.height}` : 'Uploaded photo';
    const sz = res.file_size_mb ? ` · ${res.file_size_mb} MB` : '';
    setEnhanceSource(res.path, res.url, res.filename, `${dims}${sz}`, Number(res.width) || 0, Number(res.height) || 0);
  };
  const uploadEnhanceFile = async (file) => {
    if (!file) return;
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await api('/api/upload', { method: 'POST', body: fd });
      applyUploadedEnhancePhoto(res);
    } catch (err) {
      alert(err.message);
    } finally {
      if ($('enhance-file-input')) $('enhance-file-input').value = '';
    }
  };
  setupDropzone($('enhance-dropzone'), $('enhance-file-input'), applyUploadedEnhancePhoto);

  $('enhance-upload-top-btn')?.addEventListener('click', () => $('enhance-file-input')?.click());
  $('enhance-source-change')?.addEventListener('click', () => $('enhance-file-input')?.click());
  $('enhance-thumb-btn')?.addEventListener('click', () => $('enhance-file-input')?.click());

  [$('enhance-source-card'), $('enhance-stage-frame')].forEach((zone) => {
    if (!zone) return;
    zone.addEventListener('dragover', (e) => {
      if (!e.dataTransfer?.types?.includes('Files')) return;
      e.preventDefault();
      zone.classList.add('drop-active');
    });
    zone.addEventListener('dragleave', (e) => {
      if (!zone.contains(e.relatedTarget)) zone.classList.remove('drop-active');
    });
    zone.addEventListener('drop', (e) => {
      if (!e.dataTransfer?.files?.length) return;
      e.preventDefault();
      zone.classList.remove('drop-active');
      const file = [...e.dataTransfer.files].find((f) => f.type.startsWith('image/')) || e.dataTransfer.files[0];
      if (file) uploadEnhanceFile(file);
    });
  });

  document.addEventListener('paste', (e) => {
    if (state.viewMode !== 'enhance') return;
    const items = [...(e.clipboardData?.items || [])];
    const imgItem = items.find((it) => it.type?.startsWith('image/'));
    if (!imgItem) return;
    const file = imgItem.getAsFile();
    if (file) {
      e.preventDefault();
      uploadEnhanceFile(file);
    }
  });

  $('enhance-source-clear')?.addEventListener('click', clearEnhanceSource);

  $('enhance-diagnose-btn')?.addEventListener('click', async () => {
    if (!state.enhanceSourcePath) return alert('Upload or select a photo first.');
    const btn = $('enhance-diagnose-btn');
    const box = $('enhance-diagnosis-box');
    btn.disabled = true;
    box.classList.remove('hidden');
    box.innerHTML = 'Inspecting photo with local vision LLM…';
    try {
      const res = await api('/api/qwen/diagnose-photo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: state.enhanceSourcePath,
          preset: $('enhance-preset-select')?.value || 'ultra_10000x',
        }),
      });
      box.innerHTML = `
        <div><strong>Local Vision LLM Diagnosis</strong>${res.model_id ? ` <span class="mono" style="font-size:11px;color:var(--muted);">(${_escHtml(res.model_id)})</span>` : ''}</div>
        <div style="margin-top:4px;">${_escHtml(res.diagnosis || '')}</div>
        ${res.recommended_preset ? `<div style="margin-top:4px;font-size:11.5px;color:var(--muted);">Recommended preset: <strong class="mono">${_escHtml(res.recommended_preset)}</strong></div>` : ''}
      `;
      if (res.enhancement_prompt && !$('enhance-prompt').value.trim()) {
        $('enhance-prompt').value = res.enhancement_prompt;
      }
      if (res.recommended_preset && $('enhance-preset-select')) {
        $('enhance-preset-select').value = res.recommended_preset;
        state.enhancePreset = res.recommended_preset;
      }
    } catch (err) {
      box.innerHTML = `Diagnosis failed: ${_escHtml(err.message)}`;
    } finally {
      btn.disabled = false;
    }
  });

  document.querySelectorAll('#enhance-mode-group .chip-opt').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.enhanceMode = btn.dataset.enhMode;
      document.querySelectorAll('#enhance-mode-group .chip-opt').forEach((b) =>
        b.classList.toggle('active', b === btn)
      );
      syncEnhanceModeUI();
    });
  });

  document.querySelectorAll('#enhance-scale-group .chip-opt').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.enhanceScale = Number(btn.dataset.enhScale) || 2;
      document.querySelectorAll('#enhance-scale-group .chip-opt').forEach((b) =>
        b.classList.toggle('active', b === btn)
      );
      updateEnhanceScaleNote();
    });
  });

  $('enhance-preset-select')?.addEventListener('change', (e) => {
    state.enhancePreset = e.target.value;
  });

  [
    ['enh-detail', 'enh-detail-val'],
    ['enh-denoise', 'enh-denoise-val'],
    ['enh-color', 'enh-color-val'],
    ['enh-ai-strength', 'enh-ai-strength-val'],
  ].forEach(([inId, lblId]) => {
    $(inId)?.addEventListener('input', (e) => {
      if ($(lblId)) $(lblId).textContent = `${e.target.value}%`;
    });
  });

  $('enhance-vision-chip')?.addEventListener('click', () => {
    state.enhanceVision = !state.enhanceVision;
    $('enhance-vision-chip').classList.toggle('on', state.enhanceVision);
    $('enhance-vision-chip').textContent = `✨ LLM Vision Auto-Prompt: ${state.enhanceVision ? 'ON' : 'OFF'}`;
  });

  document.querySelectorAll('#enhance-view-group .chip-opt').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.enhanceCompareView = btn.dataset.compare || 'split';
      document.querySelectorAll('#enhance-view-group .chip-opt').forEach((b) =>
        b.classList.toggle('active', b === btn)
      );
      renderEnhanceStage();
    });
  });

  $('enhance-stop-btn')?.addEventListener('click', async () => {
    await api('/api/jobs/kill', { method: 'POST' });
    setSimpleProgress(false);
    setEnhanceNotice('');
    await refreshStatus();
  });

  $('enhance-fullscreen-btn')?.addEventListener('click', () => {
    if (state.enhanceResultItem) openLightbox(state.enhanceResultItem);
  });

  $('enhance-specs-btn')?.addEventListener('click', () => {
    if (state.enhanceResultItem) openPromptModal(state.enhanceResultItem);
  });

  $('enhance-again-btn')?.addEventListener('click', () => {
    const item = state.enhanceResultItem;
    if (!item) return;
    const sz = formatSizeMb(item);
    setEnhanceSource(
      item.output_path,
      item.output_url,
      (item.output_path || '').split('/').pop() || 'enhanced.png',
      `${item.width}×${item.height}${sz ? ` · ${sz}` : ''}`,
      item.width,
      item.height,
    );
  });

  $('enhance-animate-btn')?.addEventListener('click', () => {
    const item = state.enhanceResultItem;
    if (!item) return;
    setViewMode('simple');
    renderSimpleHero(item);
    $('simple-animate-btn')?.click();
  });

  $('enhance-run-btn')?.addEventListener('click', async () => {
    if (!state.enhanceSourcePath) {
      setEnhanceNotice('Upload, drop, paste, or pick a Recent Photo first.');
      return;
    }
    setEnhanceNotice('');
    const btn = $('enhance-run-btn');
    btn.disabled = true;
    try {
      const { job_id } = await api('/api/enhance/photo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          input_image: state.enhanceSourcePath,
          mode: state.enhanceMode,
          scale: state.enhanceScale,
          preset: $('enhance-preset-select')?.value || 'ultra_10000x',
          detail_boost: (Number($('enh-detail')?.value ?? 75)) / 100,
          denoise_strength: (Number($('enh-denoise')?.value ?? 35)) / 100,
          color_boost: (Number($('enh-color')?.value ?? 65)) / 100,
          ai_strength: (Number($('enh-ai-strength')?.value ?? 28)) / 100,
          prompt: $('enhance-prompt')?.value.trim() || '',
          use_qwen_vision: state.enhanceVision,
        }),
      });
      attachJobStream(job_id, renderEnhanceResult);
    } catch (err) {
      const hasActive = isJobActive() || /another job is currently active/i.test(err.message);
      if (!hasActive) setSimpleProgress(false);
      setEnhanceNotice(err.message);
      await refreshStatus();
    } finally {
      syncActiveJobButtons();
    }
  });

  syncEnhanceModeUI();

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && state.promptModalItem) {
      closePromptModal();
      return;
    }
    if (!state.lbItem) return;
    if (e.key === 'Escape') closeLightbox();
    else if (e.key === 'ArrowLeft') stepLightbox(-1);
    else if (e.key === 'ArrowRight') stepLightbox(1);
    else if (e.key === '+' || e.key === '=') $('lb-zoom-in').click();
    else if (e.key === '-') $('lb-zoom-out').click();
    else if (e.key === '0') $('lb-zoom-fit').click();
  });
}

function initTopbarSizing() {
  const topbar = document.querySelector('.topbar');
  if (!topbar) return;
  const sync = () => {
    const h = Math.ceil(topbar.getBoundingClientRect().height);
    if (h > 0) document.documentElement.style.setProperty('--topbar-h', `${h}px`);
  };
  sync();
  if (typeof ResizeObserver !== 'undefined') {
    new ResizeObserver(sync).observe(topbar);
  }
  window.addEventListener('resize', sync);
}

(async function boot() {
  initTopbarSizing();
  setDockPos(state.dockPos);
  setViewMode(state.viewMode);
  initEvents();
  await Promise.all([refreshStatus(), refreshModels(), refreshPresets()]);
  await refreshHistory();
  setInterval(() => {
    if (!document.hidden) refreshStatus();
  }, 4000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) refreshStatus();
  });
})();
