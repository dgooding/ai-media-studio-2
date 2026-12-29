/* AI Media Studio — Sharp Architectural Controller */
(() => {
  'use strict';

  const LS = {
    get(k, fallback) {
      try {
        const v = localStorage.getItem(k);
        return v === null ? fallback : v;
      } catch { return fallback; }
    },
    set(k, v) {
      try { localStorage.setItem(k, String(v)); } catch {}
    }
  };

  const VALID_TABS = ['easy', 'image', 'video', 'scene', 'world', 'enhance', 'models', 'gallery'];
  const VALID_EASY = ['image', 'video', 'i2v'];

  const SCENE_PRESET_DEFAULTS = {
    arc: [
      { shot: 'WIDE', binding: 'replace', strength: 0.95, prompt: '', relay: 'Slow push-in establishing subject and environment', imagePath: '', imageUrl: '' },
      { shot: 'MEDIUM', binding: 'guide', strength: 0.75, prompt: '', relay: 'Smooth dolly arc following subject motion', imagePath: '', imageUrl: '' },
      { shot: 'CLOSE-UP', binding: 'guide', strength: 0.90, prompt: '', relay: 'Tighten smoothly onto expression and lighting', imagePath: '', imageUrl: '' }
    ],
    sheet: [
      { shot: 'FRONT', binding: 'replace', strength: 0.95, prompt: '', relay: 'Steady front hold turning into quarter-turn', imagePath: '', imageUrl: '' },
      { shot: '3/4 TURN', binding: 'guide', strength: 0.75, prompt: '', relay: 'Smooth turntable orbit showing 3/4 silhouette', imagePath: '', imageUrl: '' },
      { shot: 'PROFILE', binding: 'guide', strength: 0.75, prompt: '', relay: 'Continuous camera sweep around profile', imagePath: '', imageUrl: '' },
      { shot: 'OVER-SHLDR', binding: 'guide', strength: 0.90, prompt: '', relay: 'Settle behind shoulder revealing scene ahead', imagePath: '', imageUrl: '' }
    ],
    orbit: [
      { shot: 'LOW WIDE', binding: 'replace', strength: 0.95, prompt: '', relay: 'Crane rising from low angle to eye level', imagePath: '', imageUrl: '' },
      { shot: 'DOLLY-IN', binding: 'guide', strength: 0.75, prompt: '', relay: 'Steady dolly forward pivoting slightly right', imagePath: '', imageUrl: '' },
      { shot: 'SIDE TRACK', binding: 'guide', strength: 0.75, prompt: '', relay: 'Lateral tracking sweep past foreground edges', imagePath: '', imageUrl: '' },
      { shot: 'HIGH REVEAL', binding: 'guide', strength: 0.90, prompt: '', relay: 'Pull upward into closing high establishing shot', imagePath: '', imageUrl: '' }
    ]
  };
  const SCN_STRENGTH_CYCLE = [0.65, 0.75, 0.90, 0.95];

  function loadSavedScene() {
    try {
      const raw = JSON.parse(LS.get('studio_scene_v1', 'null'));
      if (raw && Array.isArray(raw.beats) && raw.beats.length >= 2) return raw;
    } catch {}
    return null;
  }
  const _savedScene = loadSavedScene();

  const state = {
    uiMode: LS.get('studio_ui_mode', 'simple') === 'studio' ? 'studio' : 'simple',
    theme: LS.get('studio_theme', 'dark') === 'light' ? 'light' : 'dark',
    tab: VALID_TABS.includes(LS.get('studio_tab', 'easy')) ? LS.get('studio_tab', 'easy') : 'easy',
    easyMode: VALID_EASY.includes(LS.get('studio_easy_mode', 'image')) ? LS.get('studio_easy_mode', 'image') : 'image',
    imgPro: LS.get('studio_img_pro', '0') === '1',
    vidPro: LS.get('studio_vid_pro', '0') === '1',

    config: {},
    omlxOnline: false,
    machine: {},
    activeJobId: null,
    activeJobLabel: '',
    activeSource: null,
    jobStartedAt: 0,
    queue: [],
    logs: [],

    models: [],
    cacheSummary: null,
    modelConfirmDelRepo: null,
    history: [],
    presets: { image: [], video: [] },

    // Easy state
    easyFramePath: '',
    easyFrameUrl: '',
    easyFrameName: '',
    easyFrameMeta: '',
    easySelectedId: null,
    easyConfirmDelId: null,

    // Image state
    imgQuality: 'draft',
    imgAspect: '1:1',
    imgBatch: 1,
    imgI2IPath: '',
    imgSelectedId: null,
    imgPromptPrev: null,
    imgQa: null,
    imgCameraFinish: false,

    // Video state
    vidQuality: 'draft',
    vidAspect: 'auto',
    vidAudio: true,
    vidI2VPath: '',
    vidEndPath: '',
    vidUploadedVideo: null,
    vidSelectedId: null,
    vidPromptPrev: null,
    vidQa: null,

    // Enhance state
    enhSourcePath: '',
    enhSourceUrl: '',
    enhSourceName: '',
    enhSourceMeta: '',
    enhMode: 'ultra',
    enhScale: 2,
    enhVision: true,
    enhView: 'split',
    enhSplitPct: 50,
    enhResult: null,
    enhDiagnosis: null,

    // Models filters
    modelsStatus: 'all',
    modelsUnfilteredOnly: false,
    hfPreset: 'unfiltered_video',
    hfResults: [],

    // Gallery filters
    galType: 'all',
    galQual: 'all',
    galConfirmDelId: null,

    // Scene Director state
    scene: Object.assign({
      brief: '',
      preset: 'arc',
      mode: 'continuous',
      aspect: '16:9',
      qual: 'draft',
      frames: 97,
      audio: true,
      modelId: '',
      i2iMode: 'auto',
      strength: 0.65,
      guidance: 0,
      steps: 0,
      quantize: '',
      seed: 424242,
      lockSeed: true,
      useMultiAngleLora: true,
      anchorPath: '',
      anchorUrl: '',
      anchorName: '',
      locPath: '',
      locUrl: '',
      locName: '',
      view: 'storyboard',
      selectedBeatIdx: 0,
      selectedVideoId: null,
      beats: JSON.parse(JSON.stringify(SCENE_PRESET_DEFAULTS.arc))
    }, _savedScene || {}),
    scenePendingJobs: {},
    sceneUploadBeatIdx: null,

    // 3D World state
    w3dSourceMode: 'photo', // 'photo' | 'room360' | 'panorama' | 'import'
    w3dSourcePath: '',
    w3dSourceUrl: '',
    w3dSourceName: '',
    w3dSourceMeta: '',
    w3dRoomVideoPath: '',
    w3dRoomPhotoPaths: [],
    w3dRoomQuality: 'balanced',
    w3dPanoramaPath: '',
    w3dPanoramaQuality: 'balanced',
    w3dSelectedId: null,
    w3dMotion: 'manual',
    w3dCamMode: 'orbit',
    w3dPoints: 1000000,
    w3dViewer: null,
    w3dLoadedUrl: '',

    // Simple Mode state
    smpView: 'home', // 'home' | 'task' | 'creations'
    smpTask: 'fix',  // 'fix' | '3d' | 'animate' | 'picture'
    smpCreationsFilter: 'all',
    smpFixPath: '',
    smpFixUrl: '',
    smpFixName: '',
    smpFixMeta: '',
    smpFixMode: 'ultra',
    smpFixPreset: 'ultra_10000x',
    smpFixResult: null,
    smp3dPath: '',
    smp3dUrl: '',
    smp3dName: '',
    smp3dMeta: '',
    smp3dVideoPath: '',
    smp3dItem: null,
    smp3dMotion: 'sway',
    smp3dViewer: null,
    smp3dLoadedUrl: '',
    smpAnimPath: '',
    smpAnimUrl: '',
    smpAnimName: '',
    smpAnimMeta: '',
    smpAnimVideoPath: '',
    smpAnimAudio: true,
    smpAnimResult: null,
    smpPicLook: 'candid unedited 35mm photograph, natural available light, authentic texture and natural imperfections, Kodak Portra 400 color science, shot on 50mm lens',
    smpPicCameraFinish: true,
    smpPicResult: null,
    smpOnboardDismissed: false,
    smpRamWarnDismissed: false,
    runtimes: null,
    disk: null,
    activeDownload: null,
    hfTokenPresent: false,
    pendingGatedDownload: null,
    customPresets: [],
    smpCreationsSearch: '',
    smpCreationsSort: 'newest',
    smpSelectedIds: new Set(),
    smpPicRefPath: '',
    smpPicRefUrl: '',
    smpPicRefStrength: 0.60,

    // Lightbox & Specs
    lbItems: [],
    lbIndex: 0,
    lbZoom: null,
    specsItem: null
  };

  const $ = (id) => document.getElementById(id);

  /* ---------------- Helpers ---------------- */
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    const text = await res.text().catch(() => '');
    let data = {};
    if (text) { try { data = JSON.parse(text); } catch { data = {}; } }
    if (!res.ok) {
      let detail = data.detail ?? data.error ?? '';
      if (typeof detail !== 'string') detail = JSON.stringify(detail);
      if (!detail && text && text.length <= 200) detail = text;
      throw new Error(detail || `HTTP ${res.status}`);
    }
    return data;
  }

  function thumbUrl(outputUrl, w = 360) {
    if (!outputUrl) return '';
    const raw = String(outputUrl);
    const rel = raw.startsWith('/outputs/') ? raw.slice('/outputs/'.length) : raw.replace(/^\/+/, '');
    const encoded = rel.split('/').map(encodeURIComponent).join('/');
    return `/api/thumb/${encoded}?w=${w}`;
  }

  function fmtTime(sec) {
    const s = Number(sec || 0);
    if (!s) return '--';
    return s >= 60 ? `${(s / 60).toFixed(1)}m` : `${s.toFixed(1)}s`;
  }

  function modelById(id) {
    return state.models.find((m) => m.id === id || m.repo_id === id) || null;
  }

  function shortModelName(nameOrId) {
    const m = modelById(nameOrId);
    const s = m ? m.name : String(nameOrId || 'Unknown');
    return s.split('(')[0].trim();
  }

  function nowTs() {
    return new Date().toTimeString().slice(0, 8);
  }

  function addLog(text, level = 'info') {
    state.logs.push({ ts: nowTs(), text: String(text), level });
    if (state.logs.length > 200) state.logs.shift();
    renderLogs();
  }

  function renderLogs() {
    const body = $('logs-body');
    if (!body) return;
    const nearBottom = body.scrollHeight - body.scrollTop - body.clientHeight <= 24;
    body.innerHTML = state.logs.map((l) => {
      const cls = l.level === 'signal' ? 'lv-sig' : l.level === 'error' ? 'lv-err' : '';
      return `<div class="log-line"><span class="ts">${l.ts}</span><span class="${cls}">${escapeHtml(l.text)}</span></div>`;
    }).join('');
    if (nearBottom) body.scrollTop = body.scrollHeight;
    $('logs-count-badge').textContent = String(state.logs.length);
  }

  function toast(msg, kind = 'default', ms = 3600, action = null) {
    const el = document.createElement('div');
    el.className = 'toast' + (kind === 'ok' ? ' ok' : kind === 'danger' ? ' danger' : '');
    const dotCls = kind === 'ok' ? 'ok' : kind === 'danger' ? 'danger' : 'signal';
    el.innerHTML = `<span class="sq-dot ${dotCls}"></span><span>${escapeHtml(msg)}</span>`;
    if (action && action.label && typeof action.onClick === 'function') {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'toast-undo';
      btn.textContent = action.label;
      btn.addEventListener('click', () => {
        el.remove();
        action.onClick();
      });
      el.appendChild(btn);
    }
    $('toast-stack').appendChild(el);
    setTimeout(() => { el.remove(); }, ms);
  }

  function syncRangeFill(input) {
    const min = parseFloat(input.min || 0);
    const max = parseFloat(input.max || 100);
    const val = parseFloat(input.value || 0);
    const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
    input.style.setProperty('--pct', pct + '%');
  }

  function initFlatRanges() {
    document.querySelectorAll('input[type="range"].flat-range').forEach((r) => {
      syncRangeFill(r);
      r.addEventListener('input', () => syncRangeFill(r));
    });
  }

  /* ---------------- Theme ---------------- */
  function applyTheme(t) {
    state.theme = t === 'light' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', state.theme);
    LS.set('studio_theme', state.theme);
    const label = state.theme === 'dark' ? 'Light' : 'Dark';
    $('theme-toggle-btn').textContent = label;
    const smpBtn = $('smp-theme-btn');
    if (smpBtn) smpBtn.textContent = label;
    try { window.webkit?.messageHandlers?.studioHost?.postMessage(`theme:${state.theme}`); } catch {}
  }

  /* ---------------- Uncensored-First Model Selection ---------------- */
  function supportsMode(m, mode) {
    if (mode === 'image') return !!m.supports_t2i;
    if (mode === 'video') return !!m.supports_t2v;
    if (mode === 'i2v') return !!m.supports_i2v;
    return false;
  }

  function pickBestModel(mode, opts = {}) {
    const commercialOnly = !!(state.config && state.config.commercial_only);
    const commercialFirst = !!opts.commercialFirst || commercialOnly;
    const totalRam = (state.machine && state.machine.ram_gb) || 64;
    const cached = state.models.filter((m) => (
      m.downloaded && m.role === 'checkpoint' && supportsMode(m, mode)
      && (!commercialOnly || !!m.commercial_ok)
    ));
    if (!cached.length) return null;
    cached.sort((a, b) => {
      if (commercialFirst) {
        if (!!a.commercial_ok !== !!b.commercial_ok) return a.commercial_ok ? -1 : 1;
        if (!!a.unfiltered !== !!b.unfiltered) return a.unfiltered ? 1 : -1;
        const aFit = (a.est_ram_gb || 16) <= totalRam * 0.6;
        const bFit = (b.est_ram_gb || 16) <= totalRam * 0.6;
        if (aFit !== bFit) return aFit ? -1 : 1;
      } else {
        if (!!a.unfiltered !== !!b.unfiltered) return a.unfiltered ? -1 : 1;
      }
      if (!!a.recommended !== !!b.recommended) return a.recommended ? -1 : 1;
      if (mode !== 'image' && !!a.supports_audio !== !!b.supports_audio) return a.supports_audio ? -1 : 1;
      return (a.est_ram_gb || 16) - (b.est_ram_gb || 16);
    });
    return cached[0];
  }

  function pickRecommendedUncached(mode, opts = {}) {
    const commercialOnly = !!(state.config && state.config.commercial_only);
    const commercialFirst = !!opts.commercialFirst || commercialOnly;
    const totalRam = (state.machine && state.machine.ram_gb) || 64;
    const candidates = state.models.filter((m) => (
      !m.downloaded && !m.gated && m.role === 'checkpoint' && supportsMode(m, mode)
      && (!commercialOnly || !!m.commercial_ok)
    ));
    candidates.sort((a, b) => {
      if (commercialFirst) {
        if (!!a.commercial_ok !== !!b.commercial_ok) return a.commercial_ok ? -1 : 1;
        if (!!a.unfiltered !== !!b.unfiltered) return a.unfiltered ? 1 : -1;
        const aFit = (a.est_ram_gb || 16) <= totalRam * 0.6;
        const bFit = (b.est_ram_gb || 16) <= totalRam * 0.6;
        if (aFit !== bFit) return aFit ? -1 : 1;
      } else {
        if (!!a.unfiltered !== !!b.unfiltered) return a.unfiltered ? -1 : 1;
      }
      if (!!a.recommended !== !!b.recommended) return a.recommended ? -1 : 1;
      if (mode !== 'image' && !!a.supports_audio !== !!b.supports_audio) return a.supports_audio ? -1 : 1;
      return (a.est_ram_gb || 16) - (b.est_ram_gb || 16);
    });
    return candidates[0] || null;
  }

  function sortModelsForSelect(list, isVideo) {
    return [...list].sort((a, b) => {
      // Cached Unfiltered -> Cached Standard -> Uncached Unfiltered -> Uncached Standard
      const rank = (m) => (m.downloaded ? 0 : 2) + (m.unfiltered ? 0 : 1);
      const ra = rank(a);
      const rb = rank(b);
      if (ra !== rb) return ra - rb;
      if (!!a.recommended !== !!b.recommended) return a.recommended ? -1 : 1;
      if (isVideo && !!a.supports_audio !== !!b.supports_audio) return a.supports_audio ? -1 : 1;
      return (a.est_ram_gb || 16) - (b.est_ram_gb || 16);
    });
  }

  function formatModelOptionLabel(m) {
    const base = String(m.name || m.repo_id || '').split('(')[0].trim();
    const prefix = m.unfiltered ? '[Unfiltered] ' : '';
    const suffix = m.downloaded ? '' : ' · Remote';
    return `${prefix}${base}${suffix}`;
  }

  /* ---------------- Navigation ---------------- */
  function clearUnusedVideos(activeTab) {
    // Prevent idle/hidden <video> elements from keeping fetches alive
    const frames = {
      easy: $('easy-stage-frame'),
      video: $('vid-stage-frame'),
      scene: $('scn-video-frame')
    };
    Object.entries(frames).forEach(([tab, el]) => {
      if (!el) return;
      if (tab !== activeTab) {
        const vid = el.querySelector('video');
        if (vid) {
          vid.pause();
          vid.removeAttribute('src');
          vid.load();
        }
      }
    });
    const smpVid = $('smp-anim-video');
    if (smpVid && (state.uiMode !== 'simple' || state.smpView !== 'task' || state.smpTask !== 'animate')) {
      smpVid.pause();
    }
  }

  function switchTab(name) {
    if (!VALID_TABS.includes(name)) name = 'easy';
    state.tab = name;
    LS.set('studio_tab', name);
    document.querySelectorAll('.nav-tab').forEach((b) => {
      const isAct = b.dataset.tab === name;
      b.classList.toggle('active', isAct);
      b.setAttribute('aria-selected', String(isAct));
    });
    document.querySelectorAll('.view-pane').forEach((p) => p.classList.toggle('active', p.id === 'pane-' + name));
    $('sys-popover').classList.add('hidden');
    $('sys-toggle-btn').setAttribute('aria-expanded', 'false');

    clearUnusedVideos(name);

    if (name === 'easy') renderEasyAll();
    else if (name === 'image') renderImageAll();
    else if (name === 'video') renderVideoAll();
    else if (name === 'scene') renderSceneAll();
    else if (name === 'world') renderWorldAll();
    else if (name === 'enhance') renderEnhanceAll();
    else if (name === 'models') renderModelsView();
    else if (name === 'gallery') renderGalleryView();
  }

  /* ---------------- Upload Helpers ---------------- */
  function isSplatFile(f) {
    return /\.(ply|spz)$/i.test(f?.name || '');
  }

  function isVideoFile(f) {
    return (f?.type && f.type.startsWith('video/')) || /\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(f?.name || '');
  }

  async function uploadFile(file) {
    if (!file) return null;
    const fd = new FormData();
    fd.append('file', file);
    const data = await api('/api/upload', { method: 'POST', body: fd });
    toast(`Uploaded ${file.name || 'image'} (${data.width}×${data.height})`, 'ok');
    return data;
  }

  async function uploadVideoFile(file, importToLibrary = false) {
    if (!file) return null;
    toast(`Uploading video ${file.name || ''}…`);
    const fd = new FormData();
    fd.append('file', file);
    const url = importToLibrary ? '/api/upload/video?import_to_library=true' : '/api/upload/video';
    const data = await api(url, { method: 'POST', body: fd });
    const dur = data.duration_sec ? ` · ${Number(data.duration_sec).toFixed(1)}s` : '';
    toast(`Uploaded ${file.name || 'video'} (${data.width}×${data.height}${dur})`, 'ok');
    return data;
  }

  async function importSplatDirectly(file) {
    if (!file) return null;
    const fd = new FormData();
    fd.append('file', file);
    toast(`Importing ${file.name || '3D splat'}…`);
    const item = await api('/api/world/import-splat', { method: 'POST', body: fd });
    await refreshHistory();
    toast(`Imported ${file.name || 'splat'} (${Math.round((item.gaussian_count || 0) / 1000)}k splats).`, 'ok');
    return item;
  }

  async function importMediaFile(file) {
    if (!file) return null;
    toast(`Importing ${file.name || 'media'}…`);
    const fd = new FormData();
    fd.append('file', file);
    const res = await api('/api/import/media', { method: 'POST', body: fd });
    await refreshHistory();
    const label = res.media_type === 'world_3d' ? '3D splat' : res.media_type === 'video' ? 'video' : 'photo';
    toast(`Imported ${label}: ${file.name || ''}`, 'ok');
    return res;
  }

  async function routeDroppedFiles(files, onUploaded, opts = {}) {
    const list = Array.from(files || []).filter(Boolean);
    if (!list.length) return;
    if (list.length > 1 && typeof opts.onMultiFiles === 'function') {
      await opts.onMultiFiles(list);
      return;
    }
    const f = list[0];
    if (isSplatFile(f)) {
      if (typeof opts.onSplat === 'function') {
        await opts.onSplat(f);
      } else {
        const item = await importSplatDirectly(f);
        if (item) {
          if (state.uiMode === 'simple') {
            state.smp3dItem = item;
            openSimpleView('task', '3d');
            await loadSimple3dItem(item);
          } else {
            state.w3dLoadedUrl = '';
            state.w3dSelectedId = item.id;
            switchTab('world');
            await loadWorldItem(item);
            renderWorldStripAndAutoLoad();
          }
        }
      }
      return;
    }
    if (isVideoFile(f)) {
      if (typeof opts.onVideo === 'function') {
        await opts.onVideo(f);
      } else {
        const vr = await uploadVideoFile(f, false);
        if (vr && typeof onUploaded === 'function') {
          onUploaded({
            ...vr,
            path: vr.last_frame_path || vr.first_frame_path,
            url: vr.last_frame_url || vr.first_frame_url,
            is_video: true
          });
        }
      }
      return;
    }
    const res = await uploadFile(f);
    if (res && typeof onUploaded === 'function') onUploaded(res);
  }

  function wireDropzone(dropEl, inputEl, onUploaded, opts = {}) {
    dropEl.addEventListener('click', () => inputEl.click());
    dropEl.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inputEl.click(); }
    });
    dropEl.addEventListener('dragover', (e) => { e.preventDefault(); dropEl.classList.add('dragover'); });
    dropEl.addEventListener('dragleave', () => dropEl.classList.remove('dragover'));
    dropEl.addEventListener('drop', async (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropEl.classList.remove('dragover');
      const files = e.dataTransfer?.files;
      if (!files || !files.length) return;
      try {
        await routeDroppedFiles(files, onUploaded, opts);
      } catch (err) {
        toast(`Upload failed: ${err.message}`, 'danger');
      }
    });
    inputEl.addEventListener('change', async () => {
      const files = Array.from(inputEl.files || []);
      inputEl.value = '';
      if (!files.length) return;
      try {
        await routeDroppedFiles(files, onUploaded, opts);
      } catch (err) {
        toast(`Upload failed: ${err.message}`, 'danger');
      }
    });
  }

  /* ---------------- Progress & SSE Job Streaming ---------------- */
  let jobElapsedTimer = null;
  function formatElapsed(ms) {
    const totalSec = Math.max(0, Math.floor(ms / 1000));
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return `${mins}:${String(secs).padStart(2, '0')}`;
  }

  function updateElapsedUi() {
    const el = $('smp-prog-elapsed');
    if (!el) return;
    if (!state.jobStartedAt) {
      el.textContent = '0:00';
      return;
    }
    el.textContent = formatElapsed(Date.now() - state.jobStartedAt);
  }

  function setJobUi(running, label = '', pct = 0) {
    $('topbar-stop-btn').classList.toggle('hidden', !running);
    $('footer-dot').className = running ? 'sq-dot signal' : 'sq-dot ok';
    $('logs-dot').className = running ? 'sq-dot signal' : 'sq-dot ok';
    $('footer-status').textContent = running ? `RUNNING · ${label || 'Working...'}` : 'IDLE · Local MLX ready';

    const sets = [
      ['easy-prog-wrap', 'easy-prog-label', 'easy-prog-pct', 'easy-prog-fill', 'easy-go-btn', 'easy-stop-btn'],
      ['img-prog-wrap', 'img-prog-label', 'img-prog-pct', 'img-prog-fill', 'img-gen-btn', 'img-stop-btn'],
      ['vid-prog-wrap', 'vid-prog-label', 'vid-prog-pct', 'vid-prog-fill', 'vid-gen-btn', 'vid-stop-btn'],
      ['scn-prog-wrap', 'scn-prog-label', 'scn-prog-pct', 'scn-prog-fill', 'scn-render-btn', 'scn-stop-btn'],
      ['w3d-prog-wrap', 'w3d-prog-label', 'w3d-prog-pct', 'w3d-prog-fill', 'w3d-gen-btn', 'w3d-stop-btn'],
      ['enh-prog-wrap', 'enh-prog-label', 'enh-prog-pct', 'enh-prog-fill', 'enh-run-btn', 'enh-stop-btn']
    ];
    sets.forEach(([wrapId, lblId, pctId, fillId, _runId, stopId]) => {
      $(wrapId).classList.toggle('hidden', !running);
      $(stopId).classList.toggle('hidden', !running);
      if (running) {
        $(lblId).textContent = label || 'Working...';
        const p = Math.max(0, Math.min(100, Math.round(pct)));
        $(pctId).textContent = `${p}%`;
        $(fillId).style.width = `${p}%`;
      } else {
        $(pctId).textContent = '0%';
        $(fillId).style.width = '0%';
      }
    });

    $('models-prog-bar').classList.toggle('hidden', !running || state.tab !== 'models');
    if (running && state.tab === 'models') {
      $('models-prog-label').textContent = label || 'Downloading...';
      $('models-prog-pct').textContent = `${Math.round(pct)}%`;
      $('models-prog-fill').style.width = `${Math.round(pct)}%`;
    }

    const smpProg = $('smp-progress-bar');
    const smpFill = $('smp-prog-fill');
    if (running) {
      if (!state.jobStartedAt) state.jobStartedAt = Date.now();
      updateElapsedUi();
      if (!jobElapsedTimer) jobElapsedTimer = setInterval(updateElapsedUi, 1000);
    } else {
      if (jobElapsedTimer) {
        clearInterval(jobElapsedTimer);
        jobElapsedTimer = null;
      }
      state.jobStartedAt = 0;
      updateElapsedUi();
    }
    if (smpProg) {
      smpProg.classList.toggle('hidden', !running);
      if (running) {
        const p = Math.max(0, Math.min(100, Math.round(pct)));
        $('smp-prog-text').textContent = label || 'Working on it…';
        $('smp-prog-pct').textContent = `${p}%`;
        if (smpFill) {
          smpFill.style.width = `${p}%`;
          smpFill.classList.add('is-active');
        }
      } else {
        $('smp-prog-pct').textContent = '0%';
        if (smpFill) {
          smpFill.style.width = '0%';
          smpFill.classList.remove('is-active');
        }
      }
    }
    ['smp-fix-go', 'smp-3d-go', 'smp-anim-go', 'smp-pic-go'].forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = !!running;
    });
  }

  function detachStream() {
    if (state.activeSource) {
      state.activeSource.close();
      state.activeSource = null;
    }
  }

  function attachJobStream(jobId, label, onDone) {
    if (!jobId) return;
    if (state.activeJobId === jobId && state.activeSource) return;
    detachStream();
    state.activeJobId = jobId;
    state.activeJobLabel = label || 'Running job';
    setJobUi(true, state.activeJobLabel, 2);
    addLog(`JOB START [${jobId.slice(0, 8)}] ${state.activeJobLabel}`, 'signal');

    const es = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events`);
    state.activeSource = es;

    es.onmessage = async (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.type === 'progress') {
        const pct = typeof msg.progress === 'number' ? msg.progress : (msg.percent || 0);
        const base = msg.phase || msg.message || msg.stage || state.activeJobLabel;
        const extras = [];
        if (msg.rate && msg.rate !== '--') extras.push(String(msg.rate));
        if (typeof msg.eta_sec === 'number' && msg.eta_sec > 0) extras.push(`ETA ${Math.round(msg.eta_sec)}s`);
        const text = extras.length ? `${base} · ${extras.join(' · ')}` : base;
        state.activeJobLabel = text;
        setJobUi(true, text, pct);
        if (state.activeDownload && state.activeDownload.status === 'running') {
          state.activeDownload.pct = Math.max(0, Math.min(100, Math.round(pct)));
          state.activeDownload.phase = base;
          state.activeDownload.speed = msg.speed || msg.rate || '--';
          state.activeDownload.transferred = msg.transferred || '';
          state.activeDownload.etaSec = typeof msg.eta_sec === 'number' ? msg.eta_sec : null;
          renderSimpleDownloadProgress();
        }
      } else if (msg.type === 'log') {
        if (msg.line || msg.message) addLog(msg.line || msg.message);
      } else if (msg.type === 'done') {
        detachStream();
        state.activeJobId = null;
        if (state.activeDownload && state.activeDownload.status === 'running') {
          state.activeDownload = null;
          renderSimpleDownloadProgress();
        }
        setJobUi(false);
        addLog(`JOB DONE [${jobId.slice(0, 8)}]`, 'signal');
        await Promise.all([refreshStatus(), refreshModels(), refreshHistory()]);
        handleSceneJobComplete(jobId, msg.result);
        if (typeof onDone === 'function') onDone(msg);
        toast('Render complete.', 'ok');
      } else if (msg.type === 'error' || msg.type === 'killed') {
        detachStream();
        state.activeJobId = null;
        setJobUi(false);
        const errText = msg.error || msg.message || (msg.type === 'killed' ? 'Render stopped.' : 'Job failed.');
        if (state.activeDownload && state.activeDownload.status === 'running') {
          state.activeDownload.status = msg.type === 'killed' ? 'cancelled' : 'error';
          state.activeDownload.error = msg.type === 'killed' ? 'Download cancelled. Click Retry to resume.' : errText;
          renderSimpleDownloadProgress();
        }
        addLog(`JOB ${msg.type.toUpperCase()}: ${errText}`, 'error');
        toast(errText, 'danger', 5000);
        refreshStatus();
      }
    };

    es.onerror = () => {
      // Stop native auto-reconnect (reconnect-storm risk); verify job state instead.
      es.close();
      if (state.activeSource === es) state.activeSource = null;
      if (!state.activeJobId) return; // already completed/failed
      const jobId = state.activeJobId;
      const label = state.activeJobLabel;
      api(`/api/jobs/${encodeURIComponent(jobId)}`)
        .then((job) => {
          if (state.activeJobId !== jobId) return; // superseded by a newer job
          const status = job.status || '';
          if (status === 'running' || status === 'queued') {
            setTimeout(() => {
              if (state.activeJobId === jobId) attachJobStream(jobId, label, null);
            }, 2000);
          } else {
            state.activeJobId = null;
            setJobUi(false);
            refreshStatus();
            refreshHistory();
          }
        })
        .catch(() => {
          if (state.activeJobId === jobId) {
            state.activeJobId = null;
            setJobUi(false);
            refreshStatus();
          }
        });
    };
  }

  function handleJobSubmission(res, label, onDone) {
    if (res && res.queued) {
      toast(`Queued (#${res.queue_length || state.queue.length + 1}): ${label}`, 'ok');
      refreshStatus();
      if (res.job_id) watchQueuedJob(res.job_id, label, onDone);
      return;
    }
    attachJobStream(res.job_id, label, onDone);
  }

  // Queued jobs get no stream until they start running; poll until then so
  // progress + completion handling (scene cards, history refresh) still fire.
  function watchQueuedJob(jobId, label, onDone) {
    const timer = setInterval(async () => {
      try {
        const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
        const status = job.status || '';
        if (status === 'running') {
          clearInterval(timer);
          attachJobStream(jobId, label, onDone);
        } else if (status && status !== 'queued') {
          clearInterval(timer); // terminal before we ever watched it (cancelled etc.)
          refreshStatus();
          refreshHistory();
        }
      } catch {
        clearInterval(timer); // job gone (cleared/cancelled/pruned)
      }
    }, 3000);
  }

  function renderQueueUi() {
    const wrap = $('footer-queue-wrap');
    const badge = $('footer-queue-badge');
    const n = Array.isArray(state.queue) ? state.queue.length : 0;
    wrap.classList.toggle('hidden', n === 0);
    badge.textContent = `QUEUE ${n}`;
  }

  const IMAGE_DIMS = {
    draft: { '1:1': [512, 512], '16:9': [640, 352], '9:16': [352, 640], '4:3': [576, 448], '3:4': [448, 576] },
    hq: { '1:1': [1024, 1024], '16:9': [1280, 704], '9:16': [704, 1280], '4:3': [1152, 864], '3:4': [864, 1152] }
  };

  function getImageTargetDims() {
    const table = IMAGE_DIMS[state.imgQuality] || IMAGE_DIMS.draft;
    return table[state.imgAspect] || table['1:1'];
  }

  function updateImageResReadout() {
    const [w, h] = getImageTargetDims();
    $('img-res-readout').textContent = `${w}×${h}`;
  }

  const VIDEO_DIMS = {
    draft: { '16:9': [512, 288], '9:16': [288, 512], '1:1': [384, 384] },
    hq: { '16:9': [1280, 704], '9:16': [704, 1280], '1:1': [768, 768] }
  };

  function getVideoTargetDims() {
    if (state.vidAspect === 'auto') return [0, 0];
    const table = VIDEO_DIMS[state.vidQuality] || VIDEO_DIMS.draft;
    return table[state.vidAspect] || [0, 0];
  }

  function updateVideoResReadout() {
    const [w, h] = getVideoTargetDims();
    if (w > 0 && h > 0) $('vid-res-readout').textContent = `${w}×${h}`;
    else if (state.vidI2VPath) $('vid-res-readout').textContent = 'Auto (Keyframe)';
    else $('vid-res-readout').textContent = state.vidQuality === 'draft' ? '512×288' : '1280×704';
  }

  async function killActiveJob(clearQueue = false) {
    try {
      const res = await api(`/api/jobs/kill${clearQueue ? '?clear_queue=true' : ''}`, { method: 'POST' });
      detachStream();
      state.activeJobId = null;
      setJobUi(false);
      addLog(`KILLED active job · RAM ${res.ram_after_gb ?? '--'} GB used`, 'error');
      const clearedNote = res.cleared_queue ? ` Cleared ${res.cleared_queue} queued.` : '';
      toast(res.killed ? `Stopped render.${clearedNote} RAM available: ${res.available_gb ?? '--'} GB.` : (clearedNote.trim() || 'No active render running.'), res.killed ? 'danger' : 'default');
      refreshStatus();
    } catch (err) {
      toast(`Stop failed: ${err.message}`, 'danger');
    }
  }
  window.killActiveJob = killActiveJob;

  let _onlineConfirmResolver = null;

  function resolveOnlineConfirm(allowed) {
    $('online-confirm-modal').classList.add('hidden');
    if (_onlineConfirmResolver) {
      const r = _onlineConfirmResolver;
      _onlineConfirmResolver = null;
      r(!!allowed);
    }
  }

  function confirmOnlineAction({ action, target }) {
    if (!state.config.offline_lock) return Promise.resolve(true);
    if (_onlineConfirmResolver) resolveOnlineConfirm(false);
    $('oc-action').textContent = action || 'Online request';
    $('oc-target').textContent = target || 'External host';
    $('online-confirm-modal').classList.remove('hidden');
    return new Promise((resolve) => {
      _onlineConfirmResolver = resolve;
    });
  }

  /* ---------------- Data Refresh ---------------- */
  let statusInFlight = false;
  async function refreshStatus() {
    if (statusInFlight) return;
    statusInFlight = true;
    try {
      const d = await api('/api/status');
      state.config = d.config || {};
      state.machine = d.machine || {};
      state.runtimes = d.runtimes || null;
      state.disk = d.disk || null;
      state.hfTokenPresent = !!d.hf_token_present;
      state.omlxOnline = !!d.omlx?.online;
      renderSystemRuntimes();

      const llmMem = d.omlx?.model_memory_gb;
      $('topbar-llm-dot').className = state.omlxOnline ? 'sq-dot ok' : 'sq-dot';
      $('topbar-llm-text').textContent = state.omlxOnline
        ? `LLM ${llmMem != null ? llmMem.toFixed(1) + 'G' : 'ON'}`
        : 'LLM: Rules';

      const used = d.memory?.used_gb ?? 0;
      const total = d.memory?.total_gb ?? 0;
      const pct = d.memory?.percent ?? 0;
      $('topbar-ram-text').textContent = `RAM ${used.toFixed(1)}/${total.toFixed(0)}G`;
      const fill = $('topbar-ram-fill');
      fill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
      fill.classList.toggle('high', pct >= 85);

      const ramWarn = $('smp-ram-warn');
      if (ramWarn) {
        const avail = d.memory?.available_gb ?? 99;
        const lowRam = (total > 0 && total <= 24) || avail < 8;
        ramWarn.classList.toggle('hidden', state.smpRamWarnDismissed || !lowRam);
        if (lowRam) {
          $('smp-ram-warn-text').textContent = `${avail.toFixed(1)} GB free of ${total.toFixed(0)} GB unified memory. Free LLM RAM before large video or 3D renders.`;
        }
      }

      $('sys-machine-short').textContent = total ? `${total.toFixed(0)}GB ${state.machine.chip ? state.machine.chip.replace('Apple ', '') : ''}` : 'LOCAL';
      $('sys-llm-model').textContent = d.omlx?.model_id || (state.omlxOnline ? 'Online' : 'Built-in templates (oMLX optional)');
      $('sys-offline-switch').classList.toggle('on', !!state.config.offline_lock);
      $('sys-offload-switch').classList.toggle('on', !!state.config.auto_offload_omlx);
      $('sys-commercial-switch')?.classList.toggle('on', !!state.config.commercial_only);

      state.queue = Array.isArray(d.queue) ? d.queue : [];
      renderQueueUi();

      const q = state.config.ltx_default_quant || 'q8';
      document.querySelectorAll('#sys-quant-seg button').forEach((b) => b.classList.toggle('active', b.dataset.quant === q));

      const netLocked = state.config.offline_lock !== false;
      $('topbar-net-dot').className = netLocked ? 'sq-dot ok' : 'sq-dot signal';
      $('topbar-net-text').textContent = netLocked ? 'OFFLINE' : 'ONLINE';
      $('topbar-net').title = netLocked
        ? 'Strict offline mode — outbound network blocked unless you confirm an action'
        : 'Offline Lock is disabled — online actions proceed without confirmation';

      const smpPill = $('smp-privacy-pill');
      if (smpPill) {
        smpPill.classList.toggle('is-online', !netLocked);
        $('smp-privacy-dot').className = netLocked ? 'sq-dot ok' : 'sq-dot signal';
        $('smp-privacy-text').textContent = netLocked ? 'Private · On-Device' : 'Online Allowed';
      }
      renderSimpleOnboardingAndBadges();
      renderSimpleDownloadBoxes();

      $('hf-status-text').textContent = netLocked
        ? 'Offline Lock active — clicking Scan will ask to allow once'
        : 'Ready to scan Hugging Face';

      if (d.active_job && d.active_job.id) {
        if (!state.activeSource || state.activeJobId !== d.active_job.id) {
          attachJobStream(d.active_job.id, d.active_job.message || d.active_job.kind || 'Active job');
        }
      } else if (!state.activeSource && (state.activeJobId || !$('smp-progress-bar')?.classList.contains('hidden'))) {
        state.activeJobId = null;
        setJobUi(false);
      } else if (state.activeSource && state.jobStartedAt && (Date.now() - state.jobStartedAt > 4000)) {
        detachStream();
        state.activeJobId = null;
        setJobUi(false);
      }
    } catch {
      $('topbar-llm-dot').className = 'sq-dot danger';
      $('topbar-llm-text').textContent = 'OFFLINE';
    } finally {
      statusInFlight = false;
    }
  }

  async function refreshModels() {
    try {
      const d = await api('/api/models');
      state.models = Array.isArray(d.models) ? d.models : [];
      state.cacheSummary = d.cache_summary || null;
      populateImageSelects();
      populateVideoSelects();
      renderEasyAutoLine();
      renderEnhanceSeedvr2Row();
      if (state.tab === 'models') renderModelsView();
      if (state.tab === 'scene') renderSceneRail();
      if (state.tab === 'world') renderWorldEngineRow();
      renderSimpleDownloadBoxes();
      renderSimpleOnboardingAndBadges();
      renderSimpleDownloadBoxes();
    } catch (err) {
      addLog(`Failed to load models: ${err.message}`, 'error');
    }
  }

  async function refreshPresets() {
    try {
      const d = await api('/api/presets');
      state.presets = {
        image: Array.isArray(d.image) ? d.image : [],
        video: Array.isArray(d.video) ? d.video : []
      };
      const imgSel = $('img-preset-select');
      imgSel.innerHTML = state.presets.image.map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`).join('') || '<option value="img_auto">Auto Director</option>';
      const vidSel = $('vid-preset-select');
      vidSel.innerHTML = state.presets.video.map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`).join('') || '<option value="auto">Auto Director</option>';
    } catch {}
  }

  async function refreshHistory() {
    try {
      const d = await api('/api/history');
      state.history = Array.isArray(d.items) ? d.items : [];
      if (state.tab === 'easy') renderEasyStageAndStrip();
      if (state.tab === 'image') renderImageStageAndStrip();
      if (state.tab === 'video') renderVideoStageAndStrip();
      if (state.tab === 'scene') renderSceneVideoView();
      if (state.tab === 'world') renderWorldStripAndAutoLoad();
      if (state.tab === 'enhance') renderEnhanceStrip();
      if (state.tab === 'gallery') renderGalleryView();
      renderSimpleRecentAndCreations();
    } catch (err) {
      addLog(`Failed to load history: ${err.message}`, 'error');
    }
  }

  /* ---------------- Shared Stage Builders ---------------- */
  function renderFilmstripHtml(items, activeId, kindLabelFn, attrName) {
    if (!items.length) {
      return '<div class="mono dim" style="font-size:11px; padding:0 8px;">No recent renders yet.</div>';
    }
    return items.slice(0, 24).map((item) => {
      const active = item.id === activeId ? 'active' : '';
      const isVid = item.media_type === 'video';
      const url = thumbUrl(item.output_url, 240);
      const meta = kindLabelFn(item);
      return `
        <button class="thumb-card ${active}" type="button" data-${attrName}="${escapeHtml(item.id)}">
          <div class="thumb-art">
            <img src="${escapeHtml(url)}" loading="lazy" alt="${escapeHtml(item.prompt || (isVid ? 'Generated video' : 'Generated image'))}" />
            ${isVid ? '<span class="thumb-kind">VID</span>' : ''}
          </div>
          <div class="thumb-info">
            <div class="thumb-title">${escapeHtml(item.prompt || 'Untitled')}</div>
            <div class="thumb-meta">${escapeHtml(meta)}</div>
          </div>
        </button>
      `;
    }).join('');
  }

  function renderQaBox(containerEl, qa, onApplyPrompt, onClose) {
    if (!qa) { containerEl.classList.add('hidden'); containerEl.innerHTML = ''; return; }
    containerEl.classList.remove('hidden');
    const score = qa.score != null ? `Score ${qa.score}/10` : '';
    const verdict = qa.recommend_promote_hq ? 'READY FOR HQ' : 'SUGGEST REFINE';
    const cls = qa.recommend_promote_hq ? 'qa-box' : 'qa-box warn';
    containerEl.innerHTML = `
      <div class="${cls}">
        <div class="qa-head">
          <span>LLM Inspection · ${escapeHtml(verdict)} ${score ? '· ' + escapeHtml(score) : ''}</span>
          <button class="btn btn-sm btn-ghost" type="button" data-qa-close>Close</button>
        </div>
        <div class="qa-text">${escapeHtml(qa.critique || qa.summary || qa.notes || JSON.stringify(qa))}</div>
        ${qa.refined_prompt ? `<div class="flex-row"><button class="btn btn-sm btn-primary" type="button" data-qa-apply>Apply Refined Prompt</button></div>` : ''}
      </div>
    `;
    containerEl.querySelector('[data-qa-close]')?.addEventListener('click', onClose);
    containerEl.querySelector('[data-qa-apply]')?.addEventListener('click', () => onApplyPrompt(qa.refined_prompt));
  }

  async function deleteHistoryItem(id, onAfter) {
    try {
      const res = await api(`/api/history/${encodeURIComponent(id)}`, { method: 'DELETE' });
      const undo = res && res.restorable ? {
        label: 'Undo',
        onClick: async () => {
          try {
            await api(`/api/history/restore/${encodeURIComponent(id)}`, { method: 'POST' });
            await refreshHistory();
            toast('Creation restored.', 'ok');
          } catch (err) { toast(`Restore failed: ${err.message}`, 'danger'); }
        }
      } : null;
      toast('Moved to Trash.', 'danger', undo ? 6000 : 3500, undo);
      await refreshHistory();
      if (typeof onAfter === 'function') onAfter();
    } catch (err) {
      toast(`Delete failed: ${err.message}`, 'danger');
    }
  }

  async function promoteToHQ(item) {
    if (!item) return;
    try {
      const res = await api('/api/promote-hq', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ history_id: item.id, use_seedvr2: true })
      });
      handleJobSubmission(res, 'Rendering HQ version...', () => {
        const newest = state.history[0];
        if (newest) {
          if (newest.media_type === 'video') state.vidSelectedId = newest.id;
          else state.imgSelectedId = newest.id;
        }
        if (state.tab === 'image') renderImageStageAndStrip();
        if (state.tab === 'video') renderVideoStageAndStrip();
        if (state.tab === 'easy') renderEasyStageAndStrip();
      });
    } catch (err) {
      toast(`HQ promote failed: ${err.message}`, 'danger');
    }
  }

  function formatEta(sec) {
    if (typeof sec !== 'number' || !Number.isFinite(sec) || sec <= 0) return '';
    const s = Math.round(sec);
    if (s < 60) return `ETA ${s}s`;
    if (s < 3600) {
      const m = Math.floor(s / 60);
      return `ETA ${m}m ${String(s % 60).padStart(2, '0')}s`;
    }
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    return `ETA ${h}h ${String(m).padStart(2, '0')}m`;
  }

  function renderSystemRuntimes() {
    const rt = state.runtimes;
    if (!rt) return;
    const map = [
      ['mlxgen', 'sys-rt-mlxgen'],
      ['ltx', 'sys-rt-ltx'],
      ['sharp', 'sys-rt-sharp'],
      ['room360', 'sys-rt-room360']
    ];
    map.forEach(([key, id]) => {
      const el = $(id);
      if (!el) return;
      const ok = !!(rt[key] && rt[key].installed);
      el.classList.toggle('is-ok', ok);
      const dot = el.querySelector('.sq-dot');
      if (dot) dot.className = ok ? 'sq-dot ok' : 'sq-dot signal';
    });
    const installBtn = $('sys-install-all-btn');
    if (installBtn) {
      installBtn.classList.toggle('hidden', !!rt.all_ready);
      installBtn.textContent = rt.all_ready ? 'Verify / Install Engines' : 'Install All Engines';
    }
  }

  async function triggerInstallEngine(engine, boxKey = null) {
    if (!engine) return;
    const allowed = await confirmOnlineAction({
      action: engine === 'all' ? 'Install all local AI engines' : `Install local ${engine} engine`,
      target: 'github.com / pypi.org'
    });
    if (!allowed) return;
    state.activeDownload = {
      key: boxKey,
      repoId: null,
      engine,
      status: 'running',
      pct: 2,
      phase: `Installing ${engine} engine…`,
      speed: '--',
      transferred: '',
      etaSec: null,
      error: ''
    };
    renderSimpleDownloadProgress();
    try {
      const res = await api('/api/engines/install', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ engine, allow_online_once: true })
      });
      handleJobSubmission(res, `Installing ${engine} engine…`, () => {
        toast(`Engine ${engine} ready`, 'ok');
      });
    } catch (err) {
      if (state.activeDownload) {
        state.activeDownload.status = 'error';
        state.activeDownload.error = err.message;
        renderSimpleDownloadProgress();
      }
      toast(`Engine install failed: ${err.message}`, 'danger');
    }
  }

  function shareFileNative(path) {
    if (!path) return;
    if (window.webkit?.messageHandlers?.studioHost) {
      window.webkit.messageHandlers.studioHost.postMessage(`share:${path}`);
      return;
    }
    revealInFinder(path);
  }

  function updateTokenMeter(textareaId, meterId, isLongForm = false) {
    const ta = $(textareaId);
    const out = $(meterId);
    if (!ta || !out) return;
    const text = ta.value.trim();
    const words = text ? text.split(/\s+/).length : 0;
    const approxTokens = Math.round(words * 1.3);
    out.textContent = isLongForm ? `${words} words · ~${approxTokens} tokens` : `${approxTokens} tok`;
    out.classList.toggle('is-warn', approxTokens > 75);
  }

  // Command Palette (Cmd+K)
  let _cmdActiveIdx = 0;
  let _cmdFiltered = [];
  function getCommandEntries() {
    return [
      { label: 'Easy Mode: Fix a Photo', sub: 'Task', run: () => { applyUiMode('simple'); openSimpleView('task', 'fix'); } },
      { label: 'Easy Mode: Make a 3D Photo', sub: 'Task', run: () => { applyUiMode('simple'); openSimpleView('task', '3d'); } },
      { label: 'Easy Mode: Bring a Photo to Life', sub: 'Task', run: () => { applyUiMode('simple'); openSimpleView('task', 'animate'); } },
      { label: 'Easy Mode: Make a Picture', sub: 'Task', run: () => { applyUiMode('simple'); openSimpleView('task', 'picture'); } },
      { label: 'Easy Mode: My Saved Creations', sub: 'Library', run: () => { applyUiMode('simple'); openSimpleView('creations'); } },
      { label: 'Studio Mode: Image', sub: 'Tab', run: () => { applyUiMode('studio'); switchTab('image'); } },
      { label: 'Studio Mode: Video', sub: 'Tab', run: () => { applyUiMode('studio'); switchTab('video'); } },
      { label: 'Studio Mode: Scene', sub: 'Tab', run: () => { applyUiMode('studio'); switchTab('scene'); } },
      { label: 'Studio Mode: 3D', sub: 'Tab', run: () => { applyUiMode('studio'); switchTab('world'); } },
      { label: 'Studio Mode: Enhance', sub: 'Tab', run: () => { applyUiMode('studio'); switchTab('enhance'); } },
      { label: 'Studio Mode: Models', sub: 'Tab', run: () => { applyUiMode('studio'); switchTab('models'); } },
      { label: 'Studio Mode: Gallery', sub: 'Tab', run: () => { applyUiMode('studio'); switchTab('gallery'); } },
      { label: 'Toggle Dark / Light Theme', sub: 'Appearance', run: () => applyTheme(state.theme === 'dark' ? 'light' : 'dark') },
      { label: 'Toggle Hover Explanations', sub: '⌘/', run: () => window.dispatchEvent(new KeyboardEvent('keydown', { key: '/', metaKey: true, bubbles: true })) },
      { label: 'Free RAM Now (Offload LLM)', sub: 'System', run: () => api('/api/omlx/offload', { method: 'POST' }).then(() => { refreshStatus(); toast('LLM RAM freed.', 'ok'); }) },
      { label: 'Reclaim Temp Cache', sub: 'Storage', run: () => $('sys-reclaim-btn')?.click() },
      { label: 'Offline Privacy Self-Audit', sub: 'Security', run: () => $('sys-audit-btn')?.click() },
      { label: 'Clean Partial Downloads', sub: 'Storage', run: () => $('sys-clean-incomplete-btn')?.click() },
      { label: 'Copy Sanitized Diagnostics', sub: 'Support', run: () => $('sys-copy-diag-btn')?.click() },
      { label: 'Export Workspace Backup', sub: 'Backup', run: () => $('sys-export-ws-btn')?.click() },
      { label: 'Stop Active Render', sub: '⌘.', run: () => killActiveJob(false) }
    ];
  }
  function renderCommandList() {
    const q = ($('cmd-input')?.value || '').trim().toLowerCase();
    const all = getCommandEntries();
    _cmdFiltered = q ? all.filter((c) => `${c.label} ${c.sub}`.toLowerCase().includes(q)) : all;
    if (_cmdActiveIdx >= _cmdFiltered.length) _cmdActiveIdx = 0;
    const host = $('cmd-list');
    if (!host) return;
    host.innerHTML = _cmdFiltered.map((c, i) => `
      <button type="button" class="cmd-item${i === _cmdActiveIdx ? ' is-active' : ''}" data-cmd-idx="${i}">
        <span>${escapeHtml(c.label)}</span>
        <span class="cmd-item-sub">${escapeHtml(c.sub)}</span>
      </button>
    `).join('') || '<div class="cmd-item muted">No matching commands</div>';
    host.querySelectorAll('[data-cmd-idx]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const entry = _cmdFiltered[Number(btn.dataset.cmdIdx)];
        $('cmd-palette-modal')?.classList.add('hidden');
        if (entry) entry.run();
      });
    });
  }
  function toggleCommandPalette() {
    const modal = $('cmd-palette-modal');
    if (!modal) return;
    const opening = modal.classList.contains('hidden');
    modal.classList.toggle('hidden', !opening);
    if (opening) {
      $('cmd-input').value = '';
      _cmdActiveIdx = 0;
      renderCommandList();
      setTimeout(() => $('cmd-input')?.focus(), 0);
    }
  }
  window.toggleCommandPalette = toggleCommandPalette;

  async function revealInFinder(path) {
    if (!path) return;
    try {
      await api('/api/outputs/reveal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path })
      });
    } catch (err) {
      toast(`Could not reveal file: ${err.message}`, 'danger');
    }
  }

  async function copyImageToClipboard(url) {
    if (!url) return;
    try {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const pngBlob = blob.type === 'image/png' ? blob : await new Promise((resolve, reject) => {
        const img = new Image();
        // Object URLs pin their blob until revoked; release it once the image is
        // decoded (onload, after drawImage) or fails (onerror) so repeated
        // clipboard copies don't leak memory for the page lifetime.
        const objUrl = URL.createObjectURL(blob);
        img.onload = () => {
          const c = document.createElement('canvas');
          c.width = img.naturalWidth;
          c.height = img.naturalHeight;
          c.getContext('2d').drawImage(img, 0, 0);
          URL.revokeObjectURL(objUrl);
          c.toBlob((b) => (b ? resolve(b) : reject(new Error('PNG conversion failed'))), 'image/png');
        };
        img.onerror = () => {
          URL.revokeObjectURL(objUrl);
          reject(new Error('Image load failed'));
        };
        img.src = objUrl;
      });
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': pngBlob })]);
      toast('Image copied to clipboard.', 'ok');
    } catch (err) {
      toast(`Copy image failed: ${err.message}`, 'danger');
    }
  }

  async function copyTextToClipboard(text, label = 'Prompt') {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      toast(`${label} copied.`, 'ok');
    } catch (err) {
      toast(`Copy failed: ${err.message}`, 'danger');
    }
  }

  async function refreshCustomPresets() {
    try {
      const d = await api('/api/presets/custom');
      state.customPresets = Array.isArray(d.presets) ? d.presets : [];
      renderCustomLooks();
    } catch {}
  }

  function renderCustomLooks() {
    const host = $('smp-my-looks');
    if (!host) return;
    host.innerHTML = state.customPresets.map((p) => `
      <span class="smp-look-pill${state.smpPicLook === p.style_prompt ? ' active' : ''}" data-look-id="${escapeHtml(p.id)}" data-look-style="${escapeHtml(p.style_prompt)}" role="button" tabindex="0">
        <span>${escapeHtml(p.name)}</span>
        <button class="smp-look-del" type="button" data-look-del="${escapeHtml(p.id)}" title="Delete look" aria-label="Delete ${escapeHtml(p.name)}">&times;</button>
      </span>
    `).join('');
    host.querySelectorAll('.smp-look-pill').forEach((pill) => {
      const select = () => {
        document.querySelectorAll('#smp-pic-looks button').forEach((x) => x.classList.remove('active'));
        state.smpPicLook = pill.dataset.lookStyle || state.smpPicLook;
        renderCustomLooks();
      };
      pill.addEventListener('click', (e) => {
        if (e.target.closest('[data-look-del]')) return;
        select();
      });
      pill.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(); }
      });
    });
    host.querySelectorAll('[data-look-del]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        try {
          const d = await api(`/api/presets/custom/${encodeURIComponent(btn.dataset.lookDel)}`, { method: 'DELETE' });
          state.customPresets = Array.isArray(d.presets) ? d.presets : [];
          renderCustomLooks();
          toast('Look removed.');
        } catch (err) { toast(`Delete failed: ${err.message}`, 'danger'); }
      });
    });
  }

  function openCompareModal(itemA, itemB) {
    if (!itemA || !itemB) return;
    const setSide = (prefix, it) => {
      $(`cmp-${prefix}-label`).textContent = it.prompt ? it.prompt.slice(0, 60) : simpleItemKind(it);
      $(`cmp-${prefix}-img`).src = it.media_type === 'world_3d' ? (it.source_url || '') : (it.output_url || '');
      const parts = [simpleItemKind(it)];
      if (it.model) parts.push(shortModelName(it.model));
      if (it.width && it.height) parts.push(`${it.width}×${it.height}`);
      if (it.file_size_mb != null) parts.push(`${it.file_size_mb} MB`);
      if (it.seed != null) parts.push(`seed ${it.seed}`);
      $(`cmp-${prefix}-meta`).textContent = parts.join(' · ');
    };
    setSide('a', itemA);
    setSide('b', itemB);
    $('compare-modal').classList.remove('hidden');
  }

  async function triggerDownloadModel(repoId, boxKey = null) {
    if (!repoId) return;
    const entry = state.models.find((m) => m.id === repoId || m.repo_id === repoId);
    if (entry && entry.gated && !state.hfTokenPresent) {
      state.pendingGatedDownload = { repoId, boxKey };
      $('hf-token-err')?.classList.add('hidden');
      $('hf-token-input').value = '';
      $('hf-token-modal').classList.remove('hidden');
      $('hf-token-input').focus();
      return;
    }
    const allowed = await confirmOnlineAction({
      action: `Download model ${repoId}`,
      target: 'huggingface.co'
    });
    if (!allowed) return;
    state.activeDownload = {
      key: boxKey,
      repoId,
      engine: null,
      status: 'running',
      pct: 2,
      phase: 'Starting download…',
      speed: '--',
      transferred: '',
      etaSec: null,
      error: ''
    };
    renderSimpleDownloadProgress();
    try {
      const res = await api('/api/download', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_id: repoId, allow_online_once: true })
      });
      handleJobSubmission(res, `Downloading ${repoId}...`, () => {
        toast(`Downloaded ${repoId}`, 'ok');
      });
    } catch (err) {
      if (state.activeDownload) {
        state.activeDownload.status = 'error';
        state.activeDownload.error = err.message;
        renderSimpleDownloadProgress();
      }
      toast(`Download failed: ${err.message}`, 'danger');
    }
  }

  async function inspectItem(item, targetQaKey) {
    if (!item) return;
    toast('Running local LLM inspection...');
    try {
      const qa = await api('/api/qwen/inspect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ media_path: item.output_path, original_prompt: item.prompt || '' })
      });
      state[targetQaKey] = qa;
      if (targetQaKey === 'imgQa') renderImageStageAndStrip();
      else renderVideoStageAndStrip();
      toast('Inspection complete.', 'ok');
    } catch (err) {
      toast(`Inspect failed: ${err.message}`, 'danger');
    }
  }

  /* ---------------- VIEW 1: EASY ---------------- */
  function setEasyMode(mode) {
    if (!VALID_EASY.includes(mode)) mode = 'image';
    state.easyMode = mode;
    LS.set('studio_easy_mode', mode);
    state.easyConfirmDelId = null;

    document.querySelectorAll('#easy-mode-group .easy-mode-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.easyMode === mode);
    });

    const isI2V = mode === 'i2v';
    $('easy-upload-section').classList.toggle('hidden', !isI2V);

    if (mode === 'image') {
      $('easy-prompt-label').textContent = 'What image do you want to make?';
      $('easy-prompt').placeholder = 'Example: A cozy cabin in snowy mountains at sunset...';
      $('easy-go-btn').textContent = 'Make Image';
    } else if (mode === 'video') {
      $('easy-prompt-label').textContent = 'What video do you want to make?';
      $('easy-prompt').placeholder = 'Example: Ocean waves crashing softly on dark sand at dusk...';
      $('easy-go-btn').textContent = 'Make Video';
    } else {
      $('easy-prompt-label').textContent = 'How should this photo move? (optional)';
      $('easy-prompt').placeholder = 'Leave blank and we will animate it naturally...';
      $('easy-go-btn').textContent = 'Make Video from Image';
    }

    renderEasyUploadState();
    renderEasyAutoLine();
    renderEasyStageAndStrip();
  }

  function renderEasyUploadState() {
    const has = !!state.easyFramePath;
    $('easy-dropzone').classList.toggle('hidden', has);
    $('easy-source-card').classList.toggle('hidden', !has);
    if (has) {
      $('easy-source-img').src = state.easyFrameUrl || thumbUrl('/outputs/' + state.easyFramePath.split('/outputs/').pop(), 200);
      $('easy-source-name').textContent = state.easyFrameName || 'photo.png';
      $('easy-source-meta').textContent = state.easyFrameMeta || 'Ready';
    }
  }

  function renderEasyAutoLine() {
    const line = $('easy-auto-line');
    const txt = $('easy-auto-text');
    const badge = $('easy-auto-badge');
    const actWrap = $('easy-auto-action-wrap');

    const best = pickBestModel(state.easyMode);
    line.className = 'easy-auto-line';
    badge.classList.add('hidden');
    actWrap.classList.add('hidden');
    actWrap.innerHTML = '';

    if (!best) {
      line.classList.add('is-missing');
      const rec = pickRecommendedUncached(state.easyMode);
      txt.textContent = `No local model ready for ${state.easyMode === 'image' ? 'images' : 'video'}.`;
      if (rec) {
        actWrap.classList.remove('hidden');
        actWrap.innerHTML = `<button class="btn btn-sm btn-primary btn-full" type="button" id="easy-dl-rec-btn">Download Recommended Model</button>`;
        $('easy-dl-rec-btn').addEventListener('click', () => triggerDownloadModel(rec.repo_id));
      }
      return;
    }

    const sName = shortModelName(best.id);
    if (best.unfiltered) {
      line.classList.add('is-unfiltered');
      txt.textContent = `Auto: ${sName}`;
      badge.classList.remove('hidden');
    } else {
      txt.textContent = `Using ${sName} · No uncensored ${state.easyMode === 'image' ? 'image' : 'video'} model cached yet`;
      actWrap.classList.remove('hidden');
      actWrap.innerHTML = `<button class="btn-link" type="button" id="easy-get-unf-btn">Get Uncensored</button>`;
      $('easy-get-unf-btn').addEventListener('click', () => {
        state.modelsUnfilteredOnly = true;
        state.modelsStatus = 'all';
        $('models-unf-toggle').classList.add('btn-active-filter');
        document.querySelectorAll('#models-status-seg button').forEach((b) => b.classList.toggle('active', b.dataset.status === 'all'));
        $('models-cat-select').value = state.easyMode === 'image' ? 'unfiltered' : 'unfiltered_video';
        switchTab('models');
      });
    }
  }

  function renderEasyStageAndStrip() {
    const wantVideo = state.easyMode !== 'image';
    const items = state.history.filter((h) => wantVideo ? h.media_type === 'video' : h.media_type === 'image');
    if (!items.some((x) => x.id === state.easySelectedId)) {
      state.easySelectedId = items[0]?.id || null;
    }
    const item = items.find((x) => x.id === state.easySelectedId) || null;
    const frame = $('easy-stage-frame');
    const acts = $('easy-stage-actions');

    if (!item) {
      frame.classList.add('is-empty');
      frame.innerHTML = `<div class="stage-empty">${wantVideo ? 'No videos yet. Write what you want and click Make Video.' : 'No images yet. Write what you want and click Make Image.'}</div>`;
      $('easy-stage-badge').textContent = 'READY';
      $('easy-stage-meta').textContent = 'Best settings automatic';
      acts.innerHTML = '';
    } else {
      frame.classList.remove('is-empty');
      $('easy-stage-badge').textContent = wantVideo ? 'VIDEO' : 'IMAGE';
      $('easy-stage-meta').textContent = `${item.width || '--'}×${item.height || '--'} · ${fmtTime(item.render_time_sec)}`;

      if (wantVideo) {
        frame.innerHTML = `<video src="${escapeHtml(item.output_url)}" controls preload="metadata" playsinline></video>`;
        acts.innerHTML = `
          <a class="btn btn-sm" href="${escapeHtml(item.output_url)}" download>Download</a>
          <button class="btn btn-sm" type="button" id="easy-act-expand">Expand</button>
          <button class="btn btn-sm ${state.easyConfirmDelId === item.id ? 'btn-danger-solid' : 'btn-danger'}" type="button" id="easy-act-del">${state.easyConfirmDelId === item.id ? 'Confirm?' : 'Delete'}</button>
        `;
      } else {
        frame.innerHTML = `<img src="${escapeHtml(item.output_url)}" class="clickable" alt="${escapeHtml(item.prompt || '')}" />`;
        frame.querySelector('img')?.addEventListener('click', () => openLightbox(items, item.id));
        acts.innerHTML = `
          <button class="btn btn-sm btn-primary" type="button" id="easy-act-animate">Animate This</button>
          <button class="btn btn-sm" type="button" id="easy-act-scene">Use in Scene</button>
          <button class="btn btn-sm" type="button" id="easy-act-3d">Make 3D</button>
          <button class="btn btn-sm" type="button" id="easy-act-enhance">Enhance</button>
          <a class="btn btn-sm" href="${escapeHtml(item.output_url)}" download>Download</a>
          <button class="btn btn-sm" type="button" id="easy-act-expand">Expand</button>
          <button class="btn btn-sm ${state.easyConfirmDelId === item.id ? 'btn-danger-solid' : 'btn-danger'}" type="button" id="easy-act-del">${state.easyConfirmDelId === item.id ? 'Confirm?' : 'Delete'}</button>
        `;
        $('easy-act-animate')?.addEventListener('click', () => sendItemToEasyI2V(item));
        $('easy-act-scene')?.addEventListener('click', () => sendItemToSceneAnchor(item));
        $('easy-act-3d')?.addEventListener('click', () => sendItemToWorld3D(item));
        $('easy-act-enhance')?.addEventListener('click', () => sendItemToEnhance(item));
      }

      $('easy-act-expand')?.addEventListener('click', () => openLightbox(items, item.id));
      $('easy-act-del')?.addEventListener('click', () => {
        if (state.easyConfirmDelId !== item.id) {
          state.easyConfirmDelId = item.id;
          renderEasyStageAndStrip();
          setTimeout(() => {
            if (state.easyConfirmDelId === item.id) { state.easyConfirmDelId = null; if (state.tab === 'easy') renderEasyStageAndStrip(); }
          }, 3500);
          return;
        }
        state.easyConfirmDelId = null;
        deleteHistoryItem(item.id);
      });
    }

    const strip = $('easy-strip');
    strip.innerHTML = renderFilmstripHtml(
      items,
      state.easySelectedId,
      (x) => `${x.width || '--'}×${x.height || '--'}`,
      'easy-pick'
    );
    strip.querySelectorAll('[data-easy-pick]').forEach((b) => {
      b.addEventListener('click', () => {
        state.easySelectedId = b.dataset.easyPick;
        state.easyConfirmDelId = null;
        renderEasyStageAndStrip();
      });
    });
  }

  function renderEasyAll() {
    setEasyMode(state.easyMode);
  }

  function sendItemToEasyI2V(item) {
    state.easyFramePath = item.output_path;
    state.easyFrameUrl = thumbUrl(item.output_url, 240);
    state.easyFrameName = item.output_path.split('/').pop();
    state.easyFrameMeta = `${item.width || '--'}×${item.height || '--'}`;
    setEasyMode('i2v');
    switchTab('easy');
    toast('Loaded image for animation.', 'ok');
  }

  async function runEasyGenerate() {
    const mode = state.easyMode;
    const best = pickBestModel(mode);
    if (!best) {
      toast('No model is downloaded for this mode yet.', 'danger');
      return;
    }
    let prompt = $('easy-prompt').value.trim();

    if (mode === 'i2v' && !state.easyFramePath) {
      toast('Choose a photo first.', 'danger');
      return;
    }
    if (mode !== 'i2v' && !prompt) {
      toast('Type what you want to make first.', 'danger');
      $('easy-prompt').focus();
      return;
    }

    try {
      if (mode === 'image') {
        if (state.omlxOnline) {
          try {
            const e = await api('/api/enhance', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ raw_prompt: prompt, media_type: 'image', sync_audio: false, preset_id: 'img_auto' })
            });
            if (e.enhanced_prompt) prompt = e.enhanced_prompt;
          } catch {}
        }
        const res = await api('/api/generate/image', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ prompt, model: best.id, draft_preview: false, input_image: '' })
        });
        handleJobSubmission(res, `Making image (${shortModelName(best.id)})...`, () => {
          const newest = state.history.find((h) => h.media_type === 'image');
          if (newest) state.easySelectedId = newest.id;
          renderEasyStageAndStrip();
        });
      } else if (mode === 'video') {
        if (state.omlxOnline) {
          try {
            const e = await api('/api/enhance', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ raw_prompt: prompt, media_type: 'video', sync_audio: !!best.supports_audio, preset_id: 'auto' })
            });
            if (e.enhanced_prompt) prompt = e.enhanced_prompt;
          } catch {}
        }
        const res = await api('/api/generate/video', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ prompt, model: best.id, frames: 97, sync_audio: !!best.supports_audio, draft_preview: false, image_path: '' })
        });
        handleJobSubmission(res, `Making video (${shortModelName(best.id)})...`, () => {
          const newest = state.history.find((h) => h.media_type === 'video');
          if (newest) state.easySelectedId = newest.id;
          renderEasyStageAndStrip();
        });
      } else {
        if (!prompt) {
          if (state.omlxOnline) {
            try {
              const m = await api('/api/qwen/i2v-motion', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ image_path: state.easyFramePath, user_hint: '', sync_audio: !!best.supports_audio })
              });
              prompt = m.motion_prompt || m.prompt || '';
            } catch {}
          }
          if (!prompt) prompt = 'Subtle natural cinematic motion with gentle camera drift';
        } else if (state.omlxOnline) {
          try {
            const e = await api('/api/enhance', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ raw_prompt: prompt, media_type: 'i2v', sync_audio: !!best.supports_audio, preset_id: 'auto' })
            });
            if (e.enhanced_prompt) prompt = e.enhanced_prompt;
          } catch {}
        }
        const res = await api('/api/generate/video', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ prompt, model: best.id, frames: 97, sync_audio: !!best.supports_audio, draft_preview: false, image_path: state.easyFramePath })
        });
        handleJobSubmission(res, `Animating photo (${shortModelName(best.id)})...`, () => {
          const newest = state.history.find((h) => h.media_type === 'video');
          if (newest) state.easySelectedId = newest.id;
          renderEasyStageAndStrip();
        });
      }
    } catch (err) {
      toast(`Failed to start: ${err.message}`, 'danger');
    }
  }

  /* ---------------- VIEW 2: IMAGE ---------------- */
  function populateImageSelects() {
    const sel = $('img-model-select');
    const prev = sel.value;
    const checkpoints = sortModelsForSelect(
      state.models.filter((m) => m.role === 'checkpoint' && (m.supports_t2i || m.category === 'image' || m.category === 'unfiltered')),
      false
    );
    sel.innerHTML = checkpoints.map((m) => `<option value="${escapeHtml(m.id)}">${escapeHtml(formatModelOptionLabel(m))}</option>`).join('');
    if (prev && checkpoints.some((m) => m.id === prev)) sel.value = prev;
    else if (checkpoints.length) sel.value = checkpoints[0].id;

    const loras = sortModelsForSelect(
      state.models.filter((m) => m.role === 'lora' && (m.category === 'lora' && !/wan|ltx/i.test(m.family || ''))),
      false
    );
    const lSel = $('img-lora-select');
    const lPrev = lSel.value;
    lSel.innerHTML = '<option value="">None</option>' + loras.map((l) => `<option value="${escapeHtml(l.id)}">${escapeHtml(formatModelOptionLabel(l))}</option>`).join('');
    if (lPrev && loras.some((l) => l.id === lPrev)) lSel.value = lPrev;

    syncImageModelMeta();
  }

  function syncImageModelMeta() {
    const m = modelById($('img-model-select').value);
    const tag = $('img-model-tag');
    const dlRow = $('img-dl-row');
    if (!m) { tag.textContent = '--'; dlRow.classList.add('hidden'); return; }

    const parts = [];
    if (m.unfiltered) parts.push('UNFILTERED');
    parts.push(m.downloaded ? (m.disk_size_human || 'CACHED') : 'NOT CACHED');
    if (m.hw_fit === 'recommended') parts.push('FIT');
    tag.textContent = parts.join(' · ');
    tag.className = 'tag ' + (m.downloaded ? (m.unfiltered ? 'ok' : 'strong') : 'signal');
    dlRow.classList.toggle('hidden', !!m.downloaded);

    const defSteps = state.imgQuality === 'draft' ? (m.default_steps_draft || 4) : (m.default_steps_hq || 9);
    $('img-steps').value = String(defSteps);
    $('img-steps-val').textContent = String(defSteps);
    syncRangeFill($('img-steps'));
  }

  function applyLevelToggle(group, isPro) {
    const segId = group === 'image' ? 'img-level-seg' : 'vid-level-seg';
    document.querySelectorAll(`#${segId} button`).forEach((b) => {
      b.classList.toggle('active', (b.dataset.level === 'pro') === isPro);
    });
    document.querySelectorAll(`.acc[data-acc-group="${group}"]`).forEach((acc) => {
      acc.classList.toggle('open', isPro);
    });
  }

  function renderImageStageAndStrip() {
    const items = state.history.filter((h) => h.media_type === 'image');
    if (!items.some((x) => x.id === state.imgSelectedId)) {
      state.imgSelectedId = items[0]?.id || null;
    }
    const item = items.find((x) => x.id === state.imgSelectedId) || null;
    const frame = $('img-stage-frame');
    const acts = $('img-stage-actions');

    if (!item) {
      frame.classList.add('is-empty');
      frame.innerHTML = '<div class="stage-empty">Generate an image or pick one from Recent below.</div>';
      $('img-stage-badge').textContent = 'IMAGE';
      $('img-stage-meta').textContent = 'Ready';
      acts.innerHTML = '';
    } else {
      frame.classList.remove('is-empty');
      $('img-stage-badge').textContent = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width || '--'}×${item.height || '--'}`;
      $('img-stage-meta').textContent = `${shortModelName(item.model)} · Seed ${item.seed ?? '--'} · ${fmtTime(item.render_time_sec)}`;
      frame.innerHTML = `<img src="${escapeHtml(item.output_url)}" class="clickable" alt="${escapeHtml(item.prompt || '')}" />`;
      frame.querySelector('img')?.addEventListener('click', () => openLightbox(items, item.id));

      acts.innerHTML = `
        ${item.draft_preview ? '<button class="btn btn-sm btn-primary" type="button" id="img-act-hq">Render HQ</button>' : ''}
        <button class="btn btn-sm" type="button" id="img-act-scene">Use in Scene</button>
        <button class="btn btn-sm" type="button" id="img-act-3d">Make 3D</button>
        <button class="btn btn-sm" type="button" id="img-act-enh">Enhance</button>
        <button class="btn btn-sm" type="button" id="img-act-anim">Animate</button>
        <button class="btn btn-sm" type="button" id="img-act-inspect">Inspect</button>
        <button class="btn btn-sm" type="button" id="img-act-expand">Expand</button>
        <a class="btn btn-sm" href="${escapeHtml(item.output_url)}" download>Download</a>
      `;
      $('img-act-hq')?.addEventListener('click', () => promoteToHQ(item));
      $('img-act-scene')?.addEventListener('click', () => sendItemToSceneAnchor(item));
      $('img-act-3d')?.addEventListener('click', () => sendItemToWorld3D(item));
      $('img-act-enh')?.addEventListener('click', () => sendItemToEnhance(item));
      $('img-act-anim')?.addEventListener('click', () => sendItemToVideoI2V(item));
      $('img-act-inspect')?.addEventListener('click', () => inspectItem(item, 'imgQa'));
      $('img-act-expand')?.addEventListener('click', () => openLightbox(items, item.id));
    }

    renderQaBox(
      $('img-qa-wrap'),
      state.imgQa,
      (rp) => { $('img-prompt').value = rp; state.imgQa = null; renderImageStageAndStrip(); toast('Refined prompt applied.', 'ok'); },
      () => { state.imgQa = null; renderImageStageAndStrip(); }
    );

    const strip = $('img-strip');
    strip.innerHTML = renderFilmstripHtml(
      items,
      state.imgSelectedId,
      (x) => `${x.width || '--'}×${x.height || '--'} · ${x.draft_preview ? 'DRAFT' : 'HQ'}`,
      'img-pick'
    );
    strip.querySelectorAll('[data-img-pick]').forEach((b) => {
      b.addEventListener('click', () => {
        state.imgSelectedId = b.dataset.imgPick;
        state.imgQa = null;
        renderImageStageAndStrip();
      });
    });
  }

  function renderImageAll() {
    applyLevelToggle('image', state.imgPro);
    syncImageModelMeta();
    renderImageStageAndStrip();
  }

  async function runImageGenerate() {
    const prompt = $('img-prompt').value.trim();
    if (!prompt) { toast('Enter a prompt first.', 'danger'); $('img-prompt').focus(); return; }
    const modelId = $('img-model-select').value;
    const m = modelById(modelId);
    if (!m || !m.downloaded) { toast('Download this model first.', 'danger'); return; }

    const rawSeed = parseInt($('img-seed').value, 10);
    const seed = Number.isFinite(rawSeed) && rawSeed >= 0 ? rawSeed : -1;
    const steps = parseInt($('img-steps').value, 10) || 4;
    const lora = $('img-lora-select').value || '';
    const loraScale = parseFloat($('img-lora-scale').value) || 0.7;
    const imageStrength = parseFloat($('img-strength').value) || 0.75;
    const guidanceRaw = parseFloat($('img-guidance').value);
    const guidance = Number.isFinite(guidanceRaw) && guidanceRaw > 0 ? guidanceRaw : 0;
    const [width, height] = getImageTargetDims();
    const count = Math.max(1, state.imgBatch || 1);

    const jobLabel = `Generating image (${shortModelName(modelId)})...`;
    const onBatchImageDone = () => {
      const newest = state.history.find((h) => h.media_type === 'image');
      if (newest) state.imgSelectedId = newest.id;
      renderImageStageAndStrip();
    };

    try {
      let queuedCount = 0;
      const startedJobIds = [];
      for (let i = 0; i < count; i++) {
        const res = await api('/api/generate/image', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            prompt,
            model: modelId,
            lora,
            lora_scale: loraScale,
            draft_preview: state.imgQuality === 'draft',
            width,
            height,
            steps,
            seed: seed >= 0 ? seed + i : -1,
            input_image: state.imgI2IPath || '',
            image_strength: imageStrength,
            guidance,
            real_camera_finish: !!state.imgCameraFinish
          })
        });
        if (res.queued) {
          queuedCount += 1;
          if (res.job_id) watchQueuedJob(res.job_id, jobLabel, onBatchImageDone);
        } else if (res.job_id) {
          startedJobIds.push(res.job_id);
        }
      }
      // Worker is serial: attach only the last started job. Its completion
      // refreshes history, so earlier batch items are already reflected.
      if (startedJobIds.length) {
        attachJobStream(startedJobIds[startedJobIds.length - 1], jobLabel, onBatchImageDone);
      }
      if (queuedCount > 0) {
        toast(count > 1 ? `Submitted ${count} images (${queuedCount} queued).` : `Queued (#${queuedCount}): ${shortModelName(modelId)}`, 'ok');
        refreshStatus();
      }
    } catch (err) {
      toast(`Image render failed: ${err.message}`, 'danger');
    }
  }

  /* ---------------- VIEW 3: VIDEO ---------------- */
  function populateVideoSelects() {
    const sel = $('vid-model-select');
    const prev = sel.value;
    const checkpoints = sortModelsForSelect(
      state.models.filter((m) => m.role === 'checkpoint' && (m.supports_t2v || m.supports_i2v)),
      true
    );
    sel.innerHTML = checkpoints.map((m) => `<option value="${escapeHtml(m.id)}">${escapeHtml(formatModelOptionLabel(m))}</option>`).join('');
    if (prev && checkpoints.some((m) => m.id === prev)) sel.value = prev;
    else if (checkpoints.length) sel.value = checkpoints[0].id;

    const loras = sortModelsForSelect(
      state.models.filter((m) => m.role === 'lora' && /wan|ltx|minimax/i.test((m.family || '') + ' ' + (m.name || ''))),
      true
    );
    const lSel = $('vid-lora-select');
    const lPrev = lSel.value;
    lSel.innerHTML = '<option value="">None</option>' + loras.map((l) => `<option value="${escapeHtml(l.id)}">${escapeHtml(formatModelOptionLabel(l))}</option>`).join('');
    if (lPrev && loras.some((l) => l.id === lPrev)) lSel.value = lPrev;

    syncVideoModelMeta();
  }

  function syncVideoModelMeta() {
    const m = modelById($('vid-model-select').value);
    const tag = $('vid-model-tag');
    const dlRow = $('vid-dl-row');
    const audioRow = $('vid-audio-row');

    if (!m) { tag.textContent = '--'; dlRow.classList.add('hidden'); return; }
    const parts = [];
    if (m.unfiltered) parts.push('UNFILTERED');
    if (m.supports_audio) parts.push('AUDIO');
    parts.push(m.downloaded ? (m.disk_size_human || 'CACHED') : 'NOT CACHED');
    tag.textContent = parts.join(' · ');
    tag.className = 'tag ' + (m.downloaded ? (m.unfiltered ? 'ok' : 'strong') : 'signal');
    dlRow.classList.toggle('hidden', !!m.downloaded);

    const canAudio = !!m.supports_audio;
    audioRow.classList.toggle('disabled', !canAudio);
    state.vidAudio = canAudio ? state.vidAudio : false;
    if (canAudio && audioRow.dataset.userOff !== '1') state.vidAudio = true;
    renderVidAudioCheckbox();
  }

  function renderVidAudioCheckbox() {
    const box = $('vid-audio-box');
    box.classList.toggle('checked', state.vidAudio);
    $('vid-audio-row').setAttribute('aria-checked', String(state.vidAudio));
    box.innerHTML = state.vidAudio ? '<svg class="ico ico-sm" viewBox="0 0 12 12"><path d="M2 6l3 3 5-6" stroke-width="1.8"/></svg>' : '';
  }

  function sendItemToVideoI2V(item) {
    state.vidI2VPath = item.output_path;
    $('vid-i2v-drop').classList.add('hidden');
    $('vid-i2v-card').classList.remove('hidden');
    $('vid-i2v-thumb').src = thumbUrl(item.output_url, 200);
    $('vid-i2v-name').textContent = item.output_path.split('/').pop();
    $('vid-i2v-meta').textContent = `${item.width || '--'}×${item.height || '--'}`;
    state.vidPro = true;
    LS.set('studio_vid_pro', '1');
    switchTab('video');
    toast('Loaded image as Video I2V keyframe.', 'ok');
  }

  function renderVideoStageAndStrip() {
    const items = state.history.filter((h) => h.media_type === 'video');
    if (!items.some((x) => x.id === state.vidSelectedId)) {
      state.vidSelectedId = items[0]?.id || null;
    }
    const item = items.find((x) => x.id === state.vidSelectedId) || null;
    const frame = $('vid-stage-frame');
    const acts = $('vid-stage-actions');

    if (!item) {
      frame.classList.add('is-empty');
      frame.innerHTML = '<div class="stage-empty">Generate a video or pick one from Recent below.</div>';
      $('vid-stage-badge').textContent = 'VIDEO';
      $('vid-stage-meta').textContent = 'Ready';
      acts.innerHTML = '';
    } else {
      frame.classList.remove('is-empty');
      const dur = item.frames ? `${((item.frames - 1) / (item.fps || 24)).toFixed(1)}s` : '';
      $('vid-stage-badge').textContent = `${item.draft_preview ? 'DRAFT' : 'HQ'} · ${item.width || '--'}×${item.height || '--'}`;
      $('vid-stage-meta').textContent = `${shortModelName(item.model)}${dur ? ' · ' + dur : ''} · ${fmtTime(item.render_time_sec)}`;
      frame.innerHTML = `<video src="${escapeHtml(item.output_url)}" controls preload="metadata" playsinline></video>`;

      acts.innerHTML = `
        ${item.draft_preview ? '<button class="btn btn-sm btn-primary" type="button" id="vid-act-hq">Render HQ</button>' : ''}
        <button class="btn btn-sm" type="button" id="vid-act-inspect">Inspect</button>
        <button class="btn btn-sm" type="button" id="vid-act-expand">Expand</button>
        <a class="btn btn-sm" href="${escapeHtml(item.output_url)}" download>Download</a>
      `;
      $('vid-act-hq')?.addEventListener('click', () => promoteToHQ(item));
      $('vid-act-inspect')?.addEventListener('click', () => inspectItem(item, 'vidQa'));
      $('vid-act-expand')?.addEventListener('click', () => openLightbox(items, item.id));
    }

    renderQaBox(
      $('vid-qa-wrap'),
      state.vidQa,
      (rp) => { $('vid-prompt').value = rp; state.vidQa = null; renderVideoStageAndStrip(); toast('Refined motion prompt applied.', 'ok'); },
      () => { state.vidQa = null; renderVideoStageAndStrip(); }
    );

    const strip = $('vid-strip');
    strip.innerHTML = renderFilmstripHtml(
      items,
      state.vidSelectedId,
      (x) => `${x.width || '--'}×${x.height || '--'} · ${x.draft_preview ? 'DRAFT' : 'HQ'}`,
      'vid-pick'
    );
    strip.querySelectorAll('[data-vid-pick]').forEach((b) => {
      b.addEventListener('click', () => {
        state.vidSelectedId = b.dataset.vidPick;
        state.vidQa = null;
        renderVideoStageAndStrip();
      });
    });
  }

  function renderVideoAll() {
    applyLevelToggle('video', state.vidPro);
    syncVideoModelMeta();
    renderVideoStageAndStrip();
  }

  function renderVidUploadedVideoCard() {
    const card = $('vid-uploaded-video-card');
    if (!card) return;
    const uv = state.vidUploadedVideo;
    if (!uv) {
      card.classList.add('hidden');
      return;
    }
    card.classList.remove('hidden');
    const thumb = $('vid-uploaded-video-thumb');
    if (thumb) thumb.src = (uv.action === 'first' ? uv.first_frame_url : uv.last_frame_url) || '';
    $('vid-uploaded-video-name').textContent = uv.original_name || uv.filename || 'video.mp4';
    const modeLbl = uv.action === 'extend' ? 'Extend clip' : (uv.action === 'first' ? '1st frame I2V' : 'Last frame I2V');
    $('vid-uploaded-video-meta').textContent = `${uv.width}×${uv.height}${uv.duration_sec ? ` · ${uv.duration_sec}s` : ''} · ${modeLbl}`;
    $('vid-uv-extend-btn')?.classList.toggle('btn-primary', uv.action === 'extend');
    $('vid-uv-first-btn')?.classList.toggle('btn-primary', uv.action === 'first');
    $('vid-uv-last-btn')?.classList.toggle('btn-primary', uv.action === 'last');
  }

  function setVidUploadedVideoAction(action) {
    const uv = state.vidUploadedVideo;
    if (!uv) return;
    uv.action = action;
    if (action === 'first' || action === 'last') {
      state.vidI2VPath = action === 'first' ? uv.first_frame_path : uv.last_frame_path;
      const url = action === 'first' ? uv.first_frame_url : uv.last_frame_url;
      $('vid-i2v-drop').classList.add('hidden');
      $('vid-i2v-card').classList.remove('hidden');
      $('vid-i2v-thumb').src = url;
      $('vid-i2v-name').textContent = `${uv.original_name || uv.filename} (${action})`;
      $('vid-i2v-meta').textContent = `${uv.width}×${uv.height}`;
      updateVideoResReadout();
    }
    renderVidUploadedVideoCard();
  }

  async function runVideoGenerate() {
    const uv = state.vidUploadedVideo;
    const isExtend = !!(uv && uv.action === 'extend' && uv.video_path);
    const prompt = $('vid-prompt').value.trim() || (isExtend ? 'Continue the scene smoothly with natural motion' : '');
    if (!prompt) { toast('Enter a video or motion prompt first.', 'danger'); $('vid-prompt').focus(); return; }
    const modelId = $('vid-model-select').value;
    const m = modelById(modelId);
    if (!m || !m.downloaded) { toast('Download this model first.', 'danger'); return; }

    const rawSeed = parseInt($('vid-seed').value, 10);
    const seed = Number.isFinite(rawSeed) && rawSeed >= 0 ? rawSeed : -1;
    const frames = parseInt($('vid-frames').value, 10) || 97;
    const strength = parseFloat($('vid-strength').value) || 0.75;
    const lora = $('vid-lora-select').value || '';
    const loraScale = parseFloat($('vid-lora-scale').value) || 0.8;
    const [width, height] = getVideoTargetDims();

    try {
      let res;
      let jobLabel;
      if (isExtend) {
        const extSec = Math.max(1.0, Math.min(8.0, (frames - 1) / 24));
        res = await api('/api/generate/video-extend', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            video_path: uv.video_path,
            prompt,
            model: modelId,
            sync_audio: !!state.vidAudio && !!m.supports_audio,
            draft_preview: state.vidQuality === 'draft',
            extend_sec: extSec,
            seed
          })
        });
        jobLabel = `Extending video (+${extSec.toFixed(1)}s, ${shortModelName(modelId)})...`;
      } else {
        res = await api('/api/generate/video', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            prompt,
            model: modelId,
            lora,
            lora_scale: loraScale,
            sync_audio: !!state.vidAudio && !!m.supports_audio,
            draft_preview: state.vidQuality === 'draft',
            width,
            height,
            frames,
            strength,
            seed,
            image_path: state.vidI2VPath || '',
            end_image_path: state.vidEndPath || ''
          })
        });
        jobLabel = `Generating video (${shortModelName(modelId)})...`;
      }
      handleJobSubmission(res, jobLabel, () => {
        const newest = state.history.find((h) => h.media_type === 'video');
        if (newest) state.vidSelectedId = newest.id;
        renderVideoStageAndStrip();
      });
    } catch (err) {
      toast(`Video render failed: ${err.message}`, 'danger');
    }
  }

  async function rewritePrompt(target) {
    const isImg = target === 'image';
    const ta = $(isImg ? 'img-prompt' : 'vid-prompt');
    const raw = ta.value.trim();
    if (!raw) { toast('Enter a short prompt first.', 'danger'); ta.focus(); return; }

    let presetId = $(isImg ? 'img-preset-select' : 'vid-preset-select').value || (isImg ? 'img_auto' : 'auto');
    if (isImg && state.imgCameraFinish && presetId === 'img_auto') presetId = 'img_true_camera';
    const mediaType = isImg ? 'image' : (state.vidI2VPath ? 'i2v' : 'video');
    const syncAudio = !isImg && !!state.vidAudio;

    const btn = $(isImg ? 'img-rewrite-btn' : 'vid-rewrite-btn');
    btn.disabled = true;
    try {
      const d = await api('/api/enhance', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ raw_prompt: raw, media_type: mediaType, sync_audio: syncAudio, preset_id: presetId })
      });
      if (d.enhanced_prompt) {
        if (isImg) state.imgPromptPrev = raw; else state.vidPromptPrev = raw;
        ta.value = d.enhanced_prompt;
        $(isImg ? 'img-undo-btn' : 'vid-undo-btn').classList.remove('hidden');
        toast(d.fallback ? 'Applied template polish (LLM unavailable).' : 'Prompt rewritten via local LLM.', 'ok');
      }
    } catch (err) {
      toast(`Rewrite failed: ${err.message}`, 'danger');
    } finally {
      btn.disabled = false;
    }
  }

  /* ---------------- VIEW 3.5: SCENE DIRECTOR ---------------- */
  function saveSceneState() {
    LS.set('studio_scene_v1', JSON.stringify(state.scene));
  }

  // Identity-lock (2026-12-27): scene beats are reference edits, not t2i.
  // Prefer edit-capable non-base models; base/uncensored checkpoints drift
  // (melting faces) and must never win just for being smallest-RAM.
  function sceneImageModelScore(m) {
    const id = ((m.family || '') + ' ' + (m.id || '')).toLowerCase();
    const isBase = /-base-|base-9b|base_/.test(id);
    let score = 0;
    if (/qwen.*image.*edit|image-edit/.test(id)) score -= 100;
    else if (/flux\.?2|klein/.test(id) && !isBase) score -= 80;
    else if (/flux\.?2|klein/.test(id)) score -= 60; // base Klein: edit-capable, HQ-only fallback (still beats t2i i2i near-copies)
    else if (/z-image|krea/.test(id)) score += 10; // t2i-first, weaker edit identity
    if (m.unfiltered) score += 30;
    if (/uncensored|abliterated|unfiltered/.test(id)) score += 20;
    // Within a tier prefer the larger/higher-quality checkpoint, capped so
    // RAM never outweighs the edit/base/unfiltered tiers above.
    score -= Math.min(10, (m.est_ram_gb || 0) / 2);
    return score;
  }

  const SCENE_ANGLE_DELTAS = {
    'FRONT': 'Original front reference frame.',
    '3/4 TURN': 'Rotate camera 45 degrees right to a front-right three-quarter view, eye-level medium shot.',
    'PROFILE': 'Rotate camera 90 degrees right to a side profile view, eye-level medium shot.',
    'OVER-SHLDR': 'Rotate camera 135 degrees behind the right shoulder to a three-quarter rear view, elevated medium shot.'
  };
  const SCENE_ANGLE_LORA_CUES = {
    'FRONT': '<sks> front view eye-level shot medium shot',
    '3/4 TURN': '<sks> front-left quarter view eye-level shot close-up',
    'PROFILE': '<sks> right side view eye-level shot medium shot',
    'OVER-SHLDR': '<sks> back-right quarter view elevated shot medium shot'
  };

  function stripScenePromptBoilerplate(prompt, brief = '') {
    let text = String(prompt || '').trim();
    if (!text) return '';
    if (text.startsWith('<sks>')) return text.replace(/\s{2,}/g, ' ').trim();
    text = text
      .replace(/Same exact character[^.]*change ONLY camera angle\.?\s*/gi, ' ')
      .replace(/\s*Keep full head[^.]*no extra limbs\/hair\.?/gi, ' ')
      .replace(/\s*\bno melting[^.]*\.?/gi, ' ');
    const sum = String(brief || '').trim();
    if (sum && sum.length >= 4) {
      const bare = sum.replace(/\.+$/, '').trim();
      for (const cand of [sum, `${bare}.`, bare]) {
        if (cand && cand.length >= 4) {
          const esc = cand.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
          text = text.replace(new RegExp(esc, 'gi'), ' ');
        }
      }
    }
    return text
      .replace(/\.{2,}/g, '.')
      .replace(/\s{2,}/g, ' ')
      .replace(/^[\s.,;:·\-]+/, '')
      .replace(/[\s,;:\-]+\.?$/, '')
      .trim();
  }

  function findCachedMultiAngleLora() {
    return state.models.find((m) => m.downloaded && m.role === 'lora'
      && /multiple[-_ ]?angles/i.test(String(m.id || '') + ' ' + String(m.name || ''))) || null;
  }

  function pickBestSceneImageModel(forBeat = false) {
    if (state.scene.modelId) {
      const chosen = state.models.find((m) => m.downloaded && m.role === 'checkpoint' && m.id === state.scene.modelId);
      if (chosen) return chosen;
    }
    const cached = state.models.filter((m) => m.downloaded && m.role === 'checkpoint'
      && (m.supports_t2i || (forBeat && (m.supports_i2i || /edit/i.test(m.id || '')))));
    if (!cached.length) return null;
    cached.sort((a, b) => (sceneImageModelScore(a) - sceneImageModelScore(b))
      || String(a.id || '').localeCompare(String(b.id || '')));
    return cached[0];
  }

  async function sceneBeatDims() {
    const longEdge = state.scene.qual === 'hq' ? 768 : 512;
    const snap = (v) => Math.max(256, Math.round(v / 32) * 32);
    if (state.scene.anchorUrl) {
      try {
        const dims = await new Promise((resolve) => {
          const img = new Image();
          const timer = setTimeout(() => resolve(null), 2500);
          img.onload = () => { clearTimeout(timer); resolve([img.naturalWidth, img.naturalHeight]); };
          img.onerror = () => { clearTimeout(timer); resolve(null); };
          img.src = state.scene.anchorUrl;
        });
        if (dims && dims[0] > 0 && dims[1] > 0) {
          const ratio = dims[0] / dims[1];
          if (ratio > 0.9 && ratio < 1.1) return [longEdge, longEdge]; // square anchor
          return ratio >= 1 ? [longEdge, snap(longEdge / ratio)] : [snap(longEdge * ratio), longEdge];
        }
      } catch {}
    }
    // Quick-angles (sheet) beats match the square anchor framing.
    if (state.scene.preset === 'sheet') return [longEdge, longEdge];
    return getSceneDims(false);
  }

  function pickBestSceneVideoModel() {
    const cached = state.models.filter((m) => m.downloaded && m.role === 'checkpoint' && m.supports_i2v);
    if (!cached.length) return null;
    cached.sort((a, b) => {
      const al = /ltx/i.test((a.family || '') + ' ' + (a.id || '')) ? 0 : 1;
      const bl = /ltx/i.test((b.family || '') + ' ' + (b.id || '')) ? 0 : 1;
      if (al !== bl) return al - bl;
      if (!!a.unfiltered !== !!b.unfiltered) return a.unfiltered ? -1 : 1;
      return (a.est_ram_gb || 16) - (b.est_ram_gb || 16);
    });
    return cached[0];
  }

  function getSceneDims(isVideo) {
    const aspect = state.scene.aspect || '16:9';
    const isDraft = state.scene.qual !== 'hq';
    if (isVideo) {
      if (aspect === '9:16') return isDraft ? [288, 512] : [704, 1280];
      if (aspect === '1:1') return isDraft ? [384, 384] : [768, 768];
      return isDraft ? [512, 288] : [1280, 704];
    }
    if (aspect === '9:16') return isDraft ? [352, 640] : [704, 1280];
    if (aspect === '1:1') return isDraft ? [512, 512] : [1024, 1024];
    return isDraft ? [640, 352] : [1280, 704];
  }

  function scnFrameIndex(idx, count, total) {
    if (count <= 1) return 0;
    if (idx === count - 1) return total - 1;
    return Math.max(0, Math.min(total - 1, Math.round((idx / (count - 1)) * (total - 1))));
  }

  function scnFrameToken(idx, count, total) {
    if (idx === 0) return '0';
    if (idx === count - 1) return 'last';
    return String(scnFrameIndex(idx, count, total));
  }

  function sendItemToSceneAnchor(item) {
    if (!item) return;
    state.scene.anchorPath = item.output_path || '';
    state.scene.anchorUrl = item.output_url || '';
    state.scene.anchorName = (item.output_path || 'anchor.png').split('/').pop();
    if (!state.scene.brief && item.prompt) state.scene.brief = item.prompt;
    saveSceneState();
    switchTab('scene');
    toast('Loaded image as Scene anchor.', 'ok');
  }

  function renderSceneRail() {
    const s = state.scene;
    const briefInput = $('scn-brief');
    // Don't clobber the brief while the user is typing in it.
    if (document.activeElement !== briefInput) briefInput.value = s.brief || '';
    const hasAnchor = !!s.anchorPath;
    $('scn-anchor-drop').classList.toggle('hidden', hasAnchor);
    $('scn-anchor-card').classList.toggle('hidden', !hasAnchor);
    $('scn-anchor-tag').classList.toggle('hidden', !hasAnchor);
    if (hasAnchor) {
      $('scn-anchor-img').src = s.anchorUrl || thumbUrl(s.anchorPath, 200);
      $('scn-anchor-name').textContent = s.anchorName || 'anchor.png';
      $('scn-anchor-meta').textContent = 'Identity locked across shots';
    }
    const hasLoc = !!s.locPath;
    $('scn-loc-drop').classList.toggle('hidden', hasLoc);
    $('scn-loc-card').classList.toggle('hidden', !hasLoc);
    if (hasLoc) {
      $('scn-loc-img').src = s.locUrl || thumbUrl(s.locPath, 200);
      $('scn-loc-name').textContent = s.locName || 'location.png';
    }

    document.querySelectorAll('#scn-preset-list .scn-preset-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.scnPreset === s.preset);
    });
    document.querySelectorAll('#scn-mode-seg button').forEach((b) => b.classList.toggle('active', b.dataset.scnMode === s.mode));
    document.querySelectorAll('#scn-aspect-seg button').forEach((b) => b.classList.toggle('active', b.dataset.scnAspect === s.aspect));
    document.querySelectorAll('#scn-qual-seg button').forEach((b) => b.classList.toggle('active', b.dataset.scnQual === s.qual));
    document.querySelectorAll('#scn-dur-seg button').forEach((b) => b.classList.toggle('active', Number(b.dataset.scnFrames) === Number(s.frames)));

    $('scn-audio-box').classList.toggle('checked', !!s.audio);
    $('scn-audio-row').setAttribute('aria-checked', String(!!s.audio));
    $('scn-audio-box').innerHTML = s.audio ? '<svg class="ico ico-sm" viewBox="0 0 12 12"><path d="M2 6l3 3 5-6" stroke-width="1.8"/></svg>' : '';

    const modelSel = $('scn-model-select');
    if (modelSel) {
      const cachedImg = state.models
        .filter((m) => m.downloaded && m.role === 'checkpoint' && (m.supports_t2i || m.supports_i2i || /edit/i.test(m.id || '')))
        .sort((a, b) => (sceneImageModelScore(a) - sceneImageModelScore(b)) || String(a.id || '').localeCompare(String(b.id || '')));
      const opts = ['<option value="">Auto (Best Edit/Ref)</option>']
        .concat(cachedImg.map((m) => `<option value="${escapeHtml(m.id)}">${escapeHtml(shortModelName(m.id))}</option>`));
      modelSel.innerHTML = opts.join('');
      modelSel.value = cachedImg.some((m) => m.id === s.modelId) ? s.modelId : '';
    }
    document.querySelectorAll('#scn-i2i-mode-seg button').forEach((b) => {
      b.classList.toggle('active', b.dataset.scnI2i === (s.i2iMode || 'auto'));
    });
    const strEl = $('scn-strength');
    if (strEl && document.activeElement !== strEl) strEl.value = String(Number(s.strength || 0.65));
    const guiEl = $('scn-guidance');
    if (guiEl && document.activeElement !== guiEl) guiEl.value = String(Number(s.guidance || 0));
    const stpEl = $('scn-steps');
    if (stpEl && document.activeElement !== stpEl) stpEl.value = String(Number(s.steps || 0));
    const qSel = $('scn-quantize-select');
    if (qSel) qSel.value = s.quantize === undefined || s.quantize === null ? '' : String(s.quantize);
    const seedEl = $('scn-seed');
    if (seedEl && document.activeElement !== seedEl) seedEl.value = String(Number.isFinite(Number(s.seed)) ? Math.floor(Number(s.seed)) : 424242);
    const lockChecked = s.lockSeed !== false;
    $('scn-seed-lock-box')?.classList.toggle('checked', lockChecked);
    $('scn-seed-lock-row')?.setAttribute('aria-checked', String(lockChecked));
    if ($('scn-seed-lock-box')) $('scn-seed-lock-box').innerHTML = lockChecked ? '<svg class="ico ico-sm" viewBox="0 0 12 12"><path d="M2 6l3 3 5-6" stroke-width="1.8"/></svg>' : '';

    const imgM = pickBestSceneImageModel(true);
    const isQwenEdit2511 = !!(imgM && /qwen[-_ ]?image[-_ ]?edit[-_ ]?2511/i.test(String(imgM.id || '')));
    const maLora = findCachedMultiAngleLora();
    const showMaLora = isQwenEdit2511 && !!maLora;
    $('scn-angle-lora-row')?.classList.toggle('hidden', !showMaLora);
    const maChecked = s.useMultiAngleLora !== false;
    $('scn-angle-lora-box')?.classList.toggle('checked', maChecked);
    $('scn-angle-lora-row')?.setAttribute('aria-checked', String(maChecked));
    if ($('scn-angle-lora-box')) $('scn-angle-lora-box').innerHTML = maChecked ? '<svg class="ico ico-sm" viewBox="0 0 12 12"><path d="M2 6l3 3 5-6" stroke-width="1.8"/></svg>' : '';

    const vidM = pickBestSceneVideoModel();
    $('scn-auto-models').textContent = `Shots: ${imgM ? shortModelName(imgM.id) : 'None cached'}${showMaLora && maChecked ? ' + Angles LoRA' : ''} · Video: ${vidM ? shortModelName(vidM.id) : 'None cached'}`;
    const qBtn = $('scn-quick-angles-btn');
    if (qBtn) {
      qBtn.textContent = hasAnchor
        ? 'Make 4 Angles (Uses Current Photo)'
        : 'Make 4 Angles from 1 Photo';
    }
  }

  function renderSceneBeats() {
    const s = state.scene;
    const grid = $('scn-beats-grid');
    const n = s.beats.length;
    grid.innerHTML = s.beats.map((b, i) => {
      const sel = i === s.selectedBeatIdx ? 'selected' : '';
      const isOrig = i === 0 && b.imagePath && s.anchorPath && b.imagePath === s.anchorPath;
      const statusLabel = isOrig ? 'ORIGINAL' : (b.imageUrl ? 'READY' : 'WAITING');
      const statusCls = isOrig ? 'ok' : (b.imageUrl ? 'signal' : '');
      const artHtml = b.imageUrl
        ? `<img src="${escapeHtml(b.imageUrl)}" alt="Shot ${i + 1}" /><span class="scn-beat-chip">Shot ${i + 1}</span>`
        : `<div class="scn-beat-empty"><span>Shot ${i + 1} · Waiting</span><button class="btn btn-sm" type="button" data-scn-act="upload" data-idx="${i}">Upload Photo</button></div>`;
      return `
        <article class="scn-beat-card ${sel}" data-scn-beat="${i}">
          <div class="scn-beat-head">
            <div class="scn-beat-title">
              <span style="color:var(--signal);">Shot ${i + 1}</span>
              <span class="tag strong">${escapeHtml(b.shot || 'SHOT')}</span>
            </div>
            <span class="tag ${statusCls}">${statusLabel}</span>
          </div>
          <div class="scn-beat-art${s.preset === 'sheet' || s.aspect === '1:1' ? ' is-square' : ''}">${artHtml}</div>
          <div class="scn-beat-body">
            <div>
              <div class="field-label"><span class="k">Camera Angle / Shot</span></div>
              <textarea class="textarea" data-scn-field="prompt" data-idx="${i}" placeholder="Leave blank or click Write Shots…">${escapeHtml(b.prompt || '')}</textarea>
            </div>
            <div>
              <div class="field-label"><span class="k">Move to Next Shot</span></div>
              <textarea class="textarea" style="min-height:34px;" data-scn-field="relay" data-idx="${i}" placeholder="How the camera moves…">${escapeHtml(b.relay || '')}</textarea>
            </div>
          </div>
          <div class="scn-beat-foot">
            <div class="flex-row">
              <button class="btn btn-sm" type="button" data-scn-act="regen" data-idx="${i}">${b.imageUrl ? 'Redo' : 'Create'}</button>
              <button class="btn btn-sm" type="button" data-scn-act="upload" data-idx="${i}">Upload</button>
            </div>
            <div class="flex-row">
              <button class="btn btn-sm" type="button" data-scn-act="left" data-idx="${i}" ${i === 0 ? 'disabled' : ''}>&lt;</button>
              <button class="btn btn-sm" type="button" data-scn-act="right" data-idx="${i}" ${i === n - 1 ? 'disabled' : ''}>&gt;</button>
              <button class="btn btn-sm btn-danger" type="button" data-scn-act="remove" data-idx="${i}" ${n <= 2 ? 'disabled' : ''}>Remove</button>
            </div>
          </div>
        </article>
      `;
    }).join('');

    grid.querySelectorAll('textarea[data-scn-field]').forEach((ta) => {
      ta.addEventListener('input', () => {
        const idx = Number(ta.dataset.idx);
        state.scene.beats[idx][ta.dataset.scnField] = ta.value;
        saveSceneState();
        if (ta.dataset.scnField === 'relay') renderSceneTimeline();
      });
    });

    grid.querySelectorAll('button[data-scn-act]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.idx);
        const act = btn.dataset.scnAct;
        if (act === 'regen') queueSingleSceneBeat(idx);
        else if (act === 'upload') { state.sceneUploadBeatIdx = idx; $('scn-beat-file-input').click(); }
        else if (act === 'strength') {
          const cur = Number(state.scene.beats[idx].strength || 0.75);
          const pos = SCN_STRENGTH_CYCLE.indexOf(cur);
          state.scene.beats[idx].strength = SCN_STRENGTH_CYCLE[(pos + 1) % SCN_STRENGTH_CYCLE.length];
          saveSceneState();
          renderSceneBeats();
        } else if (act === 'left' && idx > 0) {
          [state.scene.beats[idx - 1], state.scene.beats[idx]] = [state.scene.beats[idx], state.scene.beats[idx - 1]];
          state.scene.selectedBeatIdx = idx - 1;
          saveSceneState();
          renderSceneBeats();
          renderSceneTimeline();
        } else if (act === 'right' && idx < state.scene.beats.length - 1) {
          [state.scene.beats[idx + 1], state.scene.beats[idx]] = [state.scene.beats[idx], state.scene.beats[idx + 1]];
          state.scene.selectedBeatIdx = idx + 1;
          saveSceneState();
          renderSceneBeats();
          renderSceneTimeline();
        } else if (act === 'remove' && state.scene.beats.length > 2) {
          state.scene.beats.splice(idx, 1);
          state.scene.selectedBeatIdx = Math.max(0, Math.min(state.scene.selectedBeatIdx, state.scene.beats.length - 1));
          saveSceneState();
          renderSceneBeats();
          renderSceneTimeline();
        }
      });
    });
  }

  function renderSceneTimeline() {
    const s = state.scene;
    const n = s.beats.length;
    const secs = ((s.frames - 1) / 24).toFixed(1);
    $('scn-stage-badge').textContent = `${n} Shots · ${secs}s`;
    $('scn-tl-summary').textContent = `Scene Flow · ${secs} seconds`;
    $('scn-tl-note').textContent = s.mode === 'cuts'
      ? 'Quick Cuts · stitched together automatically'
      : 'Smooth Shot · blends continuously between shots';

    $('scn-tl-segments').innerHTML = s.beats.map((b) => `<div class="scn-tl-seg"><span class="truncate">${escapeHtml(b.relay || b.shot || '')}</span></div>`).join('');
    $('scn-tl-pins').innerHTML = s.beats.map((b, i) => {
      const pct = n <= 1 ? 0 : (i / (n - 1)) * 100;
      const isEnd = i === n - 1;
      const label = `Shot ${i + 1}`;
      return `<div class="scn-tl-pin ${isEnd ? 'is-end' : ''}" data-scn-pin="${i}" style="left:calc(${pct}% ${isEnd ? '- 2px' : ''});"><span class="scn-tl-pin-label">${label}</span></div>`;
    }).join('');
    $('scn-tl-pins').querySelectorAll('[data-scn-pin]').forEach((p) => {
      p.addEventListener('click', () => {
        state.scene.selectedBeatIdx = Number(p.dataset.scnPin);
        renderSceneBeats();
        const el = document.querySelector(`.scn-beat-card[data-scn-beat="${state.scene.selectedBeatIdx}"]`);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      });
    });
  }

  function renderSceneVideoView() {
    const items = state.history.filter((h) => h.media_type === 'video' && (h.mode === 'scene' || h.mode === 'scene_cuts'));
    const allVids = items.length ? items : state.history.filter((h) => h.media_type === 'video');
    if (!allVids.some((x) => x.id === state.scene.selectedVideoId)) {
      state.scene.selectedVideoId = allVids[0]?.id || null;
    }
    const item = allVids.find((x) => x.id === state.scene.selectedVideoId) || null;
    const frame = $('scn-video-frame');
    const acts = $('scn-vid-actions');
    if (!item) {
      frame.classList.add('is-empty');
      frame.innerHTML = '<div class="stage-empty">Generate at least 2 shots, then click 2. Make Dynamic Video.</div>';
      $('scn-vid-meta').textContent = 'No scene video rendered yet';
      acts.innerHTML = '';
    } else {
      frame.classList.remove('is-empty');
      const dur = item.frames ? `${((item.frames - 1) / (item.fps || 24)).toFixed(1)}s` : '';
      $('scn-vid-meta').textContent = `${item.mode === 'scene_cuts' ? 'SCENE CUTS' : 'SMOOTH SCENE'} · ${item.width || '--'}×${item.height || '--'}${dur ? ' · ' + dur : ''} · ${fmtTime(item.render_time_sec)}`;
      frame.innerHTML = `<video src="${escapeHtml(item.output_url)}" controls preload="metadata" playsinline></video>`;
      acts.innerHTML = `
        ${item.draft_preview && item.mode === 'scene' ? '<button class="btn btn-sm btn-primary" type="button" id="scn-act-hq">Render HQ</button>' : ''}
        <button class="btn btn-sm" type="button" id="scn-act-expand">Expand</button>
        <a class="btn btn-sm" href="${escapeHtml(item.output_url)}" download>Download</a>
      `;
      $('scn-act-hq')?.addEventListener('click', () => promoteToHQ(item));
      $('scn-act-expand')?.addEventListener('click', () => openLightbox(allVids, item.id));
    }

    const strip = $('scn-strip');
    strip.innerHTML = renderFilmstripHtml(
      allVids,
      state.scene.selectedVideoId,
      (x) => `${x.mode === 'scene_cuts' ? 'CUTS' : 'SCENE'} · ${x.width || '--'}×${x.height || '--'}`,
      'scn-pick'
    );
    strip.querySelectorAll('[data-scn-pick]').forEach((b) => {
      b.addEventListener('click', () => {
        state.scene.selectedVideoId = b.dataset.scnPick;
        saveSceneState();
        renderSceneVideoView();
      });
    });
  }

  function applySceneViewToggle() {
    const isVid = state.scene.view === 'video';
    document.querySelectorAll('#scn-view-seg button').forEach((b) => b.classList.toggle('active', b.dataset.scnView === state.scene.view));
    $('scn-storyboard-view').classList.toggle('hidden', isVid);
    $('scn-timeline-dock').classList.toggle('hidden', isVid);
    $('scn-video-view').classList.toggle('hidden', !isVid);
    $('scn-strip-wrap').classList.toggle('hidden', !isVid);
    if (isVid) renderSceneVideoView();
  }

  function renderSceneAll() {
    renderSceneRail();
    renderSceneBeats();
    renderSceneTimeline();
    applySceneViewToggle();
  }

  async function runSceneAutoPlan(quiet = false) {
    const brief = $('scn-brief').value.trim();
    state.scene.brief = brief;
    const btn = $('scn-plan-btn');
    btn.disabled = true;
    try {
      const res = await api('/api/scene/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ brief, preset: state.scene.preset, count: state.scene.beats.length })
      });
      if (Array.isArray(res.beats) && res.beats.length >= 2) {
        state.scene.beats = res.beats.map((nb, i) => ({
          shot: nb.shot || state.scene.beats[i]?.shot || 'SHOT',
          binding: nb.binding || (i === 0 ? 'replace' : 'guide'),
          strength: Number(nb.strength || (i === 0 ? 0.95 : i === res.beats.length - 1 ? 0.90 : 0.75)),
          prompt: nb.prompt || '',
          relay: nb.relay || '',
          imagePath: state.scene.beats[i]?.imagePath || '',
          imageUrl: state.scene.beats[i]?.imageUrl || ''
        }));
        saveSceneState();
        renderSceneBeats();
        renderSceneTimeline();
        if (!quiet) toast(res.fallback ? 'Shot prompts created with built-in templates.' : 'Shot prompts written by local LLM.', 'ok');
      }
    } catch (err) {
      if (!quiet) toast(`Auto-write failed: ${err.message}`, 'danger');
    } finally {
      btn.disabled = false;
    }
  }

  function handleSceneJobComplete(jobId, result) {
    const meta = state.scenePendingJobs[jobId];
    if (!meta || !result) return;
    delete state.scenePendingJobs[jobId];
    if (meta.kind === 'anchor') {
      state.scene.anchorPath = result.output_path || '';
      state.scene.anchorUrl = result.output_url || '';
      state.scene.anchorName = (result.output_path || 'anchor.png').split('/').pop();
      saveSceneState();
      if (state.tab === 'scene') renderSceneRail();
      if (meta.continueBeats) {
        queueAllMissingSceneBeats();
      }
    } else if (meta.kind === 'beat' && state.scene.beats[meta.beatIdx]) {
      state.scene.beats[meta.beatIdx].imagePath = result.output_path || '';
      state.scene.beats[meta.beatIdx].imageUrl = result.output_url || '';
      saveSceneState();
      if (state.tab === 'scene') renderSceneBeats();
    }
  }

  async function queueSceneAnchor(continueBeats = false) {
    const model = pickBestSceneImageModel();
    if (!model) { toast('Download an image model first.', 'danger'); return; }
    const brief = $('scn-brief').value.trim() || state.scene.beats[0]?.prompt || '';
    if (!brief) { toast('Write a short scene brief first.', 'danger'); $('scn-brief').focus(); return; }
    const [w, h] = getSceneDims(false);
    try {
      const res = await api('/api/scene/beat-image', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: brief,
          model: model.id,
          reference_images: state.scene.locPath ? [state.scene.locPath] : [],
          draft_preview: state.scene.qual !== 'hq',
          width: w,
          height: h
        })
      });
      state.scenePendingJobs[res.job_id] = { kind: 'anchor', continueBeats };
      handleJobSubmission(res, `Creating Scene anchor (${shortModelName(model.id)})…`);
    } catch (err) {
      toast(`Anchor failed: ${err.message}`, 'danger');
    }
  }

  async function queueSingleSceneBeat(idx) {
    const model = pickBestSceneImageModel(true);
    if (!model) { toast('Download an image model first.', 'danger'); return; }
    const beat = state.scene.beats[idx];
    if (!beat) return;
    const beatPrompt = (beat.prompt || '').trim();
    const brief = (state.scene.subjectSummary || $('scn-brief').value || state.scene.brief || '').trim();
    const shotKey = String(beat.shot || '').toUpperCase().trim();
    const refs = [];
    if (state.scene.anchorPath) refs.push(state.scene.anchorPath);
    if (state.scene.locPath) refs.push(state.scene.locPath);

    const modelIdLow = String(model.id || '').toLowerCase();
    const isBase = /-base-|base-9b|base_/.test(modelIdLow);
    const isEdit = /qwen.*image.*edit|image-edit/.test(modelIdLow);
    const isQwenEdit2511 = /qwen[-_ ]?image[-_ ]?edit[-_ ]?2511/i.test(modelIdLow);
    const maLora = isQwenEdit2511 && state.scene.useMultiAngleLora !== false ? findCachedMultiAngleLora() : null;
    const angleCue = beat.angleCue || SCENE_ANGLE_LORA_CUES[shotKey] || '';

    let prompt = '';
    let lora = '';
    let loraScale = 0.85;
    if (refs.length > 0) {
      if (maLora && angleCue) {
        lora = maLora.id;
        loraScale = 1.0;
        prompt = beatPrompt.startsWith('<sks>') ? beatPrompt : angleCue;
      } else {
        prompt = stripScenePromptBoilerplate(beatPrompt, brief) || SCENE_ANGLE_DELTAS[shotKey] || beatPrompt;
      }
    } else {
      prompt = beatPrompt || brief;
    }
    if (!prompt) { toast(`Add a prompt for Shot ${idx + 1} or Scene Brief.`, 'danger'); return; }

    const [w, h] = await sceneBeatDims();
    let autoSteps = isEdit ? 20 : (isBase ? 20 : 12);
    if (state.scene.qual === 'hq') autoSteps = Math.max(autoSteps, isBase ? 28 : (isEdit ? 24 : 20));
    const steps = Number(state.scene.steps) > 0 ? Math.floor(Number(state.scene.steps)) : autoSteps;
    const reqGuidance = Number(state.scene.guidance) || 0;
    const guidance = reqGuidance > 0 ? reqGuidance : (isEdit ? 4.0 : (isBase ? 3.5 : 0));
    const baseSeed = Number.isFinite(Number(state.scene.seed)) && Number(state.scene.seed) >= 0
      ? Math.floor(Number(state.scene.seed))
      : 424242;
    const seed = state.scene.lockSeed !== false ? baseSeed : (baseSeed + idx);
    const quantize = state.scene.quantize === '' || state.scene.quantize === undefined || state.scene.quantize === null
      ? null
      : Number(state.scene.quantize);
    const strength = Number(beat.strength || state.scene.strength || 0.65);

    try {
      const res = await api('/api/scene/beat-image', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          model: model.id,
          lora,
          lora_scale: loraScale,
          reference_images: refs,
          draft_preview: false,
          width: w,
          height: h,
          steps,
          seed,
          i2i_mode: state.scene.i2iMode || 'auto',
          quantize,
          image_strength: strength,
          guidance,
          shot: beat.shot || '',
          subject_summary: brief
        })
      });
      state.scenePendingJobs[res.job_id] = { kind: 'beat', beatIdx: idx };
      handleJobSubmission(res, `Shot ${idx + 1} (${beat.shot})…`);
    } catch (err) {
      toast(`Shot ${idx + 1} failed: ${err.message}`, 'danger');
    }
  }

  async function queueAllMissingSceneBeats() {
    const missing = state.scene.beats.map((b, i) => (!b.imagePath ? i : -1)).filter((i) => i >= 0);
    if (!missing.length) {
      toast('All shots already have images. Click Regen on any card or 2. Make Dynamic Video.', 'ok');
      return;
    }
    for (const idx of missing) {
      await queueSingleSceneBeat(idx);
    }
    toast(`Queued ${missing.length} consistent shot${missing.length === 1 ? '' : 's'}.`, 'ok');
  }

  async function runQuickCharacterAngles(anchorData = null) {
    if (anchorData && anchorData.path) {
      state.scene.anchorPath = anchorData.path;
      state.scene.anchorUrl = anchorData.url;
      state.scene.anchorName = anchorData.filename || 'anchor.png';
      saveSceneState();
      renderSceneRail();
    }
    if (!state.scene.anchorPath) {
      $('scn-quick-angles-input').click();
      return;
    }
    const model = pickBestSceneImageModel(true);
    if (!model) {
      toast('Download an image model first.', 'danger');
      return;
    }
    const btn = $('scn-quick-angles-btn');
    btn.disabled = true;
    toast('Analyzing photo and preparing 4 angles…');
    try {
      const res = await api('/api/scene/angles-from-photo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: state.scene.anchorPath,
          extra_hint: $('scn-brief').value.trim()
        })
      });
      state.scene.preset = 'sheet';
      if (res.subject_summary) state.scene.subjectSummary = res.subject_summary;
      if (!$('scn-brief').value.trim() && res.subject_summary) {
        state.scene.brief = res.subject_summary;
      }
      const list = Array.isArray(res.beats) && res.beats.length >= 2 ? res.beats : SCENE_PRESET_DEFAULTS.sheet;
      state.scene.beats = list.map((b, i) => ({
        shot: b.shot || 'ANGLE',
        binding: b.binding || (i === 0 ? 'replace' : 'guide'),
        strength: Number(b.strength || (i === 0 ? 0.95 : 0.65)),
        prompt: b.prompt || '',
        angleCue: b.angle_cue || '',
        relay: b.relay || '',
        imagePath: (b.uses_original || i === 0) ? state.scene.anchorPath : '',
        imageUrl: (b.uses_original || i === 0) ? state.scene.anchorUrl : ''
      }));
      state.scene.view = 'storyboard';
      state.scene.selectedBeatIdx = 0;
      saveSceneState();
      renderSceneAll();
      await queueAllMissingSceneBeats();
      toast('Keeping original as Shot 1 and generating 3 matching angles…', 'ok');
    } catch (err) {
      toast(`Quick angles failed: ${err.message}`, 'danger');
    } finally {
      btn.disabled = false;
    }
  }

  async function runSceneGenerateAllShots() {
    state.scene.brief = $('scn-brief').value.trim();
    const needsPlan = state.scene.beats.some((b) => !(b.prompt || '').trim());
    if (needsPlan && state.scene.brief) {
      await runSceneAutoPlan(true);
    }
    if (!state.scene.anchorPath) {
      await queueSceneAnchor(true);
      return;
    }
    await queueAllMissingSceneBeats();
  }

  async function runSceneRenderVideo() {
    const model = pickBestSceneVideoModel();
    if (!model) { toast('Download a video model first.', 'danger'); return; }
    const ready = state.scene.beats
      .map((b, i) => ({ b, i }))
      .filter(({ b }) => !!b.imagePath);
    if (ready.length < 2) {
      toast('Generate or upload at least 2 shot images first.', 'danger');
      return;
    }
    const n = ready.length;
    const total = Number(state.scene.frames) || 97;
    const keyframes = ready.map(({ b }, k) => ({
      path: b.imagePath,
      frame: scnFrameToken(k, n, total),
      strength: Number(b.strength || (k === 0 ? 0.95 : k === n - 1 ? 0.90 : 0.75)),
      binding: k === 0 ? 'replace' : 'guide'
    }));
    const segments = ready.map(({ b }) => (b.relay || b.prompt || '').trim()).filter(Boolean);
    const [w, h] = getSceneDims(true);
    try {
      const res = await api('/api/scene/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: state.scene.brief || segments.join(' · ') || 'Dynamic cinematic scene connecting the keyframes',
          model: model.id,
          mode: state.scene.mode,
          keyframes,
          segments,
          sync_audio: !!state.scene.audio && !!model.supports_audio,
          draft_preview: state.scene.qual !== 'hq',
          width: w,
          height: h,
          frames: total
        })
      });
      handleJobSubmission(
        res,
        state.scene.mode === 'cuts' ? `Rendering ${n - 1} scene cuts…` : `Rendering dynamic scene (${total}f)…`,
        () => {
          const newest = state.history.find((h) => h.media_type === 'video');
          if (newest) state.scene.selectedVideoId = newest.id;
          state.scene.view = 'video';
          saveSceneState();
          applySceneViewToggle();
        }
      );
    } catch (err) {
      toast(`Scene render failed: ${err.message}`, 'danger');
    }
  }

  /* ---------------- VIEW 3.8: 3D WORLD (APPLE SHARP 3DGS) ---------------- */
  function updateWorldHud(mode) {
    const hud = $('w3d-hud');
    if (!hud) return;
    if (mode === 'walk') {
      hud.textContent = 'Walk Inside: Drag Look 360° · WASD Walk · Click Floor to Teleport · Q/E Height · Double-Click Reset';
    } else if (mode === 'dollhouse') {
      hud.textContent = 'Dollhouse: Drag Orbit · Shift+Drag Pan · Scroll Zoom · Click Walk Inside to Enter Room';
    } else {
      hud.textContent = 'Orbit: Drag Rotate · Shift+Drag Pan · Scroll Zoom · WASD Fly · Double-Click Reset';
    }
  }

  function ensureWorldViewer() {
    if (state.w3dViewer) return state.w3dViewer;
    if (!window.SplatViewer) return null;
    try {
      state.w3dViewer = new window.SplatViewer($('w3d-canvas'), {
        maxPoints: state.w3dPoints,
        onStats: ({ rendered, total, fps, hasSH1 }) => {
          const rStr = rendered >= 1000000 ? `${(rendered / 1000000).toFixed(2)}M` : `${Math.round(rendered / 1000)}k`;
          const tStr = total >= 1000000 ? `${(total / 1000000).toFixed(2)}M` : `${Math.round(total / 1000)}k`;
          $('w3d-stage-badge').textContent = `3DGS${hasSH1 ? ' SH' : ''} · ${rStr}/${tStr}${fps ? ` · ${fps} FPS` : ''}`;
        },
        onCameraMode: (mode) => {
          state.w3dCamMode = mode;
          document.querySelectorAll('#w3d-cam-mode button').forEach((b) => b.classList.toggle('active', b.dataset.w3dCam === mode));
          updateWorldHud(mode);
        }
      });
      state.w3dViewer.setMotionMode(state.w3dMotion);
      state.w3dViewer.setFov(parseFloat($('w3d-fov').value) || 55);
    } catch (err) {
      $('w3d-empty').textContent = `WebGL2 error: ${err.message}`;
      return null;
    }
    return state.w3dViewer;
  }

  function renderWorldEngineRow() {
    const mode = state.w3dSourceMode || 'photo';
    $('w3d-photo-panel')?.classList.toggle('hidden', mode !== 'photo');
    $('w3d-room-panel')?.classList.toggle('hidden', mode !== 'room360');
    $('w3d-panorama-panel')?.classList.toggle('hidden', mode !== 'panorama');
    $('w3d-import-panel')?.classList.toggle('hidden', mode !== 'import');

    const genBtn = $('w3d-gen-btn');
    if (mode === 'room360') {
      const rt = state.runtimes?.room360;
      const ready = !!(rt && rt.installed);
      $('w3d-room-install-row')?.classList.toggle('hidden', ready);
      $('w3d-engine-tag').textContent = ready ? 'METAL BRUSH · READY' : 'SETUP NEEDED';
      $('w3d-engine-tag').className = 'tag ' + (ready ? 'ok' : 'signal');
      if (genBtn) { genBtn.textContent = 'Build 360° Room'; genBtn.classList.remove('hidden'); }
      return;
    }
    if (mode === 'panorama') {
      const rt = state.runtimes?.room360;
      const ready = !!(rt && rt.installed);
      $('w3d-pano-install-row')?.classList.toggle('hidden', ready);
      $('w3d-engine-tag').textContent = ready ? 'METAL BRUSH · READY' : 'SETUP NEEDED';
      $('w3d-engine-tag').className = 'tag ' + (ready ? 'ok' : 'signal');
      if (genBtn) { genBtn.textContent = 'Build Panorama Room'; genBtn.classList.remove('hidden'); }
      return;
    }
    if (mode === 'import') {
      $('w3d-engine-tag').textContent = '.PLY / .SPZ';
      $('w3d-engine-tag').className = 'tag ok';
      if (genBtn) genBtn.classList.add('hidden');
      return;
    }
    const m = state.models.find((x) => x.id === 'apple/Sharp' || x.engine === 'ml-sharp');
    const cached = !!(m && m.downloaded);
    $('w3d-dl-row').classList.toggle('hidden', cached);
    $('w3d-engine-tag').textContent = cached ? 'APPLE SHARP · READY' : 'NOT CACHED';
    $('w3d-engine-tag').className = 'tag ' + (cached ? 'ok' : 'signal');
    if (genBtn) { genBtn.textContent = 'Create 3D Environment'; genBtn.classList.remove('hidden'); }
  }

  function renderWorldSourceCard() {
    const has = !!state.w3dSourcePath;
    $('w3d-drop').classList.toggle('hidden', has);
    $('w3d-card').classList.toggle('hidden', !has);
    if (has) {
      $('w3d-src-img').src = state.w3dSourceUrl || thumbUrl('/outputs/' + state.w3dSourcePath.split('/outputs/').pop(), 200);
      $('w3d-src-name').textContent = state.w3dSourceName || 'photo.png';
      $('w3d-src-meta').textContent = state.w3dSourceMeta || 'Ready for 3D';
    }
  }

  function setWorldActionButtons(enabled, plyUrl = '', item = null) {
    $('w3d-to-video-btn').disabled = !enabled;
    $('w3d-to-scene-btn').disabled = !enabled;
    $('w3d-export-mp4-btn').disabled = !enabled;
    const activeUrl = (item && (item.ply_url || item.spz_url || item.output_url)) || plyUrl || '';
    const lowUrl = activeUrl.toLowerCase();
    const isPly = !!(item && (item.ply_url || item.output_url || '').toLowerCase().endsWith('.ply'));
    const isCleanable = lowUrl.endsWith('.ply') || lowUrl.endsWith('.spz');
    const cleanBtn = $('w3d-clean-btn');
    const spzBtn = $('w3d-export-spz-btn');
    if (cleanBtn) cleanBtn.disabled = !enabled || !isCleanable;
    if (spzBtn) spzBtn.disabled = !enabled || !isPly;
    const dl = $('w3d-dl-ply-link');
    if (plyUrl) {
      dl.href = plyUrl;
      dl.textContent = plyUrl.toLowerCase().endsWith('.spz') ? 'Download .SPZ' : 'Download .PLY';
      dl.classList.remove('hidden');
    } else {
      dl.classList.add('hidden');
    }
  }

  async function loadWorldItem(item) {
    if (!item || !item.output_url) return;
    state.w3dSelectedId = item.id;
    const viewer = ensureWorldViewer();
    if (!viewer) return;
    $('w3d-empty').classList.remove('hidden');
    $('w3d-empty').textContent = 'Loading 3D Gaussian Splat…';
    $('w3d-stage-meta').textContent = `${item.prompt || '3D Environment'} · ${fmtTime(item.render_time_sec)}`;
    setWorldActionButtons(false, item.output_url, item);
    try {
      let meta = null;
      if (item.meta_url) {
        try {
          const r = await fetch(item.meta_url);
          if (r.ok) meta = await r.json();
        } catch {}
      } else if (item.room_mode) {
        meta = { room_mode: item.room_mode };
      }
      await viewer.loadUrl(item.output_url, state.w3dPoints, meta);
      state.w3dLoadedUrl = item.output_url;
      $('w3d-empty').classList.add('hidden');
      setWorldActionButtons(true, item.output_url, item);
    } catch (err) {
      $('w3d-empty').textContent = `Failed to load 3D splat: ${err.message}`;
      toast(`3D load failed: ${err.message}`, 'danger');
    }
  }

  function renderWorldStripAndAutoLoad() {
    const items = state.history.filter((h) => h.media_type === 'world_3d');
    if (!items.some((x) => x.id === state.w3dSelectedId)) {
      state.w3dSelectedId = items[0]?.id || null;
    }
    const strip = $('w3d-strip');
    if (!items.length) {
      strip.innerHTML = '<div class="mono dim" style="font-size:11px; padding:0 8px;">No 3D worlds created yet.</div>';
    } else {
      strip.innerHTML = items.slice(0, 20).map((item) => {
        const active = item.id === state.w3dSelectedId ? 'active' : '';
        const src = item.source_url ? thumbUrl(item.source_url, 240) : '';
        const pts = item.gaussian_count ? `${(item.gaussian_count / 1000000).toFixed(1)}M` : '3DGS';
        return `
          <button class="thumb-card ${active}" type="button" data-w3d-pick="${escapeHtml(item.id)}">
            <div class="thumb-art">
              ${src ? `<img src="${escapeHtml(src)}" loading="lazy" alt="${escapeHtml(item.prompt || '3D World')}" />` : ''}
              <span class="thumb-kind">3D</span>
            </div>
            <div class="thumb-info">
              <div class="thumb-title">${escapeHtml(item.prompt || '3D World')}</div>
              <div class="thumb-meta">${pts} · ${fmtTime(item.render_time_sec)}</div>
            </div>
          </button>
        `;
      }).join('');
      strip.querySelectorAll('[data-w3d-pick]').forEach((b) => {
        b.addEventListener('click', () => {
          const picked = items.find((x) => x.id === b.dataset.w3dPick);
          if (picked) { loadWorldItem(picked); renderWorldStripAndAutoLoad(); }
        });
      });
    }

    const activeItem = items.find((x) => x.id === state.w3dSelectedId);
    if (activeItem && state.w3dLoadedUrl !== activeItem.output_url) {
      loadWorldItem(activeItem);
    } else if (!activeItem && !state.w3dLoadedUrl) {
      $('w3d-empty').classList.remove('hidden');
      setWorldActionButtons(false, '');
    }
  }

  function renderWorldAll() {
    renderWorldEngineRow();
    renderWorldSourceCard();
    ensureWorldViewer();
    renderWorldStripAndAutoLoad();
  }

  function sendItemToWorld3D(item) {
    if (!item) return;
    state.w3dSourcePath = item.output_path || '';
    state.w3dSourceUrl = item.output_url || '';
    state.w3dSourceName = (item.output_path || 'photo.png').split('/').pop();
    state.w3dSourceMeta = `${item.width || '--'}×${item.height || '--'}`;
    switchTab('world');
    toast('Loaded photo in 3D tab. Click Create 3D Environment.', 'ok');
  }

  async function runWorldGenerate() {
    if (state.w3dSourceMode === 'panorama') {
      if (!state.w3dPanoramaPath) {
        toast('Drop a 360° equirectangular photo first.', 'danger');
        return;
      }
      try {
        const res = await api('/api/world/build-panorama-room', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            image_path: state.w3dPanoramaPath,
            quality: state.w3dPanoramaQuality || 'balanced',
            room_name: 'Panorama Room',
            face_size: 512
          })
        });
        handleJobSubmission(res, 'Building Panorama Room on Apple Metal…', () => {
          const newest = state.history.find((h) => h.media_type === 'world_3d');
          if (newest) {
            state.w3dLoadedUrl = '';
            state.w3dSelectedId = newest.id;
            loadWorldItem(newest);
            renderWorldStripAndAutoLoad();
          }
        });
      } catch (err) {
        toast(`Panorama room build failed: ${err.message}`, 'danger');
      }
      return;
    }
    if (state.w3dSourceMode === 'room360') {
      if (!state.w3dRoomVideoPath && (!state.w3dRoomPhotoPaths || state.w3dRoomPhotoPaths.length < 6)) {
        toast('Upload a room walkthrough video or at least 6 room photos first.', 'danger');
        return;
      }
      try {
        const res = await api('/api/world/build-room', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            video_path: state.w3dRoomVideoPath || null,
            photo_paths: state.w3dRoomPhotoPaths || [],
            quality: state.w3dRoomQuality || 'balanced',
            room_name: 'Room'
          })
        });
        handleJobSubmission(res, 'Building 360° Room on Apple Metal…', () => {
          const newest = state.history.find((h) => h.media_type === 'world_3d');
          if (newest) {
            state.w3dLoadedUrl = '';
            state.w3dSelectedId = newest.id;
            loadWorldItem(newest);
            renderWorldStripAndAutoLoad();
          }
        });
      } catch (err) {
        toast(`360° Room build failed: ${err.message}`, 'danger');
      }
      return;
    }
    if (!state.w3dSourcePath) {
      toast('Choose a photo first.', 'danger');
      return;
    }
    try {
      const res = await api('/api/world/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ input_image: state.w3dSourcePath, device: 'mps' })
      });
      handleJobSubmission(res, `Creating 3D environment (${state.w3dSourceName})…`, () => {
        const newest = state.history.find((h) => h.media_type === 'world_3d');
        if (newest) {
          state.w3dLoadedUrl = '';
          state.w3dSelectedId = newest.id;
          loadWorldItem(newest);
          renderWorldStripAndAutoLoad();
        }
      });
    } catch (err) {
      toast(`3D generation failed: ${err.message}`, 'danger');
    }
  }

  async function captureWorldViewToUpload() {
    if (!state.w3dViewer || !state.w3dLoadedUrl) throw new Error('Load a 3D environment first.');
    const blob = await state.w3dViewer.capturePngBlob();
    if (!blob) throw new Error('Failed to capture canvas view.');
    const file = new File([blob], 'world_view.png', { type: 'image/png' });
    return uploadFile(file);
  }

  async function exportWorldFlythrough() {
    if (!state.w3dViewer || !state.w3dLoadedUrl) return;
    const btn = $('w3d-export-mp4-btn');
    btn.disabled = true;
    const mode = state.w3dMotion === 'manual' ? 'sway' : state.w3dMotion;
    toast(`Capturing 72-frame 3D ${mode} fly-through…`);
    try {
      const frames = await (state.w3dViewer.renderTrajectoryFramesAsync
        ? state.w3dViewer.renderTrajectoryFramesAsync(mode, 72)
        : state.w3dViewer.renderTrajectoryFrames(mode, 72));
      const res = await api('/api/world/export-video', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          frames,
          fps: 24,
          prompt: `3D ${mode} fly-through (${state.w3dSourceName || 'environment'})`,
          source_world_id: state.w3dSelectedId
        })
      });
      await refreshHistory();
      toast(`Exported 3D fly-through MP4 to Gallery (${fmtTime(res.render_time_sec)}).`, 'ok');
    } catch (err) {
      toast(`Export failed: ${err.message}`, 'danger');
    } finally {
      btn.disabled = false;
    }
  }

  /* ---------------- VIEW 4: ENHANCE ---------------- */
  function renderEnhanceSeedvr2Row() {
    const svr = state.models.find((m) => /seedvr2/i.test(m.id || '') || m.category === 'upscaler');
    const row = $('enh-seedvr2-row');
    const txt = $('enh-seedvr2-text');
    const btn = $('enh-seedvr2-dl-btn');
    if (svr && svr.downloaded) {
      row.classList.add('ok');
      txt.textContent = 'SeedVR2 3B ready locally';
      btn.classList.add('hidden');
    } else {
      row.classList.remove('ok');
      txt.textContent = 'SeedVR2 3B not cached (~9 GB)';
      btn.classList.remove('hidden');
    }
  }

  function sendItemToEnhance(item) {
    if (!item) return;
    if (item.mode === 'enhance' && item.source_url) {
      state.enhSourcePath = item.source_image || '';
      state.enhSourceUrl = item.source_url;
      state.enhSourceName = (item.source_image || item.source_url).split('/').pop();
      state.enhSourceMeta = `${item.source_width || '--'}×${item.source_height || '--'}`;
      state.enhResult = item;
    } else {
      state.enhSourcePath = item.output_path;
      state.enhSourceUrl = item.output_url;
      state.enhSourceName = (item.output_path || '').split('/').pop();
      state.enhSourceMeta = `${item.width || '--'}×${item.height || '--'}`;
      state.enhResult = null;
    }
    state.enhDiagnosis = null;
    switchTab('enhance');
    toast('Loaded photo in Enhance workspace.', 'ok');
  }

  function setEnhSplit(pct) {
    state.enhSplitPct = Math.max(0, Math.min(100, pct));
    $('enh-before-layer').style.clipPath = `inset(0 ${(100 - state.enhSplitPct).toFixed(2)}% 0 0)`;
    $('enh-divider').style.left = `${state.enhSplitPct}%`;
    $('enh-grip').style.left = `${state.enhSplitPct}%`;
    $('enh-split-pct').textContent = `${Math.round(state.enhSplitPct)}%`;
  }

  function renderEnhanceStage() {
    const hasSrc = !!state.enhSourceUrl;
    $('enh-dropzone').classList.toggle('hidden', hasSrc);
    $('enh-source-card').classList.toggle('hidden', !hasSrc);
    if (hasSrc) {
      $('enh-source-img').src = state.enhSourceUrl;
      $('enh-source-name').textContent = state.enhSourceName || 'photo.png';
      $('enh-source-meta').textContent = state.enhSourceMeta || 'Ready';
    }

    const diagBox = $('enh-diagnosis-box');
    if (state.enhDiagnosis) {
      diagBox.classList.remove('hidden');
      const d = state.enhDiagnosis;
      const diagText = d.diagnosis || d.summary || d.enhancement_prompt || '';
      diagBox.innerHTML = `
        <div class="qa-head">
          <span>Photo Diagnosis${d.recommended_preset ? ' · ' + escapeHtml(d.recommended_preset) : ''}</span>
          <button class="btn btn-sm btn-ghost" type="button" id="enh-diag-close">Close</button>
        </div>
        <div class="qa-text">${escapeHtml(diagText)}</div>
      `;
      $('enh-diag-close')?.addEventListener('click', () => { state.enhDiagnosis = null; renderEnhanceStage(); });
    } else {
      diagBox.classList.add('hidden');
      diagBox.innerHTML = '';
    }

    const empty = $('enh-empty-frame');
    const compare = $('enh-compare-frame');
    const side = $('enh-side-grid');
    const metrics = $('enh-metrics-strip');
    const acts = $('enh-stage-actions');

    if (!hasSrc) {
      empty.classList.remove('hidden');
      compare.classList.add('hidden');
      side.classList.add('hidden');
      metrics.classList.add('hidden');
      $('enh-split-pct').classList.add('hidden');
      acts.innerHTML = '';
      return;
    }

    empty.classList.add('hidden');
    const hasResult = !!(state.enhResult && state.enhResult.output_url);
    const beforeUrl = hasResult ? (state.enhResult.source_url || state.enhSourceUrl) : state.enhSourceUrl;
    const afterUrl = hasResult ? state.enhResult.output_url : state.enhSourceUrl;

    $('enh-before-img').src = beforeUrl;
    $('enh-after-img').src = afterUrl;
    $('enh-side-before-img').src = beforeUrl;
    $('enh-side-after-img').src = afterUrl;

    const isSide = hasResult && state.enhView === 'side';
    compare.classList.toggle('hidden', isSide);
    side.classList.toggle('hidden', !isSide);

    if (!isSide) {
      const showSplit = hasResult && state.enhView === 'split';
      $('enh-divider').classList.toggle('hidden', !showSplit);
      $('enh-grip').classList.toggle('hidden', !showSplit);
      $('enh-split-pct').classList.toggle('hidden', !showSplit);
      $('enh-lbl-before').classList.toggle('hidden', !hasResult || state.enhView === 'after');
      $('enh-lbl-after').classList.toggle('hidden', !hasResult || state.enhView === 'before');
      $('enh-lbl-after').textContent = hasResult ? `AFTER · ${state.enhResult.enhance_scale || state.enhScale}×` : 'SOURCE';
      if (!hasResult) setEnhSplit(0);
      else if (state.enhView === 'before') setEnhSplit(100);
      else if (state.enhView === 'after') setEnhSplit(0);
      else setEnhSplit(state.enhSplitPct === 0 || state.enhSplitPct === 100 ? 50 : state.enhSplitPct);
    }

    if (hasResult) {
      const r = state.enhResult;
      metrics.classList.remove('hidden');
      const gain = r.sharpness_gain_pct != null ? `Sharpness +${Number(r.sharpness_gain_pct).toFixed(1)}%` : '';
      metrics.innerHTML = `
        <span>${r.source_width || '--'}×${r.source_height || '--'} → ${r.width || '--'}×${r.height || '--'}</span>
        <span>${[gain, fmtTime(r.render_time_sec)].filter(Boolean).join(' · ')}</span>
      `;
      acts.innerHTML = `
        <button class="btn btn-sm" type="button" id="enh-act-anim">Animate</button>
        <button class="btn btn-sm" type="button" id="enh-act-expand">Fullscreen</button>
        <a class="btn btn-sm" href="${escapeHtml(r.output_url)}" download>Download</a>
      `;
      $('enh-act-anim')?.addEventListener('click', () => sendItemToEasyI2V(r));
      $('enh-act-expand')?.addEventListener('click', () => openLightbox([r], r.id));
    } else {
      metrics.classList.add('hidden');
      acts.innerHTML = '';
    }
  }

  function renderEnhanceStrip() {
    const photos = state.history.filter((h) => h.media_type === 'image');
    const activeId = state.enhResult?.id || null;
    const strip = $('enh-strip');
    strip.innerHTML = renderFilmstripHtml(
      photos,
      activeId,
      (x) => `${x.mode === 'enhance' ? 'ENH · ' : ''}${x.width || '--'}×${x.height || '--'}`,
      'enh-pick'
    );
    strip.querySelectorAll('[data-enh-pick]').forEach((b) => {
      b.addEventListener('click', () => {
        const item = photos.find((p) => p.id === b.dataset.enhPick);
        if (item) sendItemToEnhance(item);
      });
    });
  }

  function renderEnhanceAll() {
    renderEnhanceSeedvr2Row();
    renderEnhanceStage();
    renderEnhanceStrip();
  }

  async function runEnhancePhoto() {
    if (!state.enhSourcePath) { toast('Upload or select a photo first.', 'danger'); return; }
    const numOr = (v, def) => {
      const n = parseFloat(v);
      return Number.isFinite(n) ? n : def;
    };
    try {
      const res = await api('/api/enhance/photo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          input_image: state.enhSourcePath,
          mode: state.enhMode,
          scale: state.enhScale,
          preset: $('enh-preset-select').value || 'ultra_10000x',
          detail_boost: numOr($('enh-detail').value, 75) / 100,
          denoise_strength: numOr($('enh-denoise').value, 35) / 100,
          color_boost: numOr($('enh-color').value, 65) / 100,
          ai_strength: Math.max(0.10, Math.min(0.55, numOr($('enh-ai').value, 28) / 100)),
          prompt: $('enh-prompt').value.trim(),
          use_qwen_vision: state.enhVision
        })
      });
      handleJobSubmission(res, `Enhancing photo (${state.enhScale}× ${state.enhMode})...`, () => {
        const newest = state.history.find((h) => h.mode === 'enhance') || state.history.find((h) => h.media_type === 'image');
        if (newest) state.enhResult = newest;
        state.enhView = 'split';
        document.querySelectorAll('#enh-view-seg button').forEach((b) => b.classList.toggle('active', b.dataset.view === 'split'));
        renderEnhanceStage();
        renderEnhanceStrip();
      });
    } catch (err) {
      toast(`Enhance failed: ${err.message}`, 'danger');
    }
  }

  /* ---------------- VIEW 5: MODELS ---------------- */
  function renderModelsView() {
    const q = $('models-search').value.trim().toLowerCase();
    const cat = $('models-cat-select').value;
    let list = state.models.filter((m) => {
      if (state.modelsStatus === 'downloaded' && !m.downloaded) return false;
      if (state.modelsStatus === 'missing' && m.downloaded) return false;
      if (state.modelsUnfilteredOnly && !m.unfiltered) return false;
      if (cat === 'recommended' && !m.recommended) return false;
      else if (cat !== 'all' && cat !== 'recommended' && m.category !== cat) return false;
      if (q) {
        const hay = `${m.name || ''} ${m.repo_id || ''} ${m.description || ''} ${m.family || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    list.sort((a, b) => {
      if (!!a.downloaded !== !!b.downloaded) return a.downloaded ? -1 : 1;
      if (!!a.unfiltered !== !!b.unfiltered) return a.unfiltered ? -1 : 1;
      if (!!a.recommended !== !!b.recommended) return a.recommended ? -1 : 1;
      return String(a.name || '').localeCompare(String(b.name || ''));
    });

    const cs = state.cacheSummary;
    const cacheText = cs && cs.cached_count != null
      ? ` · Cache ${cs.total_human || '0 B'} (${cs.cached_count} cached${cs.incomplete_count ? `, ${cs.incomplete_count} partial` : ''})`
      : '';
    $('models-count').textContent = `${list.length} model${list.length === 1 ? '' : 's'}${cacheText}`;
    const grid = $('models-grid');
    if (!list.length) {
      grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1;">No models match the current filter.</div>';
      return;
    }

    grid.innerHTML = list.map((m) => {
      const isPartial = !m.downloaded && !!m.incomplete;
      const isDel = state.modelConfirmDelRepo === m.repo_id;
      const sizeTag = m.downloaded ? (m.disk_size_human || 'CACHED') : (m.est_ram_gb ? `~${m.est_ram_gb} GB` : 'REMOTE');
      const ramGb = (state.machine && state.machine.ram_gb) || 64;
      const thirdTag = isPartial
        ? `<span class="tag danger">PARTIAL ${escapeHtml(m.partial_size_human || '')}</span>`
        : (m.gated && !m.hf_token_present ? '<span class="tag danger">GATED</span>' : (m.hw_fit === 'recommended' ? `<span class="tag">${ramGb}GB FIT</span>` : (m.family ? `<span class="tag">${escapeHtml(String(m.family).toUpperCase())}</span>` : '')));
      const licTag = `<span class="tag ${m.commercial_ok ? 'ok' : ''}" title="${m.commercial_ok ? 'Permissive commercial license' : 'Check model license before commercial use'}">${escapeHtml(String(m.license || 'COMMUNITY').toUpperCase())}</span>`;
      let actionsHtml = '';
      if (m.downloaded) {
        actionsHtml = `<button class="btn btn-sm ${isDel ? 'btn-danger-solid' : 'btn-danger'}" type="button" data-del-cache="${escapeHtml(m.repo_id)}">${isDel ? 'Confirm?' : 'Delete'}</button>`;
      } else if (isPartial) {
        actionsHtml = `<div class="flex-row"><button class="btn btn-sm ${isDel ? 'btn-danger-solid' : 'btn-danger'}" type="button" data-del-cache="${escapeHtml(m.repo_id)}">${isDel ? 'Confirm?' : 'Clean Partial'}</button><button class="btn btn-sm btn-primary" type="button" data-dl-repo="${escapeHtml(m.repo_id)}">Resume</button></div>`;
      } else {
        actionsHtml = `<button class="btn btn-sm btn-primary" type="button" data-dl-repo="${escapeHtml(m.repo_id)}">Download</button>`;
      }
      return `
        <div class="m-card">
          <div>
            <div class="m-card-head">
              <div style="min-width:0;">
                <div class="m-card-title">${escapeHtml(m.name || m.repo_id)}</div>
                <div class="m-card-repo">${escapeHtml(m.repo_id)}</div>
              </div>
              <span class="sq-dot ${m.downloaded ? 'ok' : (isPartial ? 'danger' : '')}" title="${m.downloaded ? 'Cached' : (isPartial ? 'Partial download' : 'Not cached')}"></span>
            </div>
            ${m.description ? `<div class="m-card-desc" style="margin-top:8px;">${escapeHtml(m.description)}</div>` : ''}
            <div class="m-card-tags" style="margin-top:9px;">
              ${m.unfiltered ? '<span class="tag ok">UNFILTERED</span>' : `<span class="tag">${escapeHtml(String(m.category || 'MODEL').toUpperCase())}</span>`}
              <span class="tag">${escapeHtml(sizeTag)}</span>
              ${thirdTag}
              ${licTag}
            </div>
          </div>
          <div class="m-card-foot">
            <span class="mono dim" style="font-size:11px;">${m.downloaded ? 'CACHED' : (isPartial ? 'PARTIAL' : 'REMOTE')}</span>
            ${actionsHtml}
          </div>
        </div>
      `;
    }).join('');

    grid.querySelectorAll('[data-dl-repo]').forEach((b) => {
      b.addEventListener('click', () => triggerDownloadModel(b.dataset.dlRepo));
    });
    grid.querySelectorAll('[data-del-cache]').forEach((b) => {
      b.addEventListener('click', async () => {
        const repoId = b.dataset.delCache;
        if (!repoId) return;
        if (state.modelConfirmDelRepo !== repoId) {
          state.modelConfirmDelRepo = repoId;
          renderModelsView();
          setTimeout(() => {
            if (state.modelConfirmDelRepo === repoId) {
              state.modelConfirmDelRepo = null;
              if (state.tab === 'models') renderModelsView();
      if (state.tab === 'scene') renderSceneRail();
      if (state.tab === 'world') renderWorldEngineRow();
            }
          }, 3500);
          return;
        }
        state.modelConfirmDelRepo = null;
        try {
          const res = await api(`/api/models/cache?repo_id=${encodeURIComponent(repoId)}`, { method: 'DELETE' });
          state.models = Array.isArray(res.models) ? res.models : state.models;
          state.cacheSummary = res.cache_summary || state.cacheSummary;
          populateImageSelects();
          populateVideoSelects();
          renderEasyAutoLine();
          renderEnhanceSeedvr2Row();
          renderModelsView();
          toast(`Deleted ${repoId} (freed ${res.deleted?.freed_human || 'cache'}).`, 'ok');
        } catch (err) {
          renderModelsView();
          toast(`Delete failed: ${err.message}`, 'danger');
        }
      });
    });
  }

  function renderHfResults() {
    const grid = $('hf-results-grid');
    if (!state.hfResults.length) {
      grid.classList.add('hidden');
      grid.innerHTML = '';
      return;
    }
    grid.classList.remove('hidden');
    grid.innerHTML = state.hfResults.map((entry, idx) => `
      <div class="m-card">
        <div>
          <div class="m-card-title">${escapeHtml(entry.name || entry.repo_id)}</div>
          <div class="m-card-repo">${escapeHtml(entry.repo_id)}</div>
          <div class="m-card-tags" style="margin-top:8px;">
            ${entry.unfiltered ? '<span class="tag ok">UNFILTERED</span>' : ''}
            ${entry.family ? `<span class="tag">${escapeHtml(entry.family)}</span>` : ''}
            ${entry.downloads != null ? `<span class="tag">${entry.downloads} DL</span>` : ''}
          </div>
        </div>
        <div class="m-card-foot">
          <span class="mono dim" style="font-size:11px;">${entry.already_in_catalog ? 'IN CATALOG' : 'DISCOVERED'}</span>
          <button class="btn btn-sm ${entry.already_in_catalog ? '' : 'btn-primary'}" type="button" data-hf-import="${idx}" ${entry.already_in_catalog ? 'disabled' : ''}>${entry.already_in_catalog ? 'Added' : 'Import'}</button>
        </div>
      </div>
    `).join('');

    grid.querySelectorAll('[data-hf-import]').forEach((b) => {
      b.addEventListener('click', async () => {
        const entry = state.hfResults[Number(b.dataset.hfImport)];
        if (!entry) return;
        try {
          await api('/api/models/import', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(entry)
          });
          entry.already_in_catalog = true;
          toast(`Imported ${entry.repo_id}`, 'ok');
          renderHfResults();
          await refreshModels();
        } catch (err) {
          toast(`Import failed: ${err.message}`, 'danger');
        }
      });
    });
  }

  /* ---------------- VIEW 6: GALLERY ---------------- */
  function renderGalleryView() {
    const q = $('gallery-search').value.trim().toLowerCase();
    const list = state.history.filter((g) => {
      if (state.galType !== 'all' && g.media_type !== state.galType) return false;
      if (state.galQual === 'draft' && !g.draft_preview) return false;
      if (state.galQual === 'hq' && g.draft_preview) return false;
      if (q && !String(g.prompt || '').toLowerCase().includes(q) && !String(g.model || '').toLowerCase().includes(q)) return false;
      return true;
    });

    $('gallery-count').textContent = `${list.length} item${list.length === 1 ? '' : 's'}`;
    const grid = $('gallery-grid');
    if (!list.length) {
      grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1;">No gallery items match the current filter.</div>';
      return;
    }

    grid.innerHTML = list.map((g) => {
      const isVid = g.media_type === 'video';
      const is3D = g.media_type === 'world_3d';
      const isDel = state.galConfirmDelId === g.id;
      const qual = is3D ? '3DGS' : (g.mode === 'enhance' ? 'ENH' : (g.draft_preview ? 'DRAFT' : 'HQ'));
      const thumbSrc = is3D ? (g.source_url ? thumbUrl(g.source_url, 420) : '') : thumbUrl(g.output_url, 420);
      const ptsStr = is3D && g.gaussian_count ? `${(g.gaussian_count / 1000000).toFixed(1)}M pts` : `${g.width || '--'}×${g.height || '--'}`;
      return `
        <div class="g-card">
          <div class="g-thumb" data-gal-open="${escapeHtml(g.id)}">
            ${thumbSrc ? `<img src="${escapeHtml(thumbSrc)}" loading="lazy" alt="${escapeHtml(g.prompt || (is3D ? '3D World' : (isVid ? 'Generated video' : 'Generated image')))}" />` : ''}
            <span class="tag strong g-thumb-tag">${is3D ? '3D' : (isVid ? 'VID' : 'IMG')} · ${qual}</span>
          </div>
          <div class="g-body">
            <div class="g-prompt">${escapeHtml(g.prompt || 'Untitled')}</div>
            <div class="g-meta">${ptsStr} · ${escapeHtml(shortModelName(g.model))} · ${fmtTime(g.render_time_sec)}</div>
            <div class="g-actions">
              ${is3D ? `<button class="btn btn-sm btn-primary" type="button" data-gal-3d-open="${escapeHtml(g.id)}">Open 3D</button>` : `<button class="btn btn-sm" type="button" data-gal-open="${escapeHtml(g.id)}">Expand</button>`}
              <button class="btn btn-sm" type="button" data-gal-specs="${escapeHtml(g.id)}">Specs</button>
              ${!isVid && !is3D ? `<button class="btn btn-sm" type="button" data-gal-enh="${escapeHtml(g.id)}">Enhance</button>` : ''}
              ${!isVid && !is3D ? `<button class="btn btn-sm" type="button" data-gal-anim="${escapeHtml(g.id)}">Animate</button>` : ''}
              ${!isVid && !is3D ? `<button class="btn btn-sm" type="button" data-gal-scene="${escapeHtml(g.id)}">Scene</button>` : ''}
              ${!isVid && !is3D ? `<button class="btn btn-sm" type="button" data-gal-3d-make="${escapeHtml(g.id)}">3D</button>` : ''}
              <button class="btn btn-sm ${isDel ? 'btn-danger-solid' : 'btn-danger'}" type="button" data-gal-del="${escapeHtml(g.id)}">${isDel ? 'Confirm?' : 'Delete'}</button>
            </div>
          </div>
        </div>
      `;
    }).join('');

    grid.querySelectorAll('[data-gal-open]').forEach((el) => el.addEventListener('click', () => {
      const item = list.find((x) => x.id === el.dataset.galOpen);
      if (item && item.media_type === 'world_3d') {
        state.w3dSelectedId = item.id; state.w3dLoadedUrl = ''; switchTab('world');
      } else {
        openLightbox(list.filter((x) => x.media_type !== 'world_3d'), el.dataset.galOpen);
      }
    }));
    grid.querySelectorAll('[data-gal-3d-open]').forEach((el) => el.addEventListener('click', () => {
      state.w3dSelectedId = el.dataset.gal3dOpen; state.w3dLoadedUrl = ''; switchTab('world');
    }));
    grid.querySelectorAll('[data-gal-3d-make]').forEach((el) => el.addEventListener('click', () => {
      const item = list.find((x) => x.id === el.dataset.gal3dMake);
      if (item) sendItemToWorld3D(item);
    }));
    grid.querySelectorAll('[data-gal-specs]').forEach((el) => el.addEventListener('click', () => {
      const item = list.find((x) => x.id === el.dataset.galSpecs);
      if (item) openSpecsModal(item);
    }));
    grid.querySelectorAll('[data-gal-enh]').forEach((el) => el.addEventListener('click', () => {
      const item = list.find((x) => x.id === el.dataset.galEnh);
      if (item) sendItemToEnhance(item);
    }));
    grid.querySelectorAll('[data-gal-anim]').forEach((el) => el.addEventListener('click', () => {
      const item = list.find((x) => x.id === el.dataset.galAnim);
      if (item) sendItemToEasyI2V(item);
    }));
    grid.querySelectorAll('[data-gal-scene]').forEach((el) => el.addEventListener('click', () => {
      const item = list.find((x) => x.id === el.dataset.galScene);
      if (item) sendItemToSceneAnchor(item);
    }));
    grid.querySelectorAll('[data-gal-del]').forEach((el) => el.addEventListener('click', () => {
      const id = el.dataset.galDel;
      if (state.galConfirmDelId !== id) {
        state.galConfirmDelId = id;
        renderGalleryView();
        setTimeout(() => {
          if (state.galConfirmDelId === id) { state.galConfirmDelId = null; if (state.tab === 'gallery') renderGalleryView(); }
        }, 3500);
        return;
      }
      state.galConfirmDelId = null;
      deleteHistoryItem(id);
    }));
  }

  /* ---------------- Lightbox & Specs Modals ---------------- */
  function openLightbox(items, targetId) {
    if (!items || !items.length) return;
    state.lbItems = items;
    state.lbIndex = Math.max(0, items.findIndex((x) => x.id === targetId));
    state.lbZoom = null;
    renderLightbox();
    $('lightbox-modal').classList.remove('hidden');
  }

  function renderLightbox() {
    const item = state.lbItems[state.lbIndex];
    if (!item) return;
    const isVid = item.media_type === 'video';
    $('lb-tag').textContent = `${isVid ? 'VIDEO' : 'IMAGE'} · ${item.draft_preview ? 'DRAFT' : 'HQ'}`;
    $('lb-title').textContent = `${shortModelName(item.model)} · ${item.width || '--'}×${item.height || '--'}`;
    $('lb-prompt').textContent = item.prompt || '';
    $('lb-meta').textContent = `Seed ${item.seed ?? '--'} · ${fmtTime(item.render_time_sec)} (${state.lbIndex + 1}/${state.lbItems.length})`;
    $('lb-raw-link').href = item.output_url;

    $('lb-hq-btn').classList.toggle('hidden', !item.draft_preview);
    $('lb-enh-btn').classList.toggle('hidden', isVid);
    $('lb-anim-btn').classList.toggle('hidden', isVid);

    const wrap = $('lb-media-wrap');
    if (isVid) {
      wrap.innerHTML = `<video src="${escapeHtml(item.output_url)}" controls playsinline preload="metadata"></video>`;
    } else {
      wrap.innerHTML = `<img src="${escapeHtml(item.output_url)}" alt="${escapeHtml(item.prompt || '')}" />`;
    }
    wrap.style.transform = state.lbZoom ? `scale(${state.lbZoom})` : 'none';
    $('lb-zoom-val').textContent = state.lbZoom ? `${Math.round(state.lbZoom * 100)}%` : 'Fit';
  }

  function closeLightbox() {
    const vid = $('lb-media-wrap').querySelector('video');
    if (vid) { vid.pause(); vid.removeAttribute('src'); vid.load(); }
    $('lb-media-wrap').innerHTML = '';
    $('lightbox-modal').classList.add('hidden');
  }

  function openSpecsModal(item) {
    state.specsItem = item;
    $('specs-title').textContent = `${item.media_type === 'video' ? 'Video' : 'Image'} Specs · ${item.id}`;
    const pairs = [
      ['Model', item.model || '--'],
      ['Resolution', `${item.width || '--'}×${item.height || '--'}`],
      ['Mode', item.mode || '--'],
      ['Quality', item.draft_preview ? 'Draft' : 'HQ'],
      ['Seed', item.seed ?? '--'],
      ['Render Time', fmtTime(item.render_time_sec)],
      ['File Size', item.file_size_mb != null ? `${item.file_size_mb} MB` : '--'],
      ['Audio', item.sync_audio ? '48kHz Sync' : 'None']
    ];
    if (item.frames) pairs.push(['Frames', `${item.frames}f @ ${item.fps || 24}fps`]);
    if (item.lora) pairs.push(['LoRA', `${item.lora} (${item.lora_scale ?? 0.7})`]);
    $('specs-grid').innerHTML = pairs.map(([k, v]) => `<div class="spec-cell"><div class="spec-k">${escapeHtml(k)}</div><div class="spec-v">${escapeHtml(v)}</div></div>`).join('');
    $('specs-prompt').textContent = item.prompt || '';
    $('specs-modal').classList.remove('hidden');
  }

  /* ---------------- SIMPLE MODE CONTROLLER ---------------- */
  function destroyWorldViewer() {
    if (state.w3dViewer) {
      try { state.w3dViewer.destroy(); } catch {}
      state.w3dViewer = null;
      state.w3dLoadedUrl = '';
    }
  }

  function destroySimple3dViewer() {
    if (state.smp3dViewer) {
      try { state.smp3dViewer.destroy(); } catch {}
      state.smp3dViewer = null;
      state.smp3dLoadedUrl = '';
    }
  }

  function applyUiMode(mode) {
    const next = mode === 'studio' ? 'studio' : 'simple';
    state.uiMode = next;
    LS.set('studio_ui_mode', next);
    document.documentElement.setAttribute('data-ui-mode', next);
    $('sys-popover').classList.add('hidden');
    $('sys-toggle-btn').setAttribute('aria-expanded', 'false');
    $('logs-drawer').classList.add('hidden');

    if (next === 'simple') {
      destroyWorldViewer();
      clearUnusedVideos('__none__');
      renderSimpleView();
      renderSimpleOnboardingAndBadges();
      renderSimpleDownloadBoxes();
      renderSimpleRecentAndCreations();
    } else {
      destroySimple3dViewer();
      switchTab(state.tab);
    }
  }
  window.setStudioUiMode = applyUiMode;

  function openSimpleView(view, task = null) {
    state.smpView = view;
    if (task) state.smpTask = task;
    if (view !== 'task' || state.smpTask !== '3d') {
      destroySimple3dViewer();
    }
    clearUnusedVideos(state.uiMode === 'studio' ? state.tab : '__none__');
    renderSimpleView();
    if (view === 'creations' || view === 'home') {
      renderSimpleRecentAndCreations();
    }
    if (view === 'task') {
      renderSimpleDownloadBoxes();
      if (state.smpTask === '3d' && state.smp3dItem) {
        loadSimple3dItem(state.smp3dItem);
      }
      document.querySelector('.smp-main')?.scrollTo({ top: 0, behavior: 'auto' });
    }
  }

  function renderSimpleView() {
    const v = state.smpView;
    $('smp-home').classList.toggle('hidden', v !== 'home');
    $('smp-task').classList.toggle('hidden', v !== 'task');
    $('smp-panel-creations').classList.toggle('hidden', v !== 'creations');

    const labels = {
      fix: 'FIX A PHOTO',
      '3d': '3D PHOTO',
      animate: 'BRING TO LIFE',
      picture: 'MAKE A PICTURE'
    };
    if (v === 'task') {
      $('smp-task-badge').textContent = labels[state.smpTask] || 'TASK';
      ['fix', '3d', 'animate', 'picture'].forEach((t) => {
        $(`smp-panel-${t}`).classList.toggle('hidden', state.smpTask !== t);
      });
    }
  }

  function renderSimplePickedCard(prefix, path, url, name, meta) {
    const has = !!path;
    $(`smp-${prefix}-drop`).classList.toggle('hidden', has);
    $(`smp-${prefix}-src-card`).classList.toggle('hidden', !has);
    if (has) {
      $(`smp-${prefix}-src-img`).src = url || (path.includes('/outputs/') ? thumbUrl('/outputs/' + path.split('/outputs/').pop(), 320) : '');
      $(`smp-${prefix}-src-name`).textContent = name || 'photo.png';
      $(`smp-${prefix}-src-meta`).textContent = meta || 'Ready';
    }
  }

  function renderSimpleDownloadProgress() {
    const dl = state.activeDownload;
    ['3d', 'anim', 'pic'].forEach((key) => {
      const prog = $(`smp-${key}-dl-prog`);
      if (!prog) return;
      const match = dl && dl.key === key;
      prog.classList.toggle('hidden', !match);
      if (!match) return;
      const fill = $(`smp-${key}-dl-fill`);
      const track = prog.querySelector('.smp-dl-track');
      const pct = Math.max(0, Math.min(100, Math.round(dl.pct || 0)));
      if (fill) fill.style.width = `${pct}%`;
      if (track) track.setAttribute('aria-valuenow', String(pct));
      const phaseEl = $(`smp-${key}-dl-phase`);
      if (phaseEl) phaseEl.textContent = dl.phase || 'Downloading…';
      const speedEl = $(`smp-${key}-dl-speed`);
      if (speedEl) speedEl.textContent = dl.speed && dl.speed !== '--' ? dl.speed : '';
      const etaEl = $(`smp-${key}-dl-eta`);
      if (etaEl) etaEl.textContent = dl.status === 'running' ? formatEta(dl.etaSec) : '';
      const pctEl = $(`smp-${key}-dl-pct`);
      if (pctEl) pctEl.textContent = `${pct}%`;
      const errEl = $(`smp-${key}-dl-err`);
      const hasErr = !!dl.error && dl.status !== 'running';
      if (errEl) {
        errEl.classList.toggle('hidden', !hasErr);
        errEl.textContent = hasErr ? dl.error : '';
      }
      const cancelBtn = $(`smp-${key}-dl-cancel`);
      const retryBtn = $(`smp-${key}-dl-retry`);
      const dlBtn = $(`smp-${key}-dl-btn`);
      if (cancelBtn) cancelBtn.classList.toggle('hidden', dl.status !== 'running');
      if (retryBtn) retryBtn.classList.toggle('hidden', dl.status === 'running');
      if (dlBtn) dlBtn.disabled = dl.status === 'running';
    });
  }

  function renderSimpleDownloadBoxes() {
    const rt = state.runtimes;
    const rtOk = (k) => !rt || !!(rt[k] && rt[k].installed);
    const activeKey = state.activeDownload && state.activeDownload.status !== 'done' ? state.activeDownload.key : null;
    const diskSuffix = (m) => (m && typeof m.est_disk_gb === 'number' ? ` (~${m.est_disk_gb.toFixed(1)} GB)` : '');

    // 3D Photo
    const sharp = state.models.find((m) => m.id === 'apple/Sharp' || m.engine === 'ml-sharp');
    const sharpModelOk = !!(sharp && sharp.downloaded);
    const sharpEngineOk = rtOk('sharp');
    const box3d = $('smp-3d-dl-box');
    const btn3d = $('smp-3d-dl-btn');
    const txt3d = $('smp-3d-dl-text');
    if (box3d && btn3d && txt3d) {
      const need3d = (!sharpModelOk || !sharpEngineOk) && state.models.length > 0;
      box3d.classList.toggle('hidden', !need3d && activeKey !== '3d');
      if (sharpModelOk && !sharpEngineOk) {
        txt3d.textContent = 'Install the local ml-sharp 3D runtime once to run your cached model offline.';
        btn3d.textContent = 'Install Engine';
        btn3d.dataset.engine = 'sharp';
        btn3d.dataset.repo = '';
      } else {
        txt3d.textContent = `Download the Apple SHARP 3D engine${diskSuffix(sharp) || ' (~2.8 GB)'} once so it works offline forever.`;
        btn3d.textContent = 'Download Helper';
        btn3d.dataset.engine = '';
        btn3d.dataset.repo = 'apple/Sharp';
      }
    }

    // Bring a Photo to Life
    const bestVid = pickBestModel('i2v', { commercialFirst: true });
    const uncachedVid = !bestVid ? pickRecommendedUncached('i2v', { commercialFirst: true }) : null;
    const ltxEngineOk = rtOk('ltx');
    const boxAnim = $('smp-anim-dl-box');
    const btnAnim = $('smp-anim-dl-btn');
    const txtAnim = $('smp-anim-dl-text');
    if (boxAnim && btnAnim && txtAnim) {
      const needEngineOnly = !!bestVid && !ltxEngineOk;
      const needModel = !bestVid && !!uncachedVid;
      boxAnim.classList.toggle('hidden', !needEngineOnly && !needModel && activeKey !== 'anim');
      if (needEngineOnly) {
        txtAnim.textContent = 'Install the local ltx-2-mlx video runtime once to run your cached model offline.';
        btnAnim.textContent = 'Install Engine';
        btnAnim.dataset.engine = 'ltx';
        btnAnim.dataset.repo = '';
      } else if (uncachedVid) {
        txtAnim.textContent = `Download ${shortModelName(uncachedVid.id)}${diskSuffix(uncachedVid)} once so video creation works offline.`;
        btnAnim.textContent = 'Download Helper';
        btnAnim.dataset.engine = '';
        btnAnim.dataset.repo = uncachedVid.repo_id || uncachedVid.id;
      }
    }

    // Make a Picture
    const bestImg = pickBestModel('image', { commercialFirst: true });
    const uncachedImg = !bestImg ? pickRecommendedUncached('image', { commercialFirst: true }) : null;
    const mlxgenEngineOk = rtOk('mlxgen');
    const boxPic = $('smp-pic-dl-box');
    const btnPic = $('smp-pic-dl-btn');
    const txtPic = $('smp-pic-dl-text');
    if (boxPic && btnPic && txtPic) {
      const needEngineOnly = !!bestImg && !mlxgenEngineOk;
      const needModel = !bestImg && !!uncachedImg;
      boxPic.classList.toggle('hidden', !needEngineOnly && !needModel && activeKey !== 'pic');
      if (needEngineOnly) {
        txtPic.textContent = 'Install the local mlx-gen picture runtime once to run your cached model offline.';
        btnPic.textContent = 'Install Engine';
        btnPic.dataset.engine = 'mlxgen';
        btnPic.dataset.repo = '';
      } else if (uncachedImg) {
        txtPic.textContent = `Download ${shortModelName(uncachedImg.id)}${diskSuffix(uncachedImg)} once so picture creation works offline.`;
        btnPic.textContent = 'Download Helper';
        btnPic.dataset.engine = '';
        btnPic.dataset.repo = uncachedImg.repo_id || uncachedImg.id;
      }
    }

    renderSimpleDownloadProgress();
  }

  function renderSimpleOnboardingAndBadges() {
    const setBadge = (id, ready, readyLabel, setupLabel) => {
      const el = $(id);
      if (!el) return;
      el.textContent = ready ? readyLabel : setupLabel;
      el.classList.toggle('is-ready', !!ready);
      el.classList.toggle('is-setup', !ready);
    };

    if (!state.models.length) {
      setBadge('smp-badge-fix', true, 'Ready Now', 'Ready Now');
      return;
    }

    const rt = state.runtimes;
    const rtOk = (k) => !rt || !!(rt[k] && rt[k].installed);
    const sharp = state.models.find((m) => m.id === 'apple/Sharp' || m.engine === 'ml-sharp');
    const bestVid = pickBestModel('i2v', { commercialFirst: true });
    const bestImg = pickBestModel('image', { commercialFirst: true });

    setBadge('smp-badge-fix', true, 'Ready Now', 'Ready Now');
    setBadge('smp-badge-3d', !!(sharp && sharp.downloaded) && rtOk('sharp'), 'Ready', '1-click setup');
    setBadge('smp-badge-animate', !!bestVid && rtOk('ltx'), 'Ready', '1-click setup');
    setBadge('smp-badge-picture', !!bestImg && rtOk('mlxgen'), 'Ready', '1-click setup');

    const card = $('smp-onboarding-card');
    if (!card) return;
    const starterImg = !bestImg ? pickRecommendedUncached('image', { commercialFirst: true }) : null;
    const needEngineOnly = !!bestImg && !rtOk('mlxgen');
    const shouldShow = !state.smpOnboardDismissed && ((!bestImg && !!starterImg) || needEngineOnly);
    card.classList.toggle('hidden', !shouldShow);
    if (shouldShow) {
      const hw = state.machine && state.machine.summary
        ? state.machine.summary
        : `${(state.machine && state.machine.ram_gb) || 64} GB Unified Memory`;
      const hwEl = $('smp-onboard-hw');
      if (hwEl) hwEl.textContent = hw;
      const dlBtn = $('smp-onboard-dl-btn');
      if (dlBtn) {
        if (needEngineOnly) {
          dlBtn.dataset.repo = '';
          dlBtn.dataset.engine = 'mlxgen';
          dlBtn.textContent = 'Install Picture Engine (mlx-gen)';
        } else {
          dlBtn.dataset.engine = '';
          dlBtn.dataset.repo = starterImg.repo_id || starterImg.id;
          dlBtn.textContent = `Download Starter (${shortModelName(starterImg.id)})`;
        }
      }
    }
  }

  function simpleItemKind(item) {
    if (item.media_type === 'world_3d') return '3D';
    if (item.media_type === 'video') return 'VIDEO';
    return 'PHOTO';
  }

  function simpleItemThumb(item) {
    if (item.media_type === 'world_3d') {
      return item.source_url ? thumbUrl(item.source_url, 360) : '';
    }
    return item.output_url ? thumbUrl(item.output_url, 360) : '';
  }

  function openSimpleHistoryItem(item) {
    if (!item) return;
    if (item.media_type === 'world_3d') {
      state.smp3dItem = item;
      openSimpleView('task', '3d');
      return;
    }
    const list = state.history.filter((h) => h.media_type === 'image' || h.media_type === 'video');
    openLightbox(list, item.id);
  }

  function renderSimpleRecentAndCreations() {
    const items = state.history.filter((h) => h.media_type === 'image' || h.media_type === 'video' || h.media_type === 'world_3d');
    const recentWrap = $('smp-home-recent-wrap');
    const recentGrid = $('smp-home-recent');
    if (recentWrap && recentGrid) {
      recentWrap.classList.toggle('hidden', items.length === 0);
      recentGrid.innerHTML = items.slice(0, 6).map((item) => {
        const src = simpleItemThumb(item);
        const kind = simpleItemKind(item);
        return `
          <div class="smp-mini-card" tabindex="0" role="button" data-smp-open="${escapeHtml(item.id)}">
            <div class="smp-mini-art">
              ${src ? `<img src="${escapeHtml(src)}" loading="lazy" alt="${escapeHtml(item.prompt || (kind === '3D' ? '3D World' : (kind === 'VIDEO' ? 'Generated video' : 'Generated image')))}" />` : `<span class="mono muted">${kind}</span>`}
              <span class="smp-mini-kind">${kind}</span>
              <div class="smp-mini-quickbar">
                <button class="smp-mini-qbtn is-primary" type="button" data-smp-qopen="${escapeHtml(item.id)}">Open</button>
                <button class="smp-mini-qbtn" type="button" data-smp-qfinder="${escapeHtml(item.output_path || '')}">Finder</button>
                <button class="smp-mini-qbtn" type="button" data-smp-qshare="${escapeHtml(item.output_path || '')}">Share</button>
              </div>
            </div>
            <div class="smp-mini-title">${escapeHtml(item.prompt || (kind === '3D' ? '3D Photo' : 'Saved Creation'))}</div>
          </div>
        `;
      }).join('');
      recentGrid.querySelectorAll('[data-smp-open]').forEach((card) => {
        const open = () => {
          const picked = items.find((x) => x.id === card.dataset.smpOpen);
          openSimpleHistoryItem(picked);
        };
        card.addEventListener('click', open);
        card.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            open();
          }
        });
      });
      recentGrid.querySelectorAll('[data-smp-qopen]').forEach((b) => {
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          const picked = items.find((x) => x.id === b.dataset.smpQopen);
          openSimpleHistoryItem(picked);
        });
      });
      recentGrid.querySelectorAll('[data-smp-qfinder]').forEach((b) => {
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          revealInFinder(b.dataset.smpQfinder);
        });
      });
      recentGrid.querySelectorAll('[data-smp-qshare]').forEach((b) => {
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          shareFileNative(b.dataset.smpQshare);
        });
      });
    }

    const cGrid = $('smp-creations-grid');
    if (!cGrid) return;
    const f = state.smpCreationsFilter;
    const q = (state.smpCreationsSearch || '').trim().toLowerCase();
    const sortMode = state.smpCreationsSort || 'newest';
    const filtered = items.filter((h) => {
      if (f === 'favorites' && !h.favorite) return false;
      if (f !== 'all' && f !== 'favorites' && h.media_type !== f) return false;
      if (q) {
        const hay = `${h.prompt || ''} ${h.model || ''} ${h.media_type || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (sortMode === 'oldest') {
      filtered.reverse();
    } else if (sortMode === 'largest') {
      filtered.sort((a, b) => (b.file_size_bytes || 0) - (a.file_size_bytes || 0));
    }

    const batchBar = $('smp-batch-bar');
    const selCount = state.smpSelectedIds.size;
    if (batchBar) {
      batchBar.classList.toggle('hidden', selCount === 0);
      $('smp-batch-count').textContent = `${selCount} selected`;
      $('smp-batch-compare-btn')?.classList.toggle('hidden', selCount !== 2);
    }

    $('smp-creations-count').textContent = `${filtered.length} ${filtered.length === 1 ? 'item' : 'items'}`;
    if (!filtered.length) {
      cGrid.innerHTML = '<div class="smp-empty">No saved creations match this filter yet.</div>';
      return;
    }
    cGrid.innerHTML = filtered.map((item) => {
      const src = simpleItemThumb(item);
      const kind = simpleItemKind(item);
      const title = item.prompt || (kind === '3D' ? '3D Photo' : 'Saved Creation');
      const isFav = !!item.favorite;
      const isSel = state.smpSelectedIds.has(item.id);
      return `
        <div class="smp-creation-card${isSel ? ' is-selected' : ''}">
          <div class="smp-creation-art">
            <div class="smp-card-top-controls">
              <input type="checkbox" class="smp-card-sel" data-smp-sel="${escapeHtml(item.id)}"${isSel ? ' checked' : ''} aria-label="Select creation" />
              <button class="smp-fav-btn${isFav ? ' is-fav' : ''}" type="button" data-smp-fav="${escapeHtml(item.id)}" title="Toggle favorite" aria-label="Toggle favorite">${isFav ? '&#9733;' : '&#9734;'}</button>
            </div>
            ${src ? `<img src="${escapeHtml(src)}" loading="lazy" alt="${escapeHtml(item.prompt || (kind === '3D' ? '3D World' : (kind === 'VIDEO' ? 'Generated video' : 'Generated image')))}" />` : `<span class="mono muted">${kind}</span>`}
            <span class="smp-mini-kind">${kind}</span>
          </div>
          <div class="smp-creation-body">
            <div class="smp-creation-title">${escapeHtml(title)}</div>
            <div class="smp-creation-actions">
              <button class="btn smp-btn-md btn-primary" type="button" data-smp-copen="${escapeHtml(item.id)}">Open</button>
              <a class="btn smp-btn-md" href="${escapeHtml(item.output_url)}" download>Save</a>
              <button class="btn smp-btn-md" type="button" data-smp-reveal="${escapeHtml(item.output_path || '')}">Finder</button>
            </div>
          </div>
        </div>
      `;
    }).join('');
    cGrid.querySelectorAll('[data-smp-copen]').forEach((b) => {
      b.addEventListener('click', () => {
        const picked = filtered.find((x) => x.id === b.dataset.smpCopen);
        openSimpleHistoryItem(picked);
      });
    });
    cGrid.querySelectorAll('[data-smp-reveal]').forEach((b) => {
      b.addEventListener('click', () => revealInFinder(b.dataset.smpReveal));
    });
    cGrid.querySelectorAll('[data-smp-fav]').forEach((b) => {
      b.addEventListener('click', async () => {
        try {
          await api(`/api/history/${encodeURIComponent(b.dataset.smpFav)}/favorite`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
          });
          await refreshHistory();
        } catch (err) { toast(`Favorite failed: ${err.message}`, 'danger'); }
      });
    });
    cGrid.querySelectorAll('[data-smp-sel]').forEach((cb) => {
      cb.addEventListener('change', () => {
        const id = cb.dataset.smpSel;
        if (cb.checked) state.smpSelectedIds.add(id);
        else state.smpSelectedIds.delete(id);
        cb.closest('.smp-creation-card')?.classList.toggle('is-selected', cb.checked);
        const batchBarEl = $('smp-batch-bar');
        const count = state.smpSelectedIds.size;
        if (batchBarEl) {
          batchBarEl.classList.toggle('hidden', count === 0);
          $('smp-batch-count').textContent = `${count} selected`;
          $('smp-batch-compare-btn')?.classList.toggle('hidden', count !== 2);
        }
      });
    });
  }

  function ensureSimple3dViewer() {
    if (state.smp3dViewer) return state.smp3dViewer;
    if (!window.SplatViewer) return null;
    try {
      state.smp3dViewer = new window.SplatViewer($('smp-3d-canvas'), {
        maxPoints: 550000,
        onStats: ({ fps }) => {
          $('smp-3d-stats').textContent = fps ? `Smooth 3D · ${fps} FPS` : 'Drag to look around';
        }
      });
      state.smp3dViewer.setMotionMode(state.smp3dMotion);
    } catch (err) {
      $('smp-3d-stats').textContent = `3D unavailable: ${err.message}`;
      return null;
    }
    return state.smp3dViewer;
  }

  async function loadSimple3dItem(item) {
    if (!item || !item.output_url) return;
    state.smp3dItem = item;
    $('smp-3d-result').classList.remove('hidden');
    $('smp-3d-download').href = item.output_url;
    $('smp-3d-stats').textContent = 'Opening 3D photo…';
    const viewer = ensureSimple3dViewer();
    if (!viewer) return;
    if (state.smp3dLoadedUrl === item.output_url) return;
    try {
      await viewer.loadUrl(item.output_url, 550000);
      state.smp3dLoadedUrl = item.output_url;
      viewer.setMotionMode(state.smp3dMotion);
      $('smp-3d-stats').textContent = 'Ready — drag to tilt or tap Gentle Motion';
    } catch (err) {
      $('smp-3d-stats').textContent = `Could not load 3D photo: ${err.message}`;
      toast(`Could not load 3D photo: ${err.message}`, 'danger');
    }
  }

  async function runSimpleFixPhoto() {
    if (!state.smpFixPath) {
      toast('Choose a photo first.', 'danger');
      return;
    }
    try {
      const res = await api('/api/enhance/photo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          input_image: state.smpFixPath,
          mode: state.smpFixMode,
          scale: 2,
          preset: state.smpFixPreset,
          detail_boost: 0.75,
          denoise_strength: 0.35,
          color_boost: 0.65,
          ai_strength: 0.25,
          prompt: '',
          use_qwen_vision: true
        })
      });
      handleJobSubmission(res, 'Fixing your photo…', () => {
        const newest = state.history.find((h) => h.mode === 'enhance') || state.history.find((h) => h.media_type === 'image');
        if (newest) {
          state.smpFixResult = newest;
          const beforeSrc = state.smpFixUrl || newest.source_url || '';
          const afterSrc = newest.output_url;
          $('smp-fix-res-before').src = beforeSrc;
          $('smp-fix-res-after').src = afterSrc;
          const cb = $('smp-fix-curtain-before');
          const ca = $('smp-fix-curtain-after');
          const curtain = $('smp-fix-curtain');
          if (cb) cb.src = beforeSrc;
          if (ca) ca.src = afterSrc;
          if (curtain) {
            curtain.style.setProperty('--split', '50%');
            curtain.setAttribute('aria-valuenow', '50');
          }
          $('smp-fix-save').href = afterSrc;
          $('smp-fix-result').classList.remove('hidden');
          $('smp-fix-result').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          toast('Your fixed photo is ready!', 'ok');
        }
      });
    } catch (err) {
      toast(`Could not fix photo: ${err.message}`, 'danger');
    }
  }

  async function runSimple3dPhoto() {
    if (state.smp3dVideoPath) {
      const rt = state.runtimes?.room360;
      if (rt && !rt.installed) {
        toast('Install the 360° Room Engine first in Studio Mode -> 3D.', 'danger');
        return;
      }
      try {
        const res = await api('/api/world/build-room', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            video_path: state.smp3dVideoPath,
            photo_paths: [],
            quality: 'balanced',
            room_name: state.smp3dName || 'Room'
          })
        });
        handleJobSubmission(res, 'Building your 360° 3D room…', () => {
          const newest = state.history.find((h) => h.media_type === 'world_3d');
          if (newest) {
            state.smp3dLoadedUrl = '';
            loadSimple3dItem(newest);
            $('smp-3d-result').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            toast('Your 360° 3D room is ready!', 'ok');
          }
        });
      } catch (err) {
        toast(`Could not build 360° room: ${err.message}`, 'danger');
      }
      return;
    }
    if (!state.smp3dPath) {
      toast('Choose a photo, room video, or .PLY / .SPZ file first.', 'danger');
      return;
    }
    const sharp = state.models.find((m) => m.id === 'apple/Sharp' || m.engine === 'ml-sharp');
    if (sharp && !sharp.downloaded) {
      toast('Click Download Helper first to install the 3D engine.', 'danger');
      return;
    }
    try {
      const res = await api('/api/world/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ input_image: state.smp3dPath, device: 'mps' })
      });
      handleJobSubmission(res, 'Creating your 3D photo…', () => {
        const newest = state.history.find((h) => h.media_type === 'world_3d');
        if (newest) {
          state.smp3dLoadedUrl = '';
          loadSimple3dItem(newest);
          $('smp-3d-result').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          toast('Your 3D photo is ready!', 'ok');
        }
      });
    } catch (err) {
      toast(`Could not create 3D photo: ${err.message}`, 'danger');
    }
  }

  async function exportSimple3dVideo() {
    if (!state.smp3dViewer || !state.smp3dLoadedUrl) return;
    const btn = $('smp-3d-export');
    btn.disabled = true;
    const mode = state.smp3dMotion === 'manual' ? 'sway' : state.smp3dMotion;
    toast('Saving a short 3D video clip…');
    try {
      const frames = await (state.smp3dViewer.renderTrajectoryFramesAsync
        ? state.smp3dViewer.renderTrajectoryFramesAsync(mode, 72)
        : state.smp3dViewer.renderTrajectoryFrames(mode, 72));
      const res = await api('/api/world/export-video', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          frames,
          fps: 24,
          prompt: `3D Photo Video (${state.smp3dName || 'photo'})`,
          source_world_id: state.smp3dItem?.id || null
        })
      });
      await refreshHistory();
      toast(`Saved 3D video to My Creations (${fmtTime(res.render_time_sec)}).`, 'ok');
    } catch (err) {
      toast(`Could not save video: ${err.message}`, 'danger');
    } finally {
      btn.disabled = false;
    }
  }

  async function runSimpleAnimatePhoto() {
    if (!state.smpAnimPath && !state.smpAnimVideoPath) {
      toast('Choose a photo or video clip first.', 'danger');
      return;
    }
    const best = pickBestModel('i2v', { commercialFirst: true });
    if (!best) {
      toast('Click Download Helper first to install a video model.', 'danger');
      return;
    }
    const prompt = $('smp-anim-prompt').value.trim() || 'Subtle natural breathing, warm gentle smile, soft natural eye blink, steady camera';
    try {
      let res;
      let label;
      if (state.smpAnimVideoPath) {
        res = await api('/api/generate/video-extend', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            video_path: state.smpAnimVideoPath,
            prompt,
            model: best.id,
            sync_audio: !!state.smpAnimAudio && !!best.supports_audio,
            draft_preview: true,
            extend_sec: 2.0,
            seed: -1
          })
        });
        label = 'Extending your video clip…';
      } else {
        res = await api('/api/generate/video', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            prompt,
            model: best.id,
            sync_audio: !!state.smpAnimAudio && !!best.supports_audio,
            draft_preview: true,
            frames: 97,
            strength: 0.75,
            seed: -1,
            image_path: state.smpAnimPath
          })
        });
        label = 'Bringing your photo to life…';
      }
      handleJobSubmission(res, label, () => {
        const newest = state.history.find((h) => h.media_type === 'video');
        if (newest) {
          state.smpAnimResult = newest;
          $('smp-anim-video').src = newest.output_url;
          $('smp-anim-save').href = newest.output_url;
          $('smp-anim-result').classList.remove('hidden');
          $('smp-anim-result').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          toast('Your video is ready!', 'ok');
        }
      });
    } catch (err) {
      toast(`Could not create video: ${err.message}`, 'danger');
    }
  }

  async function runSimpleMakePicture() {
    const raw = $('smp-pic-prompt').value.trim();
    if (!raw) {
      toast('Tap a starter idea or describe your picture first.', 'danger');
      $('smp-pic-prompt').focus();
      return;
    }
    const best = pickBestModel('image', { commercialFirst: true });
    if (!best) {
      toast('Click Download Helper first to install a picture model.', 'danger');
      return;
    }
    let prompt = `${raw}, ${state.smpPicLook}`;
    try {
      if (state.omlxOnline) {
        try {
          const e = await api('/api/enhance', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              raw_prompt: prompt,
              media_type: 'image',
              sync_audio: false,
              preset_id: state.smpPicCameraFinish ? 'img_true_camera' : 'img_auto'
            })
          });
          if (e.enhanced_prompt) prompt = e.enhanced_prompt;
        } catch {}
      }
      const res = await api('/api/generate/image', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          model: best.id,
          draft_preview: false,
          real_camera_finish: !!state.smpPicCameraFinish,
          input_image: state.smpPicRefPath || '',
          image_strength: state.smpPicRefPath ? Number(state.smpPicRefStrength || 0.6) : 0.75
        })
      });
      handleJobSubmission(res, 'Making your picture…', () => {
        const newest = state.history.find((h) => h.media_type === 'image');
        if (newest) {
          state.smpPicResult = newest;
          $('smp-pic-img').src = newest.output_url;
          $('smp-pic-save').href = newest.output_url;
          $('smp-pic-result').classList.remove('hidden');
          $('smp-pic-result').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          toast('Your picture is ready!', 'ok');
        }
      });
    } catch (err) {
      toast(`Could not make picture: ${err.message}`, 'danger');
    }
  }

  async function refreshStorageSummary() {
    const el = $('sys-storage-summary');
    if (!el) return;
    try {
      const s = await api('/api/storage/summary');
      const free = s.disk?.free_gb != null ? `${Number(s.disk.free_gb).toFixed(1)} GB free` : '';
      el.textContent = `Outputs ${s.outputs_human} · Cache ${s.thumbs_human} · Models ${s.hf_cache_human}${free ? ' · ' + free : ''}`;
      if ($('sys-outputs-dir') && document.activeElement !== $('sys-outputs-dir')) {
        $('sys-outputs-dir').value = state.config.outputs_dir || '';
      }
      if ($('sys-hf-home') && document.activeElement !== $('sys-hf-home')) {
        $('sys-hf-home').value = state.config.hf_home || '';
      }
    } catch {}
  }

  function initFixCurtain() {
    const curtain = $('smp-fix-curtain');
    const grid = $('smp-fix-compare-grid');
    const seg = $('smp-fix-view-seg');
    if (seg) {
      seg.querySelectorAll('button').forEach((btn) => {
        btn.addEventListener('click', () => {
          const view = btn.dataset.fixView;
          seg.querySelectorAll('button').forEach((x) => x.classList.toggle('active', x === btn));
          if (curtain) curtain.classList.toggle('hidden', view !== 'curtain');
          if (grid) grid.classList.toggle('hidden', view !== 'side');
        });
      });
    }
    if (!curtain) return;
    let currentSplit = 50;
    const setSplit = (pct) => {
      currentSplit = Math.max(2, Math.min(98, Math.round(pct)));
      curtain.style.setProperty('--split', `${currentSplit}%`);
      curtain.setAttribute('aria-valuenow', String(currentSplit));
    };
    const updateFromClientX = (clientX) => {
      const rect = curtain.getBoundingClientRect();
      if (!rect.width) return;
      setSplit(((clientX - rect.left) / rect.width) * 100);
    };
    let dragging = false;
    curtain.addEventListener('pointerdown', (e) => {
      dragging = true;
      curtain.focus({ preventScroll: true });
      try { curtain.setPointerCapture(e.pointerId); } catch {}
      updateFromClientX(e.clientX);
    });
    curtain.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      updateFromClientX(e.clientX);
    });
    const endDrag = (e) => {
      if (!dragging) return;
      dragging = false;
      try { curtain.releasePointerCapture(e.pointerId); } catch {}
    };
    curtain.addEventListener('pointerup', endDrag);
    curtain.addEventListener('pointercancel', endDrag);
    curtain.addEventListener('keydown', (e) => {
      const step = e.shiftKey ? 10 : 2;
      if (e.key === 'ArrowLeft') { e.preventDefault(); setSplit(currentSplit - step); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); setSplit(currentSplit + step); }
      else if (e.key === 'Home') { e.preventDefault(); setSplit(5); }
      else if (e.key === 'End') { e.preventDefault(); setSplit(95); }
    });
  }

  function initGlobalDropOverlay() {
    const overlay = $('global-drop-overlay');
    if (!overlay) return;
    let dragDepth = 0;
    const hasFiles = (e) => !!(e.dataTransfer?.types && Array.from(e.dataTransfer.types).includes('Files'));
    const shouldIntercept = (target) => {
      if (state.uiMode !== 'simple') return false;
      if (document.querySelector('.modal-backdrop:not(.hidden)')) return false;
      if (state.smpView === 'task') return false;
      if (target && target.closest && target.closest('.dropzone, .smp-drop, .scn-mini-drop')) return false;
      return true;
    };
    const hideOverlay = () => {
      dragDepth = 0;
      overlay.classList.add('hidden');
      overlay.querySelectorAll('.gdrop-zone').forEach((z) => z.classList.remove('is-over'));
    };

    window.addEventListener('dragenter', (e) => {
      if (!hasFiles(e) || !shouldIntercept(e.target)) return;
      e.preventDefault();
      dragDepth += 1;
      overlay.classList.remove('hidden');
    });
    window.addEventListener('dragover', (e) => {
      if (!hasFiles(e)) return;
      if (!overlay.classList.contains('hidden')) e.preventDefault();
    });
    window.addEventListener('dragleave', (e) => {
      if (!hasFiles(e) || overlay.classList.contains('hidden')) return;
      dragDepth -= 1;
      if (dragDepth <= 0) hideOverlay();
    });
    window.addEventListener('drop', (e) => {
      if (!hasFiles(e)) return;
      if (!e.target.closest?.('.gdrop-zone')) {
        if (!overlay.classList.contains('hidden')) e.preventDefault();
        hideOverlay();
      }
    });
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !overlay.classList.contains('hidden')) hideOverlay();
    });

    overlay.querySelectorAll('.gdrop-zone[data-gdrop]').forEach((zone) => {
      zone.addEventListener('dragenter', (e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        zone.classList.add('is-over');
      });
      zone.addEventListener('dragover', (e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        zone.classList.add('is-over');
      });
      zone.addEventListener('dragleave', () => {
        zone.classList.remove('is-over');
      });
      zone.addEventListener('drop', async (e) => {
        e.preventDefault();
        const target = zone.dataset.gdrop;
        hideOverlay();
        const files = Array.from(e.dataTransfer?.files || []);
        const file = files[0];
        if (!file) return;
        try {
          if (isSplatFile(file)) {
            const item = await importSplatDirectly(file);
            if (item) {
              applyUiMode('simple');
              state.smp3dItem = item;
              openSimpleView('task', '3d');
              await loadSimple3dItem(item);
            }
            return;
          }
          if (target === 'import') {
            await importMediaFile(file);
            applyUiMode('simple');
            openSimpleView('creations');
            return;
          }
          if (isVideoFile(file)) {
            if (target === '3d') {
              const fd = new FormData();
              fd.append('files', file);
              const d = await api('/api/upload/batch', { method: 'POST', body: fd });
              state.smp3dVideoPath = d.video_path || '';
              state.smp3dPath = '';
              state.smp3dUrl = '';
              state.smp3dName = file.name;
              state.smp3dMeta = 'Walkthrough video · Ready for 360° 3D Room';
              state.smp3dItem = null;
              $('smp-3d-result')?.classList.add('hidden');
              renderSimplePickedCard('3d', state.smp3dVideoPath, '', state.smp3dName, state.smp3dMeta);
              applyUiMode('simple');
              openSimpleView('task', '3d');
              return;
            }
            const vr = await uploadVideoFile(file, false);
            if (target === 'animate') {
              state.smpAnimVideoPath = vr.video_path;
              state.smpAnimPath = vr.last_frame_path || vr.first_frame_path;
              state.smpAnimUrl = vr.last_frame_url || vr.first_frame_url;
              state.smpAnimName = file.name;
              state.smpAnimMeta = `${vr.width}×${vr.height} · ${vr.duration_sec}s · Extend video`;
              $('smp-anim-result')?.classList.add('hidden');
              renderSimplePickedCard('anim', state.smpAnimPath, state.smpAnimUrl, state.smpAnimName, state.smpAnimMeta);
            } else {
              state.smpFixPath = vr.first_frame_path; state.smpFixUrl = vr.first_frame_url;
              state.smpFixName = `${file.name} (frame)`; state.smpFixMeta = `${vr.width}×${vr.height}`;
              state.smpFixResult = null;
              $('smp-fix-result')?.classList.add('hidden');
              renderSimplePickedCard('fix', state.smpFixPath, state.smpFixUrl, state.smpFixName, state.smpFixMeta);
            }
            applyUiMode('simple');
            openSimpleView('task', target);
            return;
          }
          const isImg = (file.type && file.type.startsWith('image/')) || /\.(png|jpe?g|webp|heic|heif|avif|bmp|tiff?|gif)$/i.test(file.name || '');
          if (!isImg) {
            toast('Drop a photo (PNG/JPG/WebP/HEIC), video (MP4/MOV/WebM), or 3D (.PLY/.SPZ) file.', 'danger');
            return;
          }
          const d = await uploadFile(file);
          if (!d) return;
          const meta = `${d.width}×${d.height}`;
          if (target === 'fix') {
            state.smpFixPath = d.path; state.smpFixUrl = d.url; state.smpFixName = d.filename; state.smpFixMeta = meta;
            state.smpFixResult = null;
            $('smp-fix-result')?.classList.add('hidden');
            renderSimplePickedCard('fix', d.path, d.url, d.filename, meta);
          } else if (target === '3d') {
            state.smp3dVideoPath = '';
            state.smp3dPath = d.path; state.smp3dUrl = d.url; state.smp3dName = d.filename; state.smp3dMeta = meta;
            state.smp3dItem = null;
            $('smp-3d-result')?.classList.add('hidden');
            renderSimplePickedCard('3d', d.path, d.url, d.filename, meta);
          } else if (target === 'animate') {
            state.smpAnimVideoPath = '';
            state.smpAnimPath = d.path; state.smpAnimUrl = d.url; state.smpAnimName = d.filename; state.smpAnimMeta = meta;
            $('smp-anim-result')?.classList.add('hidden');
            renderSimplePickedCard('anim', d.path, d.url, d.filename, meta);
          }
          applyUiMode('simple');
          openSimpleView('task', target);
        } catch (err) {
          toast(`Upload failed: ${err.message}`, 'danger');
        }
      });
    });
  }

  function bindSimpleEvents() {
    initFixCurtain();
    initGlobalDropOverlay();
    const returnToEasy = () => {
      applyUiMode('simple');
      toast('Switched to Easy Mode', 'ok', 2000);
    };
    $('open-simple-btn').addEventListener('click', returnToEasy);
    $('footer-easy-btn')?.addEventListener('click', returnToEasy);
    $('sys-easy-mode-btn')?.addEventListener('click', returnToEasy);
    $('smp-cmd-btn')?.addEventListener('click', () => toggleCommandPalette());
    $('studio-cmd-btn')?.addEventListener('click', () => toggleCommandPalette());
    $('open-studio-btn').addEventListener('click', () => {
      applyUiMode('studio');
      toast('Studio Mode — press ⌘⇧E or click ← Easy Mode anytime to return', 'ok', 3000);
    });
    $('smp-onboard-dl-btn')?.addEventListener('click', () => {
      const btn = $('smp-onboard-dl-btn');
      if (btn?.dataset.engine) triggerInstallEngine(btn.dataset.engine, 'pic');
      else if (btn?.dataset.repo) triggerDownloadModel(btn.dataset.repo, 'pic');
    });
    $('smp-onboard-models-btn')?.addEventListener('click', () => {
      applyUiMode('studio');
      switchTab('models');
    });
    $('smp-onboard-dismiss')?.addEventListener('click', () => {
      state.smpOnboardDismissed = true;
      $('smp-onboarding-card')?.classList.add('hidden');
    });
    $('smp-ram-warn-dismiss')?.addEventListener('click', () => {
      state.smpRamWarnDismissed = true;
      $('smp-ram-warn')?.classList.add('hidden');
    });
    $('smp-free-ram-btn')?.addEventListener('click', async () => {
      try {
        await api('/api/omlx/offload', { method: 'POST' });
        await refreshStatus();
        toast('Requested RAM free from local LLM.', 'ok');
      } catch (err) { toast(`Free RAM failed: ${err.message}`, 'danger'); }
    });
    $('smp-theme-btn').addEventListener('click', () => applyTheme(state.theme === 'dark' ? 'light' : 'dark'));
    $('smp-gallery-btn').addEventListener('click', () => openSimpleView('creations'));
    $('smp-see-all-btn').addEventListener('click', () => openSimpleView('creations'));
    $('smp-back-btn').addEventListener('click', () => openSimpleView('home'));
    $('smp-creations-back').addEventListener('click', () => openSimpleView('home'));
    $('smp-cancel-btn').addEventListener('click', () => killActiveJob(false));

    document.querySelectorAll('[data-smp-go]').forEach((b) => {
      b.addEventListener('click', () => openSimpleView('task', b.dataset.smpGo));
    });

    // Creations filter, search, sort & batch actions
    document.querySelectorAll('#smp-creations-filter button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#smp-creations-filter button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.smpCreationsFilter = b.dataset.smpFilter;
        renderSimpleRecentAndCreations();
      });
    });
    $('smp-creations-search')?.addEventListener('input', (e) => {
      state.smpCreationsSearch = e.target.value || '';
      renderSimpleRecentAndCreations();
    });
    $('smp-creations-sort')?.addEventListener('change', (e) => {
      state.smpCreationsSort = e.target.value || 'newest';
      renderSimpleRecentAndCreations();
    });
    $('smp-batch-clear-btn')?.addEventListener('click', () => {
      state.smpSelectedIds.clear();
      renderSimpleRecentAndCreations();
    });
    $('smp-batch-compare-btn')?.addEventListener('click', () => {
      const ids = Array.from(state.smpSelectedIds);
      if (ids.length !== 2) return;
      const a = state.history.find((h) => h.id === ids[0]);
      const b = state.history.find((h) => h.id === ids[1]);
      openCompareModal(a, b);
    });
    $('smp-batch-zip-btn')?.addEventListener('click', async () => {
      const ids = Array.from(state.smpSelectedIds);
      if (!ids.length) return;
      try {
        const resp = await fetch('/api/history/export-zip', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids, include_license_sidecar: true })
        });
        if (!resp.ok) {
          const d = await resp.json().catch(() => ({}));
          throw new Error(d.detail || `HTTP ${resp.status}`);
        }
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `ai-media-studio-export-${ids.length}.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 5000);
        toast(`Exported ${ids.length} items with license sidecars.`, 'ok');
      } catch (err) { toast(`ZIP export failed: ${err.message}`, 'danger'); }
    });

    // Fix a Photo
    wireDropzone($('smp-fix-drop'), $('smp-fix-input'), (d) => {
      state.smpFixPath = d.path; state.smpFixUrl = d.url; state.smpFixName = d.filename;
      state.smpFixMeta = `${d.width}×${d.height}`;
      state.smpFixResult = null;
      $('smp-fix-result').classList.add('hidden');
      renderSimplePickedCard('fix', state.smpFixPath, state.smpFixUrl, state.smpFixName, state.smpFixMeta);
    });
    $('smp-fix-replace').addEventListener('click', () => $('smp-fix-input').click());
    $('smp-fix-clear').addEventListener('click', () => {
      state.smpFixPath = ''; state.smpFixUrl = ''; state.smpFixName = ''; state.smpFixMeta = '';
      renderSimplePickedCard('fix', '', '', '', '');
    });
    document.querySelectorAll('#smp-fix-styles button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#smp-fix-styles button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.smpFixMode = b.dataset.fixMode;
        state.smpFixPreset = b.dataset.fixPreset;
      });
    });
    $('smp-fix-go').addEventListener('click', runSimpleFixPhoto);
    $('smp-fix-reveal')?.addEventListener('click', () => revealInFinder(state.smpFixResult?.output_path));
    $('smp-fix-share')?.addEventListener('click', () => shareFileNative(state.smpFixResult?.output_path));
    $('smp-fix-again').addEventListener('click', () => {
      state.smpFixPath = ''; state.smpFixUrl = ''; state.smpFixName = ''; state.smpFixMeta = '';
      $('smp-fix-result').classList.add('hidden');
      renderSimplePickedCard('fix', '', '', '', '');
    });
    $('smp-fix-to-3d').addEventListener('click', () => {
      const it = state.smpFixResult;
      if (!it) return;
      state.smp3dPath = it.output_path || '';
      state.smp3dUrl = it.output_url || '';
      state.smp3dName = (it.output_path || 'fixed.png').split('/').pop();
      state.smp3dMeta = 'From your fixed photo';
      state.smp3dItem = null;
      $('smp-3d-result').classList.add('hidden');
      renderSimplePickedCard('3d', state.smp3dPath, state.smp3dUrl, state.smp3dName, state.smp3dMeta);
      openSimpleView('task', '3d');
    });

    // Helper download / install / cancel / retry wiring
    const wireDlBox = (key, fallbackRepo) => {
      const btn = $(`smp-${key}-dl-btn`);
      btn?.addEventListener('click', () => {
        if (btn.dataset.engine) triggerInstallEngine(btn.dataset.engine, key);
        else triggerDownloadModel(btn.dataset.repo || fallbackRepo, key);
      });
      $(`smp-${key}-dl-cancel`)?.addEventListener('click', () => killActiveJob(false));
      $(`smp-${key}-dl-retry`)?.addEventListener('click', () => {
        const dl = state.activeDownload;
        if (dl && dl.key === key && dl.engine) triggerInstallEngine(dl.engine, key);
        else if (dl && dl.key === key && dl.repoId) triggerDownloadModel(dl.repoId, key);
        else if (btn?.dataset.engine) triggerInstallEngine(btn.dataset.engine, key);
        else triggerDownloadModel(btn?.dataset.repo || fallbackRepo, key);
      });
    };

    // Make a 3D Photo (smart routing: photo, walkthrough video -> 360° room, or .PLY/.SPZ)
    wireDlBox('3d', 'apple/Sharp');
    wireDropzone($('smp-3d-drop'), $('smp-3d-input'), (d) => {
      state.smp3dVideoPath = '';
      state.smp3dPath = d.path; state.smp3dUrl = d.url; state.smp3dName = d.filename;
      state.smp3dMeta = `${d.width}×${d.height}`;
      renderSimplePickedCard('3d', state.smp3dPath, state.smp3dUrl, state.smp3dName, state.smp3dMeta);
    }, {
      onSplat: async (file) => {
        const item = await importSplatDirectly(file);
        if (item) {
          state.smp3dItem = item;
          state.smp3dLoadedUrl = '';
          await loadSimple3dItem(item);
        }
      },
      onVideo: async (file) => {
        const fd = new FormData();
        fd.append('files', file);
        const d = await api('/api/upload/batch', { method: 'POST', body: fd });
        state.smp3dVideoPath = d.video_path || '';
        state.smp3dPath = '';
        state.smp3dUrl = '';
        state.smp3dName = file.name;
        state.smp3dMeta = 'Walkthrough video · Ready for 360° 3D Room';
        renderSimplePickedCard('3d', state.smp3dVideoPath, '', state.smp3dName, state.smp3dMeta);
        toast('Video ready — click Turn Into 3D Photo to build your 360° room.', 'ok');
      }
    });
    $('smp-3d-replace').addEventListener('click', () => $('smp-3d-input').click());
    $('smp-3d-clear').addEventListener('click', () => {
      state.smp3dVideoPath = '';
      state.smp3dPath = ''; state.smp3dUrl = ''; state.smp3dName = ''; state.smp3dMeta = '';
      renderSimplePickedCard('3d', '', '', '', '');
    });
    $('smp-3d-go').addEventListener('click', runSimple3dPhoto);
    const clearSmp3dActive = () => {
      document.querySelectorAll('[data-smp-3d-mode]').forEach((x) => x.classList.remove('active'));
      $('smp-3d-walk-btn')?.classList.remove('active');
      $('smp-3d-dollhouse-btn')?.classList.remove('active');
    };
    document.querySelectorAll('[data-smp-3d-mode]').forEach((b) => {
      b.addEventListener('click', () => {
        clearSmp3dActive();
        b.classList.add('active');
        state.smp3dMotion = b.dataset.smp3dMode;
        if (state.smp3dViewer) {
          if (state.smp3dViewer.cameraMode !== 'orbit') state.smp3dViewer.setCameraMode('orbit');
          state.smp3dViewer.setMotionMode(state.smp3dMotion);
        }
        $('smp-3d-hint').textContent = 'Drag to tilt · Scroll to zoom';
      });
    });
    $('smp-3d-reset').addEventListener('click', () => state.smp3dViewer?.resetCamera());
    $('smp-3d-walk-btn')?.addEventListener('click', () => {
      clearSmp3dActive();
      $('smp-3d-walk-btn')?.classList.add('active');
      state.smp3dViewer?.setCameraMode('walk');
      $('smp-3d-hint').textContent = 'Walk Inside: Drag to look 360° · WASD to walk · Click floor to teleport';
    });
    $('smp-3d-dollhouse-btn')?.addEventListener('click', () => {
      clearSmp3dActive();
      $('smp-3d-dollhouse-btn')?.classList.add('active');
      state.smp3dViewer?.setCameraMode('dollhouse');
      $('smp-3d-hint').textContent = 'Dollhouse: Drag to orbit whole scene · Scroll to zoom';
    });
    $('smp-3d-export').addEventListener('click', exportSimple3dVideo);
    $('smp-3d-reveal')?.addEventListener('click', () => revealInFinder(state.smp3dItem?.output_path));

    // Bring a Photo to Life (or extend a video clip)
    wireDlBox('anim', '');
    wireDropzone($('smp-anim-drop'), $('smp-anim-input'), (d) => {
      state.smpAnimVideoPath = '';
      state.smpAnimPath = d.path; state.smpAnimUrl = d.url; state.smpAnimName = d.filename;
      state.smpAnimMeta = `${d.width}×${d.height}`;
      renderSimplePickedCard('anim', state.smpAnimPath, state.smpAnimUrl, state.smpAnimName, state.smpAnimMeta);
    }, {
      onVideo: async (file) => {
        const vr = await uploadVideoFile(file, false);
        state.smpAnimVideoPath = vr.video_path;
        state.smpAnimPath = vr.last_frame_path || vr.first_frame_path;
        state.smpAnimUrl = vr.last_frame_url || vr.first_frame_url;
        state.smpAnimName = vr.original_name || file.name;
        state.smpAnimMeta = `${vr.width}×${vr.height}${vr.duration_sec ? ` · ${vr.duration_sec}s` : ''} · Will extend clip`;
        renderSimplePickedCard('anim', state.smpAnimPath, state.smpAnimUrl, state.smpAnimName, state.smpAnimMeta);
      }
    });
    $('smp-anim-replace').addEventListener('click', () => $('smp-anim-input').click());
    $('smp-anim-clear').addEventListener('click', () => {
      state.smpAnimVideoPath = '';
      state.smpAnimPath = ''; state.smpAnimUrl = ''; state.smpAnimName = ''; state.smpAnimMeta = '';
      renderSimplePickedCard('anim', '', '', '', '');
    });
    document.querySelectorAll('#smp-anim-chips button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#smp-anim-chips button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        $('smp-anim-prompt').value = b.dataset.motion || '';
      });
    });
    const toggleSmpAudio = () => {
      state.smpAnimAudio = !state.smpAnimAudio;
      $('smp-anim-audio-row').setAttribute('aria-checked', String(state.smpAnimAudio));
      $('smp-anim-audio-box').classList.toggle('checked', state.smpAnimAudio);
    };
    $('smp-anim-audio-row').addEventListener('click', toggleSmpAudio);
    $('smp-anim-audio-row').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleSmpAudio(); }
    });
    $('smp-anim-go').addEventListener('click', runSimpleAnimatePhoto);
    $('smp-anim-reveal')?.addEventListener('click', () => revealInFinder(state.smpAnimResult?.output_path));
    $('smp-anim-share')?.addEventListener('click', () => shareFileNative(state.smpAnimResult?.output_path));
    $('smp-anim-again').addEventListener('click', () => {
      $('smp-anim-video').pause();
      $('smp-anim-result').classList.add('hidden');
    });

    // Make a Picture
    wireDlBox('pic', '');
    document.querySelectorAll('#smp-pic-ideas button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#smp-pic-ideas button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        $('smp-pic-prompt').value = b.dataset.idea || '';
      });
    });
    const syncCameraFinishUi = () => {
      const row = $('smp-pic-camera-finish-row');
      const box = $('smp-pic-camera-finish-box');
      if (row) row.setAttribute('aria-checked', state.smpPicCameraFinish ? 'true' : 'false');
      if (box) box.classList.toggle('checked', !!state.smpPicCameraFinish);
    };
    const camFinishRow = $('smp-pic-camera-finish-row');
    if (camFinishRow) {
      const toggleCamFinish = () => {
        state.smpPicCameraFinish = !state.smpPicCameraFinish;
        syncCameraFinishUi();
      };
      camFinishRow.addEventListener('click', toggleCamFinish);
      camFinishRow.addEventListener('keydown', (e) => {
        if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggleCamFinish(); }
      });
    }
    document.querySelectorAll('#smp-pic-looks button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#smp-pic-looks button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.smpPicLook = b.dataset.look || state.smpPicLook;
        if (b.dataset.cameraFinish !== undefined) {
          state.smpPicCameraFinish = b.dataset.cameraFinish !== '0';
          syncCameraFinishUi();
        }
        renderCustomLooks();
      });
    });
    // Custom Looks ("My Looks")
    $('smp-save-look-btn')?.addEventListener('click', () => {
      $('smp-save-look-form')?.classList.toggle('hidden');
      $('smp-look-style-input').value = state.smpPicLook || '';
      $('smp-look-name-input')?.focus();
    });
    $('smp-look-save-cancel')?.addEventListener('click', () => $('smp-save-look-form')?.classList.add('hidden'));
    $('smp-look-save-confirm')?.addEventListener('click', async () => {
      const name = $('smp-look-name-input').value.trim();
      const style_prompt = $('smp-look-style-input').value.trim();
      if (!name || !style_prompt) { toast('Enter a look name and style keywords.', 'danger'); return; }
      try {
        const d = await api('/api/presets/custom', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, style_prompt })
        });
        state.customPresets = Array.isArray(d.presets) ? d.presets : [];
        $('smp-look-name-input').value = '';
        $('smp-save-look-form')?.classList.add('hidden');
        renderCustomLooks();
        toast(`Saved look "${name}".`, 'ok');
      } catch (err) { toast(`Could not save look: ${err.message}`, 'danger'); }
    });
    // Remix / Variations loop
    $('smp-pic-remix')?.addEventListener('click', () => {
      const it = state.smpPicResult;
      if (!it || !it.output_path) return;
      state.smpPicRefPath = it.output_path;
      state.smpPicRefUrl = it.output_url || '';
      $('smp-pic-ref-thumb').src = state.smpPicRefUrl;
      $('smp-pic-ref-banner').classList.remove('hidden');
      $('smp-pic-prompt').scrollIntoView({ behavior: 'smooth', block: 'center' });
      toast('Remixing from your picture — adjust strength and click Make My Picture.');
    });
    $('smp-pic-ref-strength')?.addEventListener('input', (e) => {
      state.smpPicRefStrength = parseFloat(e.target.value) || 0.6;
      $('smp-pic-ref-val').textContent = `${Math.round(state.smpPicRefStrength * 100)}%`;
    });
    $('smp-pic-ref-clear')?.addEventListener('click', () => {
      state.smpPicRefPath = '';
      state.smpPicRefUrl = '';
      $('smp-pic-ref-banner')?.classList.add('hidden');
    });
    $('smp-pic-plus-btn')?.addEventListener('click', () => $('smp-pic-plus-input')?.click());
    $('smp-pic-plus-input')?.addEventListener('change', async () => {
      const f = $('smp-pic-plus-input').files?.[0];
      $('smp-pic-plus-input').value = '';
      if (!f) return;
      try {
        const d = await uploadFile(f);
        if (!d) return;
        state.smpPicRefPath = d.path;
        state.smpPicRefUrl = d.url;
        $('smp-pic-ref-thumb').src = d.url;
        $('smp-pic-ref-banner').classList.remove('hidden');
        toast('Reference photo attached!', 'ok');
      } catch (err) { toast(`Upload failed: ${err.message}`, 'danger'); }
    });
    $('smp-import-btn')?.addEventListener('click', () => $('gallery-import-input')?.click());
    $('smp-pic-copy-img')?.addEventListener('click', () => copyImageToClipboard(state.smpPicResult?.output_url));
    $('smp-pic-copy-prompt')?.addEventListener('click', () => copyTextToClipboard(state.smpPicResult?.prompt || $('smp-pic-prompt').value, 'Prompt'));
    $('smp-pic-reveal')?.addEventListener('click', () => revealInFinder(state.smpPicResult?.output_path));
    $('smp-pic-share')?.addEventListener('click', () => shareFileNative(state.smpPicResult?.output_path));
    // Lightbox quick actions
    $('lb-copy-img')?.addEventListener('click', () => copyImageToClipboard(state.lbItems[state.lbIndex]?.output_url));
    $('lb-copy-prompt')?.addEventListener('click', () => copyTextToClipboard(state.lbItems[state.lbIndex]?.prompt, 'Prompt'));
    $('lb-share-btn')?.addEventListener('click', () => shareFileNative(state.lbItems[state.lbIndex]?.output_path));
    $('lb-grab-frame-btn')?.addEventListener('click', () => {
      const vid = $('lb-media-wrap')?.querySelector('video');
      if (!vid) { toast('Open a video first to grab a frame.'); return; }
      const c = document.createElement('canvas');
      c.width = vid.videoWidth || 1280;
      c.height = vid.videoHeight || 720;
      c.getContext('2d').drawImage(vid, 0, 0, c.width, c.height);
      c.toBlob((blob) => {
        if (!blob) return;
        const a = document.createElement('a');
        const url = URL.createObjectURL(blob);
        a.href = url;
        a.download = `frame_${Math.round((vid.currentTime || 0) * 1000)}ms.png`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 5000); // delayed revoke, same pattern as the ZIP export
        toast('Captured current video frame as PNG.', 'ok');
      }, 'image/png');
    });
    $('lb-reveal-btn')?.addEventListener('click', () => revealInFinder(state.lbItems[state.lbIndex]?.output_path));
    // HF Token modal
    $('hf-token-save-btn')?.addEventListener('click', async () => {
      const token = $('hf-token-input').value.trim();
      const errEl = $('hf-token-err');
      try {
        await api('/api/hf-token', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token })
        });
        state.hfTokenPresent = true;
        errEl?.classList.add('hidden');
        $('hf-token-modal').classList.add('hidden');
        toast('Hugging Face token saved (0600).', 'ok');
        const pending = state.pendingGatedDownload;
        state.pendingGatedDownload = null;
        if (pending) triggerDownloadModel(pending.repoId, pending.boxKey);
      } catch (err) {
        if (errEl) { errEl.textContent = err.message; errEl.classList.remove('hidden'); }
      }
    });
    $('hf-token-remove-btn')?.addEventListener('click', async () => {
      try {
        await api('/api/hf-token', { method: 'DELETE' });
        state.hfTokenPresent = false;
        $('hf-token-input').value = '';
        toast('Saved token removed.');
      } catch (err) { toast(`Remove failed: ${err.message}`, 'danger'); }
    });
    $('smp-pic-go').addEventListener('click', runSimpleMakePicture);
    $('smp-pic-again').addEventListener('click', () => {
      $('smp-pic-result').classList.add('hidden');
      $('smp-pic-prompt').focus();
    });
    $('smp-pic-to-3d').addEventListener('click', () => {
      const it = state.smpPicResult;
      if (!it) return;
      state.smp3dPath = it.output_path || '';
      state.smp3dUrl = it.output_url || '';
      state.smp3dName = (it.output_path || 'picture.png').split('/').pop();
      state.smp3dMeta = 'From your new picture';
      state.smp3dItem = null;
      $('smp-3d-result').classList.add('hidden');
      renderSimplePickedCard('3d', state.smp3dPath, state.smp3dUrl, state.smp3dName, state.smp3dMeta);
      openSimpleView('task', '3d');
    });
    $('smp-pic-to-anim').addEventListener('click', () => {
      const it = state.smpPicResult;
      if (!it) return;
      state.smpAnimPath = it.output_path || '';
      state.smpAnimUrl = it.output_url || '';
      state.smpAnimName = (it.output_path || 'picture.png').split('/').pop();
      state.smpAnimMeta = 'From your new picture';
      $('smp-anim-result').classList.add('hidden');
      renderSimplePickedCard('anim', state.smpAnimPath, state.smpAnimUrl, state.smpAnimName, state.smpAnimMeta);
      openSimpleView('task', 'animate');
    });
  }

  /* ---------------- Event Binding ---------------- */
  function bindEvents() {
    bindSimpleEvents();
    // Tabs
    document.querySelectorAll('.nav-tab').forEach((b) => b.addEventListener('click', () => switchTab(b.dataset.tab)));

    // Theme
    $('theme-toggle-btn').addEventListener('click', () => {
      applyTheme(state.theme === 'dark' ? 'light' : 'dark');
    });

    // System Popover
    $('sys-toggle-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      const open = $('sys-popover').classList.toggle('hidden') === false;
      $('sys-toggle-btn').setAttribute('aria-expanded', String(open));
    });
    document.addEventListener('click', (e) => {
      const pop = $('sys-popover');
      if (!pop.classList.contains('hidden') && !pop.contains(e.target) && !e.target.closest('#sys-toggle-btn')) {
        pop.classList.add('hidden');
        $('sys-toggle-btn').setAttribute('aria-expanded', 'false');
      }
    });

    $('sys-offline-switch').addEventListener('click', async () => {
      const next = !state.config.offline_lock;
      try {
        await api('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ offline_lock: next }) });
        await refreshStatus();
        toast(`Offline Lock ${next ? 'enabled' : 'disabled'}.`);
      } catch (err) { toast(`Config error: ${err.message}`, 'danger'); }
    });
    $('sys-offload-switch').addEventListener('click', async () => {
      const next = !state.config.auto_offload_omlx;
      try {
        await api('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ auto_offload_omlx: next }) });
        await refreshStatus();
        toast(`Auto-Offload LLM ${next ? 'enabled' : 'disabled'}.`);
      } catch (err) { toast(`Config error: ${err.message}`, 'danger'); }
    });
    $('sys-commercial-switch')?.addEventListener('click', async () => {
      const next = !state.config.commercial_only;
      try {
        await api('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ commercial_only: next }) });
        await refreshStatus();
        renderSimpleDownloadBoxes();
        renderSimpleOnboardingAndBadges();
        toast(`Commercial-Only Mode ${next ? 'enabled' : 'disabled'}.`, 'ok');
      } catch (err) { toast(`Config error: ${err.message}`, 'danger'); }
    });
    document.querySelectorAll('#sys-quant-seg button').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ltx_default_quant: btn.dataset.quant }) });
          await refreshStatus();
          toast(`LTX default set to ${btn.dataset.quant.toUpperCase()}.`);
        } catch (err) { toast(`Config error: ${err.message}`, 'danger'); }
      });
    });
    $('sys-open-logs-btn').addEventListener('click', () => {
      $('sys-popover').classList.add('hidden');
      $('logs-drawer').classList.remove('hidden');
      renderLogs();
    });
    $('sys-reclaim-btn')?.addEventListener('click', async () => {
      try {
        const res = await api('/api/storage/reclaim', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ targets: ['thumbs', 'uploads'] })
        });
        const warns = Array.isArray(res.warnings) ? res.warnings : [];
        if (warns.length) {
          toast(warns.join(' '), 'danger', 8000);
        } else {
          toast(`Reclaimed ${res.mb_freed} MB of temp cache.`, 'ok');
        }
        await refreshStorageSummary();
      } catch (err) { toast(`Reclaim failed: ${err.message}`, 'danger'); }
    });
    $('sys-save-paths-btn')?.addEventListener('click', async () => {
      const outputs_dir = $('sys-outputs-dir')?.value.trim() || '';
      const hf_home = $('sys-hf-home')?.value.trim() || '';
      try {
        await api('/api/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ outputs_dir, hf_home })
        });
        await refreshStatus();
        toast('Storage paths saved. Restart app to apply new directories.', 'ok', 4000);
      } catch (err) { toast(`Invalid path: ${err.message}`, 'danger'); }
    });
    $('sys-toggle-btn')?.addEventListener('click', () => {
      setTimeout(() => {
        if (!$('sys-popover').classList.contains('hidden')) refreshStorageSummary();
      }, 0);
    });
    $('sys-install-all-btn')?.addEventListener('click', () => {
      $('sys-popover').classList.add('hidden');
      triggerInstallEngine('all', null);
    });
    $('sys-copy-diag-btn')?.addEventListener('click', async () => {
      $('sys-popover').classList.add('hidden');
      try {
        const diag = await api('/api/diagnostics');
        await navigator.clipboard.writeText(JSON.stringify(diag, null, 2));
        toast('Sanitized diagnostics copied to clipboard.', 'ok');
      } catch (err) { toast(`Diagnostics copy failed: ${err.message}`, 'danger'); }
    });
    $('sys-audit-btn')?.addEventListener('click', async () => {
      $('sys-popover').classList.add('hidden');
      try {
        const r = await api('/api/security/self-audit', { method: 'POST' });
        toast(r.all_ok
          ? `Privacy audit PASS (offline=1, cfg=${r.config_mode}, loopback)`
          : `Privacy audit warning: ${JSON.stringify(r)}`, r.all_ok ? 'ok' : 'danger', 5500);
      } catch (err) { toast(`Audit failed: ${err.message}`, 'danger'); }
    });
    $('sys-clean-incomplete-btn')?.addEventListener('click', async () => {
      $('sys-popover').classList.add('hidden');
      try {
        const r = await api('/api/models/clean-incomplete', { method: 'POST' });
        toast(r.removed ? `Removed ${r.removed} partial downloads (${r.mb_freed} MB freed).` : 'No stalled partial downloads found.', 'ok');
      } catch (err) { toast(`Clean failed: ${err.message}`, 'danger'); }
    });
    $('sys-export-ws-btn')?.addEventListener('click', () => {
      $('sys-popover').classList.add('hidden');
      const a = document.createElement('a');
      a.href = '/api/workspace/export';
      a.download = 'ai-media-studio-workspace-backup.json';
      document.body.appendChild(a);
      a.click();
      a.remove();
      toast('Exported workspace backup (zero secrets).', 'ok');
    });
    $('sys-release-download-btn')?.addEventListener('click', async () => {
      const btn = $('sys-release-download-btn');
      const dmgUrl = btn?.dataset.dmgUrl;
      const shaUrl = btn?.dataset.shaUrl || null;
      if (!dmgUrl) return;
      const allowed = await confirmOnlineAction({
        action: 'Download & verify latest release DMG',
        target: 'github.com'
      });
      if (!allowed) return;
      btn.disabled = true;
      toast('Downloading release DMG and verifying SHA-256…');
      try {
        const res = await api('/api/app/download-release', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ allow_online_once: true, dmg_url: dmgUrl, sha256_url: shaUrl, reveal: true })
        });
        toast(`Update downloaded${res.verified ? ' & SHA-256 verified' : ''}! Revealed in Finder.`, 'ok', 6000);
      } catch (err) {
        toast(`Update download failed: ${err.message}`, 'danger', 6000);
      } finally {
        btn.disabled = false;
      }
    });
    $('sys-check-release-btn')?.addEventListener('click', () => {
      $('sys-popover').classList.add('hidden');
      checkForReleaseUpdate();
    });
    $('sys-update-btn').addEventListener('click', () => {
      $('sys-popover').classList.add('hidden');
      triggerStudioUpdate();
    });
    $('sys-kill-btn').addEventListener('click', () => {
      $('sys-popover').classList.add('hidden');
      killActiveJob(true);
    });
    $('topbar-stop-btn').addEventListener('click', () => killActiveJob(false));
    $('footer-queue-clear').addEventListener('click', async () => {
      try {
        const res = await api('/api/jobs/queue/clear', { method: 'POST' });
        toast(`Cleared ${res.cleared || 0} queued job${res.cleared === 1 ? '' : 's'}.`);
        refreshStatus();
      } catch (err) { toast(`Clear queue failed: ${err.message}`, 'danger'); }
    });

    // Logs drawer
    $('logs-toggle-btn').addEventListener('click', () => { $('logs-drawer').classList.toggle('hidden'); renderLogs(); });
    $('logs-close-btn').addEventListener('click', () => $('logs-drawer').classList.add('hidden'));
    $('logs-clear-btn').addEventListener('click', () => { state.logs = []; renderLogs(); });

    // Filmstrip scroll buttons
    document.querySelectorAll('[data-scroll-strip]').forEach((b) => {
      b.addEventListener('click', () => {
        const el = $(b.dataset.scrollStrip);
        if (el) el.scrollBy({ left: Number(b.dataset.dir) * 240, behavior: 'smooth' });
      });
    });

    // Easy view events
    document.querySelectorAll('#easy-mode-group .easy-mode-btn').forEach((b) => {
      b.addEventListener('click', () => setEasyMode(b.dataset.easyMode));
    });
    wireDropzone($('easy-dropzone'), $('easy-file-input'), (d) => {
      state.easyFramePath = d.path;
      state.easyFrameUrl = d.url;
      state.easyFrameName = d.filename;
      state.easyFrameMeta = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
      renderEasyUploadState();
    });
    $('easy-plus-btn')?.addEventListener('click', () => $('easy-plus-input')?.click());
    $('easy-plus-input')?.addEventListener('change', async () => {
      const files = Array.from($('easy-plus-input').files || []);
      $('easy-plus-input').value = '';
      if (!files.length) return;
      try {
        await routeDroppedFiles(files, (d) => {
          state.easyFramePath = d.path;
          state.easyFrameUrl = d.url;
          state.easyFrameName = d.filename;
          state.easyFrameMeta = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
          setEasyMode('i2v');
        }, {
          onVideo: async (file) => {
            const vr = await uploadVideoFile(file, false);
            state.vidUploadedVideo = { ...vr, action: 'extend' };
            renderVidUploadedVideoCard();
            switchTab('video');
            toast('Video loaded! Click Generate Video to extend, or pick 1st/Last Frame.', 'ok');
          }
        });
      } catch (err) { toast(`Upload failed: ${err.message}`, 'danger'); }
    });
    $('img-plus-btn')?.addEventListener('click', () => $('img-i2i-input')?.click());
    $('easy-replace-btn').addEventListener('click', () => $('easy-file-input').click());
    $('easy-clear-btn').addEventListener('click', () => {
      state.easyFramePath = ''; state.easyFrameUrl = ''; state.easyFrameName = ''; state.easyFrameMeta = '';
      renderEasyUploadState();
    });
    $('easy-go-btn').addEventListener('click', runEasyGenerate);
    $('easy-stop-btn').addEventListener('click', () => killActiveJob(false));

    // Image view events
    document.querySelectorAll('#img-level-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        state.imgPro = b.dataset.level === 'pro';
        LS.set('studio_img_pro', state.imgPro ? '1' : '0');
        applyLevelToggle('image', state.imgPro);
      });
    });
    document.querySelectorAll('.acc-head').forEach((h) => {
      h.addEventListener('click', () => h.parentElement.classList.toggle('open'));
    });
    $('img-model-select').addEventListener('change', syncImageModelMeta);
    $('img-dl-btn').addEventListener('click', () => triggerDownloadModel($('img-model-select').value));
    document.querySelectorAll('#img-quality-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#img-quality-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.imgQuality = b.dataset.quality;
        updateImageResReadout();
        syncImageModelMeta();
      });
    });
    document.querySelectorAll('#img-aspect-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#img-aspect-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.imgAspect = b.dataset.aspect;
        updateImageResReadout();
      });
    });
    document.querySelectorAll('#img-batch-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#img-batch-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.imgBatch = Number(b.dataset.batch) || 1;
      });
    });
    wireDropzone($('img-i2i-drop'), $('img-i2i-input'), (d) => {
      state.imgI2IPath = d.path;
      $('img-i2i-drop').classList.add('hidden');
      $('img-i2i-card').classList.remove('hidden');
      $('img-i2i-thumb').src = d.url;
      $('img-i2i-name').textContent = d.filename;
      $('img-i2i-meta').textContent = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
      // Ensure the Reference Image accordion is open so the user sees their attached photo even in Basic mode
      $('img-i2i-card').closest('.acc')?.classList.add('open');
    });
    $('img-i2i-clear').addEventListener('click', () => {
      state.imgI2IPath = '';
      $('img-i2i-card').classList.add('hidden');
      $('img-i2i-drop').classList.remove('hidden');
    });
    $('img-lora-scale').addEventListener('input', (e) => { $('img-lora-scale-val').textContent = Number(e.target.value).toFixed(2); });
    $('img-strength').addEventListener('input', (e) => { $('img-strength-val').textContent = Number(e.target.value).toFixed(2); });
    $('img-steps').addEventListener('input', (e) => { $('img-steps-val').textContent = e.target.value; });
    $('img-rand-seed').addEventListener('click', () => { $('img-seed').value = String(Math.floor(Math.random() * 2147483647)); });
    $('img-rewrite-btn').addEventListener('click', () => rewritePrompt('image'));
    $('img-undo-btn').addEventListener('click', () => {
      if (state.imgPromptPrev !== null) { $('img-prompt').value = state.imgPromptPrev; state.imgPromptPrev = null; $('img-undo-btn').classList.add('hidden'); }
    });
    $('img-gen-btn').addEventListener('click', runImageGenerate);
    $('img-stop-btn').addEventListener('click', () => killActiveJob(false));
    const syncImgCameraFinishUi = () => {
      const row = $('img-camera-finish-row');
      const box = $('img-camera-finish-box');
      if (row) row.setAttribute('aria-checked', String(!!state.imgCameraFinish));
      if (box) {
        box.classList.toggle('checked', !!state.imgCameraFinish);
        box.innerHTML = state.imgCameraFinish ? '<svg class="ico ico-sm" viewBox="0 0 12 12"><path d="M2 6l3 3 5-6" stroke-width="1.8"/></svg>' : '';
      }
    };
    const toggleImgCameraFinish = () => {
      state.imgCameraFinish = !state.imgCameraFinish;
      syncImgCameraFinishUi();
    };
    $('img-camera-finish-row').addEventListener('click', toggleImgCameraFinish);
    $('img-camera-finish-row').addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggleImgCameraFinish(); } });

    // Video view events
    document.querySelectorAll('#vid-level-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        state.vidPro = b.dataset.level === 'pro';
        LS.set('studio_vid_pro', state.vidPro ? '1' : '0');
        applyLevelToggle('video', state.vidPro);
      });
    });
    $('vid-model-select').addEventListener('change', syncVideoModelMeta);
    $('vid-dl-btn').addEventListener('click', () => triggerDownloadModel($('vid-model-select').value));
    document.querySelectorAll('#vid-quality-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#vid-quality-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.vidQuality = b.dataset.quality;
        updateVideoResReadout();
      });
    });
    document.querySelectorAll('#vid-aspect-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#vid-aspect-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.vidAspect = b.dataset.aspect;
        updateVideoResReadout();
      });
    });
    $('vid-frames').addEventListener('input', (e) => {
      const f = Number(e.target.value);
      $('vid-frames-val').textContent = `${f}f · ${((f - 1) / 24).toFixed(1)}s`;
    });
    const toggleVidAudio = () => {
      if ($('vid-audio-row').classList.contains('disabled')) return;
      state.vidAudio = !state.vidAudio;
      $('vid-audio-row').dataset.userOff = state.vidAudio ? '0' : '1';
      renderVidAudioCheckbox();
    };
    $('vid-audio-row').addEventListener('click', toggleVidAudio);
    $('vid-audio-row').addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggleVidAudio(); } });
    $('vid-plus-btn')?.addEventListener('click', () => $('vid-video-input')?.click());
    $('vid-video-input')?.addEventListener('change', async () => {
      const f = $('vid-video-input').files?.[0];
      $('vid-video-input').value = '';
      if (!f) return;
      try {
        if (isVideoFile(f)) {
          const vr = await uploadVideoFile(f, false);
          state.vidUploadedVideo = { ...vr, action: 'extend' };
          renderVidUploadedVideoCard();
          toast('Video ready — click Generate Video to extend, or choose 1st/Last Frame.', 'ok');
        } else {
          const d = await uploadFile(f);
          if (!d) return;
          state.vidUploadedVideo = null;
          renderVidUploadedVideoCard();
          state.vidI2VPath = d.path;
          $('vid-i2v-drop').classList.add('hidden');
          $('vid-i2v-card').classList.remove('hidden');
          $('vid-i2v-thumb').src = d.url;
          $('vid-i2v-name').textContent = d.filename;
          $('vid-i2v-meta').textContent = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
          $('vid-i2v-card').closest('.acc')?.classList.add('open');
          updateVideoResReadout();
        }
      } catch (err) { toast(`Upload failed: ${err.message}`, 'danger'); }
    });
    $('vid-uv-extend-btn')?.addEventListener('click', () => setVidUploadedVideoAction('extend'));
    $('vid-uv-first-btn')?.addEventListener('click', () => setVidUploadedVideoAction('first'));
    $('vid-uv-last-btn')?.addEventListener('click', () => setVidUploadedVideoAction('last'));
    $('vid-uv-clear-btn')?.addEventListener('click', () => {
      state.vidUploadedVideo = null;
      renderVidUploadedVideoCard();
    });
    wireDropzone($('vid-i2v-drop'), $('vid-i2v-input'), (d) => {
      state.vidUploadedVideo = null;
      renderVidUploadedVideoCard();
      state.vidI2VPath = d.path;
      $('vid-i2v-drop').classList.add('hidden');
      $('vid-i2v-card').classList.remove('hidden');
      $('vid-i2v-thumb').src = d.url;
      $('vid-i2v-name').textContent = d.filename;
      $('vid-i2v-meta').textContent = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
      updateVideoResReadout();
    }, {
      onVideo: async (file) => {
        const vr = await uploadVideoFile(file, false);
        state.vidUploadedVideo = { ...vr, action: 'extend' };
        renderVidUploadedVideoCard();
        toast('Video ready — click Generate Video to extend, or choose 1st/Last Frame.', 'ok');
      }
    });
    $('vid-i2v-clear').addEventListener('click', () => {
      state.vidI2VPath = '';
      $('vid-i2v-card').classList.add('hidden');
      $('vid-i2v-drop').classList.remove('hidden');
      updateVideoResReadout();
    });
    wireDropzone($('vid-end-drop'), $('vid-end-input'), (d) => {
      state.vidEndPath = d.path;
      $('vid-end-drop').classList.add('hidden');
      $('vid-end-card').classList.remove('hidden');
      $('vid-end-thumb').src = d.url;
      $('vid-end-name').textContent = d.filename;
      $('vid-end-meta').textContent = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
    });
    $('vid-end-clear').addEventListener('click', () => {
      state.vidEndPath = '';
      $('vid-end-card').classList.add('hidden');
      $('vid-end-drop').classList.remove('hidden');
    });
    $('vid-suggest-motion-btn').addEventListener('click', async () => {
      if (!state.vidI2VPath) return;
      try {
        const d = await api('/api/qwen/i2v-motion', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ image_path: state.vidI2VPath, user_hint: $('vid-prompt').value.trim(), sync_audio: !!state.vidAudio })
        });
        const mp = d.motion_prompt || d.prompt || '';
        if (mp) { $('vid-prompt').value = mp; toast('Motion prompt suggested.', 'ok'); }
      } catch (err) { toast(`Motion suggest failed: ${err.message}`, 'danger'); }
    });
    $('vid-lora-scale').addEventListener('input', (e) => { $('vid-lora-scale-val').textContent = Number(e.target.value).toFixed(2); });
    $('vid-strength').addEventListener('input', (e) => { $('vid-strength-val').textContent = Number(e.target.value).toFixed(2); });
    $('vid-rand-seed').addEventListener('click', () => { $('vid-seed').value = String(Math.floor(Math.random() * 2147483647)); });
    $('vid-rewrite-btn').addEventListener('click', () => rewritePrompt('video'));
    $('vid-undo-btn').addEventListener('click', () => {
      if (state.vidPromptPrev !== null) { $('vid-prompt').value = state.vidPromptPrev; state.vidPromptPrev = null; $('vid-undo-btn').classList.add('hidden'); }
    });
    $('vid-gen-btn').addEventListener('click', runVideoGenerate);
    $('vid-stop-btn').addEventListener('click', () => killActiveJob(false));

    // Scene view events
    $('scn-quick-angles-btn').addEventListener('click', () => runQuickCharacterAngles(null));
    $('scn-quick-angles-input').addEventListener('change', async () => {
      const f = $('scn-quick-angles-input').files?.[0];
      $('scn-quick-angles-input').value = '';
      if (!f) return;
      try {
        const d = await uploadFile(f);
        if (d) await runQuickCharacterAngles(d);
      } catch (err) { toast(`Upload failed: ${err.message}`, 'danger'); }
    });
    $('scn-brief').addEventListener('input', (e) => { state.scene.brief = e.target.value; saveSceneState(); });
    $('scn-plan-btn').addEventListener('click', () => runSceneAutoPlan(false));
    wireDropzone($('scn-anchor-drop'), $('scn-anchor-input'), (d) => {
      state.scene.anchorPath = d.path; state.scene.anchorUrl = d.url; state.scene.anchorName = d.filename;
      saveSceneState(); renderSceneRail();
    });
    $('scn-anchor-replace-btn').addEventListener('click', () => $('scn-anchor-input').click());
    $('scn-anchor-gen-btn').addEventListener('click', () => queueSceneAnchor(false));
    $('scn-anchor-clear-btn').addEventListener('click', () => {
      state.scene.anchorPath = ''; state.scene.anchorUrl = ''; state.scene.anchorName = '';
      saveSceneState(); renderSceneRail();
    });
    wireDropzone($('scn-loc-drop'), $('scn-loc-input'), (d) => {
      state.scene.locPath = d.path; state.scene.locUrl = d.url; state.scene.locName = d.filename;
      saveSceneState(); renderSceneRail();
    });
    $('scn-loc-clear-btn').addEventListener('click', () => {
      state.scene.locPath = ''; state.scene.locUrl = ''; state.scene.locName = '';
      saveSceneState(); renderSceneRail();
    });
    $('scn-beat-file-input').addEventListener('change', async () => {
      const f = $('scn-beat-file-input').files?.[0];
      $('scn-beat-file-input').value = '';
      const idx = state.sceneUploadBeatIdx;
      state.sceneUploadBeatIdx = null;
      if (!f || idx === null || !state.scene.beats[idx]) return;
      try {
        const d = await uploadFile(f);
        if (d) {
          state.scene.beats[idx].imagePath = d.path;
          state.scene.beats[idx].imageUrl = d.url;
          saveSceneState();
          renderSceneBeats();
        }
      } catch (err) { toast(`Upload failed: ${err.message}`, 'danger'); }
    });
    document.querySelectorAll('#scn-preset-list .scn-preset-btn').forEach((b) => {
      b.addEventListener('click', () => {
        const preset = b.dataset.scnPreset;
        if (!SCENE_PRESET_DEFAULTS[preset]) return;
        state.scene.preset = preset;
        state.scene.beats = JSON.parse(JSON.stringify(SCENE_PRESET_DEFAULTS[preset]));
        state.scene.selectedBeatIdx = 0;
        saveSceneState();
        renderSceneAll();
        if (state.scene.brief.trim()) runSceneAutoPlan(true);
      });
    });
    document.querySelectorAll('#scn-mode-seg button').forEach((b) => {
      b.addEventListener('click', () => { state.scene.mode = b.dataset.scnMode; saveSceneState(); renderSceneRail(); renderSceneTimeline(); });
    });
    document.querySelectorAll('#scn-aspect-seg button').forEach((b) => {
      b.addEventListener('click', () => { state.scene.aspect = b.dataset.scnAspect; saveSceneState(); renderSceneRail(); });
    });
    document.querySelectorAll('#scn-qual-seg button').forEach((b) => {
      b.addEventListener('click', () => { state.scene.qual = b.dataset.scnQual; saveSceneState(); renderSceneRail(); });
    });
    document.querySelectorAll('#scn-dur-seg button').forEach((b) => {
      b.addEventListener('click', () => { state.scene.frames = Number(b.dataset.scnFrames) || 97; saveSceneState(); renderSceneRail(); renderSceneBeats(); renderSceneTimeline(); });
    });
    const toggleScnAudio = () => {
      state.scene.audio = !state.scene.audio;
      saveSceneState();
      renderSceneRail();
    };
    $('scn-audio-row').addEventListener('click', toggleScnAudio);
    $('scn-audio-row').addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggleScnAudio(); } });
    $('scn-model-select')?.addEventListener('change', (e) => {
      state.scene.modelId = e.target.value || '';
      saveSceneState();
      renderSceneRail();
    });
    document.querySelectorAll('#scn-i2i-mode-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        state.scene.i2iMode = b.dataset.scnI2i || 'auto';
        saveSceneState();
        renderSceneRail();
      });
    });
    $('scn-strength')?.addEventListener('change', (e) => {
      const v = Number(e.target.value);
      if (Number.isFinite(v)) state.scene.strength = Math.max(0.05, Math.min(1.0, v));
      saveSceneState();
    });
    $('scn-guidance')?.addEventListener('change', (e) => {
      const v = Number(e.target.value);
      if (Number.isFinite(v)) state.scene.guidance = Math.max(0, Math.min(10, v));
      saveSceneState();
    });
    $('scn-steps')?.addEventListener('change', (e) => {
      const v = Number(e.target.value);
      if (Number.isFinite(v)) state.scene.steps = Math.max(0, Math.min(50, Math.floor(v)));
      saveSceneState();
    });
    $('scn-quantize-select')?.addEventListener('change', (e) => {
      state.scene.quantize = e.target.value;
      saveSceneState();
    });
    $('scn-seed')?.addEventListener('change', (e) => {
      const v = parseInt(e.target.value, 10);
      state.scene.seed = Number.isFinite(v) && v >= 0 ? v : 424242;
      saveSceneState();
    });
    $('scn-seed-rand')?.addEventListener('click', () => {
      state.scene.seed = Math.floor(Math.random() * 2147483647);
      saveSceneState();
      renderSceneRail();
    });
    const toggleScnSeedLock = () => {
      state.scene.lockSeed = !(state.scene.lockSeed !== false);
      saveSceneState();
      renderSceneRail();
    };
    $('scn-seed-lock-row')?.addEventListener('click', toggleScnSeedLock);
    $('scn-seed-lock-row')?.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggleScnSeedLock(); } });
    const toggleScnAngleLora = () => {
      state.scene.useMultiAngleLora = !(state.scene.useMultiAngleLora !== false);
      saveSceneState();
      renderSceneRail();
    };
    $('scn-angle-lora-row')?.addEventListener('click', toggleScnAngleLora);
    $('scn-angle-lora-row')?.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggleScnAngleLora(); } });
    document.querySelectorAll('#scn-view-seg button').forEach((b) => {
      b.addEventListener('click', () => { state.scene.view = b.dataset.scnView; saveSceneState(); applySceneViewToggle(); });
    });
    $('scn-add-beat-btn').addEventListener('click', () => {
      if (state.scene.beats.length >= 6) { toast('Max 6 shots per scene.', 'danger'); return; }
      state.scene.beats.splice(state.scene.beats.length - 1, 0, {
        shot: 'MEDIUM',
        binding: 'guide',
        strength: 0.65,
        prompt: 'Medium camera angle bridging smoothly into the next shot.',
        relay: 'Continue smoothly into the next shot',
        imagePath: '',
        imageUrl: ''
      });
      saveSceneState();
      renderSceneBeats();
      renderSceneTimeline();
    });
    $('scn-gen-beats-btn').addEventListener('click', runSceneGenerateAllShots);
    $('scn-render-btn').addEventListener('click', runSceneRenderVideo);
    $('scn-stop-btn').addEventListener('click', () => killActiveJob(false));

    // 3D World events
    document.querySelectorAll('#w3d-source-mode button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#w3d-source-mode button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.w3dSourceMode = b.dataset.w3dSrc || 'photo';
        renderWorldEngineRow();
      });
    });
    document.querySelectorAll('#w3d-room-qual button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#w3d-room-qual button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.w3dRoomQuality = b.dataset.roomQ || 'balanced';
      });
    });
    document.querySelectorAll('#w3d-panorama-qual button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#w3d-panorama-qual button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.w3dPanoramaQuality = b.dataset.panoQ || 'balanced';
      });
    });
    $('w3d-room-install-btn')?.addEventListener('click', () => triggerInstallEngine('room360'));
    $('w3d-pano-install-btn')?.addEventListener('click', () => triggerInstallEngine('room360'));

    const handleRoomBatchUpload = async (fileList) => {
      const files = Array.from(fileList || []);
      if (!files.length) return;
      const fd = new FormData();
      files.forEach((f) => fd.append('files', f));
      const statusEl = $('w3d-room-status');
      if (statusEl) { statusEl.textContent = `Uploading ${files.length} file(s)…`; statusEl.classList.remove('hidden'); }
      try {
        const d = await api('/api/upload/batch', { method: 'POST', body: fd });
        state.w3dRoomVideoPath = d.video_path || '';
        state.w3dRoomPhotoPaths = d.photo_paths || [];
        if (statusEl) {
          statusEl.textContent = d.video_path
            ? `Video ready for 360° room reconstruction`
            : `${state.w3dRoomPhotoPaths.length} room photos ready`;
        }
        toast('Room capture uploaded. Click Build 360° Room.', 'ok');
      } catch (err) {
        if (statusEl) statusEl.textContent = `Upload failed: ${err.message}`;
        toast(`Batch upload failed: ${err.message}`, 'danger');
      }
    };
    const roomDrop = $('w3d-room-drop');
    const roomInput = $('w3d-room-input');
    if (roomDrop && roomInput) {
      roomDrop.addEventListener('click', () => roomInput.click());
      roomDrop.addEventListener('dragover', (e) => { e.preventDefault(); roomDrop.classList.add('dragover'); });
      roomDrop.addEventListener('dragleave', () => roomDrop.classList.remove('dragover'));
      roomDrop.addEventListener('drop', (e) => { e.preventDefault(); roomDrop.classList.remove('dragover'); handleRoomBatchUpload(e.dataTransfer?.files); });
      roomInput.addEventListener('change', () => { handleRoomBatchUpload(roomInput.files); roomInput.value = ''; });
    }

    const handlePanoramaUpload = async (file) => {
      if (!file) return;
      const fd = new FormData();
      fd.append('files', file);
      const statusEl = $('w3d-panorama-status');
      if (statusEl) { statusEl.textContent = `Uploading ${file.name}…`; statusEl.classList.remove('hidden'); }
      try {
        const d = await api('/api/upload/batch', { method: 'POST', body: fd });
        state.w3dPanoramaPath = d.photo_paths?.[0] || '';
        if (statusEl) { statusEl.textContent = `Panorama ready: ${file.name}`; }
        toast('Panorama uploaded. Click Build Panorama Room.', 'ok');
      } catch (err) {
        if (statusEl) statusEl.textContent = `Upload failed: ${err.message}`;
        toast(`Panorama upload failed: ${err.message}`, 'danger');
      }
    };
    const panoDrop = $('w3d-panorama-drop');
    const panoInput = $('w3d-panorama-input');
    if (panoDrop && panoInput) {
      panoDrop.addEventListener('click', () => panoInput.click());
      panoDrop.addEventListener('dragover', (e) => { e.preventDefault(); panoDrop.classList.add('dragover'); });
      panoDrop.addEventListener('dragleave', () => panoDrop.classList.remove('dragover'));
      panoDrop.addEventListener('drop', (e) => { e.preventDefault(); panoDrop.classList.remove('dragover'); handlePanoramaUpload(e.dataTransfer?.files?.[0]); });
      panoInput.addEventListener('change', () => { handlePanoramaUpload(panoInput.files?.[0]); panoInput.value = ''; });
    }

    const handleSplatImport = async (file) => {
      if (!file) return;
      const fd = new FormData();
      fd.append('file', file);
      toast(`Importing ${file.name}…`);
      try {
        const item = await api('/api/world/import-splat', { method: 'POST', body: fd });
        await refreshHistory();
        state.w3dLoadedUrl = '';
        state.w3dSelectedId = item.id;
        await loadWorldItem(item);
        renderWorldStripAndAutoLoad();
        toast(`Imported ${file.name} (${(item.gaussian_count / 1000).toFixed(0)}k splats).`, 'ok');
      } catch (err) {
        toast(`Splat import failed: ${err.message}`, 'danger');
      }
    };
    const impDrop = $('w3d-import-drop');
    const impInput = $('w3d-import-input');
    if (impDrop && impInput) {
      impDrop.addEventListener('click', () => impInput.click());
      impDrop.addEventListener('dragover', (e) => { e.preventDefault(); impDrop.classList.add('dragover'); });
      impDrop.addEventListener('dragleave', () => impDrop.classList.remove('dragover'));
      impDrop.addEventListener('drop', (e) => { e.preventDefault(); impDrop.classList.remove('dragover'); handleSplatImport(e.dataTransfer?.files?.[0]); });
      impInput.addEventListener('change', () => { handleSplatImport(impInput.files?.[0]); impInput.value = ''; });
    }

    document.querySelectorAll('#w3d-cam-mode button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#w3d-cam-mode button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.w3dCamMode = b.dataset.w3dCam || 'orbit';
        if (state.w3dViewer) state.w3dViewer.setCameraMode(state.w3dCamMode);
        updateWorldHud(state.w3dCamMode);
      });
    });

    $('w3d-exposure')?.addEventListener('input', (e) => {
      const v = Number(e.target.value) || 1;
      $('w3d-exposure-val').textContent = v.toFixed(2);
      state.w3dViewer?.setGrading({ exposure: v });
    });
    $('w3d-contrast')?.addEventListener('input', (e) => {
      const v = Number(e.target.value) || 1;
      $('w3d-contrast-val').textContent = v.toFixed(2);
      state.w3dViewer?.setGrading({ contrast: v });
    });

    $('w3d-clean-btn')?.addEventListener('click', async () => {
      const item = state.history.find((h) => h.id === state.w3dSelectedId);
      const targetUrl = item?.output_url || item?.ply_url;
      if (!targetUrl || (!targetUrl.toLowerCase().endsWith('.ply') && !targetUrl.toLowerCase().endsWith('.spz'))) {
        toast('Select a .PLY or .SPZ splat to level & clean.');
        return;
      }
      toast('Leveling floor & pruning floaters…');
      try {
        const res = await api('/api/world/clean', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ splat_path: targetUrl, level_floor: true, prune_floaters: true })
        });
        state.w3dLoadedUrl = '';
        const cacheBustedUrl = `${res.output_url || targetUrl}?t=${Date.now()}`;
        await loadWorldItem({ ...item, output_url: cacheBustedUrl, meta_url: res.meta_url });
        toast(`Cleaned: removed ${res.removed_floaters} floaters${res.leveled ? ', floor leveled' : ''}.`, 'ok');
      } catch (err) { toast(`Clean failed: ${err.message}`, 'danger'); }
    });

    $('w3d-export-spz-btn')?.addEventListener('click', async () => {
      const item = state.history.find((h) => h.id === state.w3dSelectedId);
      const targetUrl = item?.ply_url || item?.output_url;
      if (!targetUrl || !targetUrl.toLowerCase().endsWith('.ply')) { toast('Select a .PLY splat to compress to .SPZ.'); return; }
      toast('Compressing to .SPZ (~10× smaller)…');
      try {
        const res = await api('/api/world/convert-spz', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ splat_path: targetUrl })
        });
        const a = document.createElement('a');
        a.href = res.spz_url;
        a.download = res.spz_url.split('/').pop();
        document.body.appendChild(a);
        a.click();
        a.remove();
        toast(`Exported .SPZ (${res.compression_ratio}× smaller than .PLY).`, 'ok');
      } catch (err) { toast(`SPZ export failed: ${err.message}`, 'danger'); }
    });

    const switchWorldSourceMode = (mode) => {
      state.w3dSourceMode = mode;
      document.querySelectorAll('#w3d-source-mode button').forEach((x) => x.classList.toggle('active', x.dataset.w3dSrc === mode));
      renderWorldEngineRow();
    };
    wireDropzone($('w3d-drop'), $('w3d-input'), (d) => {
      state.w3dSourcePath = d.path; state.w3dSourceUrl = d.url; state.w3dSourceName = d.filename;
      state.w3dSourceMeta = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
      renderWorldSourceCard();
    }, {
      onSplat: async (file) => {
        switchWorldSourceMode('import');
        await handleSplatImport(file);
      },
      onVideo: async (file) => {
        switchWorldSourceMode('room360');
        await handleRoomBatchUpload([file]);
      },
      onMultiFiles: async (files) => {
        switchWorldSourceMode('room360');
        await handleRoomBatchUpload(files);
      }
    });
    $('w3d-replace-btn').addEventListener('click', () => $('w3d-input').click());
    $('w3d-clear-btn').addEventListener('click', () => {
      state.w3dSourcePath = ''; state.w3dSourceUrl = ''; state.w3dSourceName = ''; state.w3dSourceMeta = '';
      renderWorldSourceCard();
    });
    $('w3d-dl-btn').addEventListener('click', () => triggerDownloadModel('apple/Sharp'));
    document.querySelectorAll('#w3d-motion-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#w3d-motion-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.w3dMotion = b.dataset.w3dMotion;
        if (state.w3dViewer) state.w3dViewer.setMotionMode(state.w3dMotion);
      });
    });
    document.querySelectorAll('#w3d-detail-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#w3d-detail-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.w3dPoints = Number(b.dataset.w3dPts) || 0;
        if (state.w3dViewer) state.w3dViewer.setPointBudget(state.w3dPoints);
      });
    });
    $('w3d-fov').addEventListener('input', (e) => {
      $('w3d-fov-val').textContent = `${e.target.value}°`;
      if (state.w3dViewer) state.w3dViewer.setFov(Number(e.target.value));
    });
    $('w3d-reset-cam-btn').addEventListener('click', () => { if (state.w3dViewer) state.w3dViewer.resetCamera(); });
    $('w3d-gen-btn').addEventListener('click', runWorldGenerate);
    $('w3d-stop-btn').addEventListener('click', () => killActiveJob(false));
    $('w3d-to-video-btn').addEventListener('click', async () => {
      try {
        const up = await captureWorldViewToUpload();
        sendItemToVideoI2V({ output_path: up.path, output_url: up.url, width: up.width, height: up.height });
      } catch (err) { toast(`Capture failed: ${err.message}`, 'danger'); }
    });
    $('w3d-to-scene-btn').addEventListener('click', async () => {
      try {
        const up = await captureWorldViewToUpload();
        sendItemToSceneAnchor({ output_path: up.path, output_url: up.url, prompt: state.w3dSourceName });
      } catch (err) { toast(`Capture failed: ${err.message}`, 'danger'); }
    });
    $('w3d-export-mp4-btn').addEventListener('click', exportWorldFlythrough);

    // Enhance view events
    wireDropzone($('enh-dropzone'), $('enh-file-input'), (d) => {
      state.enhSourcePath = d.path;
      state.enhSourceUrl = d.url;
      state.enhSourceName = d.filename;
      state.enhSourceMeta = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
      state.enhResult = null;
      state.enhDiagnosis = null;
      renderEnhanceStage();
    });
    $('enh-replace-btn').addEventListener('click', () => $('enh-file-input').click());
    $('enh-clear-btn').addEventListener('click', () => {
      state.enhSourcePath = ''; state.enhSourceUrl = ''; state.enhSourceName = ''; state.enhSourceMeta = '';
      state.enhResult = null; state.enhDiagnosis = null;
      renderEnhanceStage();
    });
    $('enh-diagnose-btn').addEventListener('click', async () => {
      if (!state.enhSourcePath) { toast('Upload or select a photo first.', 'danger'); return; }
      toast('Running photo diagnosis...');
      try {
        const d = await api('/api/qwen/diagnose-photo', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ image_path: state.enhSourcePath, preset: $('enh-preset-select').value || 'ultra_10000x' })
        });
        state.enhDiagnosis = d;
        const suggested = d.enhancement_prompt || d.guidance_prompt || '';
        if (suggested && !$('enh-prompt').value.trim()) $('enh-prompt').value = suggested;
        if (d.recommended_preset && [...$('enh-preset-select').options].some((o) => o.value === d.recommended_preset)) {
          $('enh-preset-select').value = d.recommended_preset;
        }
        renderEnhanceStage();
        toast('Diagnosis ready.', 'ok');
      } catch (err) { toast(`Diagnosis failed: ${err.message}`, 'danger'); }
    });
    document.querySelectorAll('#enh-engine-grid .engine-btn').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#enh-engine-grid .engine-btn').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.enhMode = b.dataset.mode;
      });
    });
    $('enh-seedvr2-dl-btn').addEventListener('click', () => triggerDownloadModel('AbstractFramework/seedvr2-3b-8bit'));
    document.querySelectorAll('#enh-scale-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#enh-scale-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.enhScale = Number(b.dataset.scale);
      });
    });
    [
      ['enh-detail', 'enh-detail-val'],
      ['enh-denoise', 'enh-denoise-val'],
      ['enh-color', 'enh-color-val'],
      ['enh-ai', 'enh-ai-val']
    ].forEach(([id, out]) => {
      $(id).addEventListener('input', (e) => { $(out).textContent = `${e.target.value}%`; });
    });
    $('enh-vision-btn').addEventListener('click', () => {
      state.enhVision = !state.enhVision;
      $('enh-vision-btn').textContent = `Vision Auto: ${state.enhVision ? 'ON' : 'OFF'}`;
    });
    document.querySelectorAll('#enh-view-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#enh-view-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.enhView = b.dataset.view;
        renderEnhanceStage();
      });
    });
    $('enh-run-btn').addEventListener('click', runEnhancePhoto);
    $('enh-stop-btn').addEventListener('click', () => killActiveJob(false));

    // Interactive split drag
    let draggingSplit = false;
    const compareFrame = $('enh-compare-frame');
    const moveSplit = (clientX) => {
      const r = compareFrame.getBoundingClientRect();
      if (!r.width) return;
      setEnhSplit(((clientX - r.left) / r.width) * 100);
    };
    compareFrame.addEventListener('pointerdown', (e) => {
      if (!state.enhResult || state.enhView !== 'split') return;
      draggingSplit = true;
      compareFrame.setPointerCapture(e.pointerId);
      moveSplit(e.clientX);
    });
    compareFrame.addEventListener('pointermove', (e) => { if (draggingSplit) moveSplit(e.clientX); });
    compareFrame.addEventListener('pointerup', () => { draggingSplit = false; });
    compareFrame.addEventListener('pointercancel', () => { draggingSplit = false; });

    // Models view events
    $('models-search').addEventListener('input', renderModelsView);
    $('models-cat-select').addEventListener('change', renderModelsView);
    document.querySelectorAll('#models-status-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#models-status-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.modelsStatus = b.dataset.status;
        renderModelsView();
      });
    });
    $('models-unf-toggle').addEventListener('click', () => {
      state.modelsUnfilteredOnly = !state.modelsUnfilteredOnly;
      $('models-unf-toggle').classList.toggle('btn-active-filter', state.modelsUnfilteredOnly);
      renderModelsView();
    });
    $('models-rescan-btn').addEventListener('click', async () => {
      try { await refreshModels(); toast('Local model cache rescanned.', 'ok'); }
      catch (err) { toast(`Rescan failed: ${err.message}`, 'danger'); }
    });
    $('hf-scan-toggle').addEventListener('click', () => $('hf-panel').classList.toggle('hidden'));
    document.querySelectorAll('#hf-preset-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#hf-preset-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.hfPreset = b.dataset.preset;
        state.hfResults = [];
        renderHfResults();
        $('hf-status-text').textContent = state.config.offline_lock
          ? 'Offline Lock active — clicking Scan will ask to allow once'
          : 'Click Scan to search this preset';
      });
    });
    $('hf-run-btn').addEventListener('click', async () => {
      const allowed = await confirmOnlineAction({
        action: 'Scan Hugging Face Hub for new models',
        target: 'huggingface.co/api/models'
      });
      if (!allowed) return;
      $('hf-run-btn').disabled = true;
      $('hf-status-text').textContent = 'Scanning Hugging Face...';
      try {
        const d = await api('/api/models/discover', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            preset: state.hfPreset,
            query: $('hf-query-input').value.trim(),
            limit: 24,
            allow_online_once: true
          })
        });
        state.hfResults = Array.isArray(d.results) ? d.results : [];
        $('hf-status-text').textContent = `Found ${state.hfResults.length} repos`;
        renderHfResults();
      } catch (err) {
        $('hf-status-text').textContent = err.message;
        toast(`HF scan failed: ${err.message}`, 'danger');
      } finally {
        $('hf-run-btn').disabled = false;
      }
    });

    // Custom Repo Modal
    $('open-custom-modal-btn').addEventListener('click', () => $('custom-modal').classList.remove('hidden'));
    $('cm-save-btn').addEventListener('click', async () => {
      const repo = $('cm-repo').value.trim();
      if (!repo) { toast('Enter a Hugging Face repo ID.', 'danger'); $('cm-repo').focus(); return; }
      try {
        await api('/api/models/custom', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            repo_id: repo,
            filename: $('cm-filename').value.trim() || null,
            family: $('cm-family').value,
            entry_type: $('cm-type').value
          })
        });
        $('cm-repo').value = '';
        $('cm-filename').value = '';
        $('custom-modal').classList.add('hidden');
        toast(`Added ${repo} to catalog.`, 'ok');
        await refreshModels();
      } catch (err) {
        toast(`Save failed: ${err.message}`, 'danger');
      }
    });

    // Gallery view events
    $('gallery-search').addEventListener('input', renderGalleryView);
    document.querySelectorAll('#gallery-type-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#gallery-type-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.galType = b.dataset.type;
        renderGalleryView();
      });
    });
    document.querySelectorAll('#gallery-qual-seg button').forEach((b) => {
      b.addEventListener('click', () => {
        document.querySelectorAll('#gallery-qual-seg button').forEach((x) => x.classList.remove('active'));
        b.classList.add('active');
        state.galQual = b.dataset.qual;
        renderGalleryView();
      });
    });
    $('gallery-import-btn')?.addEventListener('click', () => $('gallery-import-input')?.click());
    $('gallery-import-input')?.addEventListener('change', async () => {
      const f = $('gallery-import-input').files?.[0];
      $('gallery-import-input').value = '';
      if (!f) return;
      try {
        const res = await importMediaFile(f);
        if (state.uiMode === 'simple') renderSimpleRecentAndCreations();
        else if (state.tab === 'gallery') renderGalleryView();
        else if (state.tab === 'world' && res.media_type === 'world_3d' && res.item) {
          state.w3dLoadedUrl = '';
          state.w3dSelectedId = res.item.id;
          await loadWorldItem(res.item);
          renderWorldStripAndAutoLoad();
        }
      } catch (err) { toast(`Import failed: ${err.message}`, 'danger'); }
    });
    $('gallery-refresh-btn').addEventListener('click', async () => {
      try { await refreshHistory(); toast('Gallery refreshed.'); }
      catch (err) { toast(`Refresh failed: ${err.message}`, 'danger'); }
    });

    // Lightbox events
    $('lb-prev-btn').addEventListener('click', () => {
      if (!state.lbItems.length) return;
      state.lbIndex = (state.lbIndex - 1 + state.lbItems.length) % state.lbItems.length;
      state.lbZoom = null;
      renderLightbox();
    });
    $('lb-next-btn').addEventListener('click', () => {
      if (!state.lbItems.length) return;
      state.lbIndex = (state.lbIndex + 1) % state.lbItems.length;
      state.lbZoom = null;
      renderLightbox();
    });
    $('lb-zoom-fit').addEventListener('click', () => { state.lbZoom = null; renderLightbox(); });
    $('lb-zoom-100').addEventListener('click', () => { state.lbZoom = 1; renderLightbox(); });
    $('lb-zoom-in').addEventListener('click', () => { state.lbZoom = Math.min(3, (state.lbZoom || 1) + 0.25); renderLightbox(); });
    $('lb-zoom-out').addEventListener('click', () => { state.lbZoom = Math.max(0.5, (state.lbZoom || 1) - 0.25); renderLightbox(); });
    $('lb-hq-btn').addEventListener('click', () => {
      const it = state.lbItems[state.lbIndex];
      closeLightbox();
      promoteToHQ(it);
    });
    $('lb-enh-btn').addEventListener('click', () => {
      const it = state.lbItems[state.lbIndex];
      closeLightbox();
      sendItemToEnhance(it);
    });
    $('lb-anim-btn').addEventListener('click', () => {
      const it = state.lbItems[state.lbIndex];
      closeLightbox();
      sendItemToEasyI2V(it);
    });

    // Specs modal
    $('specs-copy-btn').addEventListener('click', async () => {
      const text = state.specsItem?.prompt || '';
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
        } else {
          const ta = document.createElement('textarea');
          ta.value = text;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          document.execCommand('copy');
          ta.remove();
        }
        toast('Prompt copied.', 'ok');
      } catch { toast('Clipboard unavailable.', 'danger'); }
    });
    $('specs-use-btn').addEventListener('click', () => {
      const it = state.specsItem;
      if (!it) return;
      $('specs-modal').classList.add('hidden');
      if (it.media_type === 'video') {
        $('vid-prompt').value = it.prompt || '';
        switchTab('video');
      } else {
        $('img-prompt').value = it.prompt || '';
        switchTab('image');
      }
      toast('Prompt loaded.', 'ok');
    });

    // Modal focus trap & Escape restore
    let _lastFocusedEl = null;
    const _getActiveModal = () => document.querySelector('.modal-backdrop:not(.hidden)');
    const _focusableSel = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    const _modalObserver = new MutationObserver((mutations) => {
      for (const m of mutations) {
        if (m.type !== 'attributes' || m.attributeName !== 'class') continue;
        const el = m.target;
        const nowHidden = el.classList.contains('hidden');
        if (!nowHidden) {
          if (!_lastFocusedEl && document.activeElement instanceof HTMLElement) {
            _lastFocusedEl = document.activeElement;
          }
          const first = el.querySelector(_focusableSel);
          if (first) setTimeout(() => first.focus(), 0);
        } else if (!document.querySelector('.modal-backdrop:not(.hidden)') && _lastFocusedEl) {
          const toRestore = _lastFocusedEl;
          _lastFocusedEl = null;
          setTimeout(() => { try { toRestore.focus(); } catch {} }, 0);
        }
      }
    });
    document.querySelectorAll('.modal-backdrop').forEach((bd) => {
      _modalObserver.observe(bd, { attributes: true, attributeFilter: ['class'] });
    });
    document.addEventListener('keydown', (e) => {
      const modal = _getActiveModal();
      if (!modal) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        if (modal.id === 'online-confirm-modal') resolveOnlineConfirm(false);
        else if (modal.id === 'lightbox-modal') closeLightbox();
        else modal.classList.add('hidden');
        return;
      }
      if (e.key === 'Tab') {
        const items = Array.from(modal.querySelectorAll(_focusableSel)).filter((n) => n.offsetParent !== null);
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    });

    // Online confirmation modal events
    $('oc-close-btn').addEventListener('click', () => resolveOnlineConfirm(false));
    $('oc-cancel-btn').addEventListener('click', () => resolveOnlineConfirm(false));
    $('oc-confirm-btn').addEventListener('click', () => resolveOnlineConfirm(true));
    $('online-confirm-modal').addEventListener('click', (e) => {
      if (e.target === $('online-confirm-modal')) resolveOnlineConfirm(false);
    });

    // Modal close buttons & backdrop clicks
    document.querySelectorAll('[data-close-modal]').forEach((b) => {
      b.addEventListener('click', () => {
        const id = b.dataset.closeModal;
        if (id === 'lightbox-modal') closeLightbox();
        else $(id).classList.add('hidden');
      });
    });
    document.querySelectorAll('.modal-backdrop').forEach((bd) => {
      bd.addEventListener('click', (e) => {
        if (e.target === bd) {
          if (bd.id === 'lightbox-modal') closeLightbox();
          else bd.classList.add('hidden');
        }
      });
    });

    // Global image paste (Cmd+V)
    document.addEventListener('paste', async (e) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      const imgEntry = [...items].find((it) => it.type && it.type.startsWith('image/'));
      if (!imgEntry) return;
      const file = imgEntry.getAsFile();
      if (!file) return;
      if (state.uiMode === 'simple') {
        if (state.smpView !== 'task' || !['fix', '3d', 'animate'].includes(state.smpTask)) return;
        try {
          const d = await uploadFile(file);
          if (!d) return;
          if (state.smpTask === 'fix') {
            state.smpFixPath = d.path; state.smpFixUrl = d.url; state.smpFixName = d.filename;
            state.smpFixMeta = `${d.width}×${d.height}`;
            renderSimplePickedCard('fix', state.smpFixPath, state.smpFixUrl, state.smpFixName, state.smpFixMeta);
          } else if (state.smpTask === '3d') {
            state.smp3dPath = d.path; state.smp3dUrl = d.url; state.smp3dName = d.filename;
            state.smp3dMeta = `${d.width}×${d.height}`;
            renderSimplePickedCard('3d', state.smp3dPath, state.smp3dUrl, state.smp3dName, state.smp3dMeta);
          } else if (state.smpTask === 'animate') {
            state.smpAnimPath = d.path; state.smpAnimUrl = d.url; state.smpAnimName = d.filename;
            state.smpAnimMeta = `${d.width}×${d.height}`;
            renderSimplePickedCard('anim', state.smpAnimPath, state.smpAnimUrl, state.smpAnimName, state.smpAnimMeta);
          }
        } catch (err) { toast(`Paste upload failed: ${err.message}`, 'danger'); }
        return;
      }
      if (!['easy', 'enhance', 'image', 'video', 'scene', 'world'].includes(state.tab)) return;
      try {
        const d = await uploadFile(file);
        if (!d) return;
        if (state.tab === 'world') {
          state.w3dSourcePath = d.path; state.w3dSourceUrl = d.url; state.w3dSourceName = d.filename;
          state.w3dSourceMeta = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
          renderWorldSourceCard();
        } else if (state.tab === 'scene') {
          state.scene.anchorPath = d.path; state.scene.anchorUrl = d.url; state.scene.anchorName = d.filename;
          saveSceneState(); renderSceneRail();
        } else if (state.tab === 'easy') {
          state.easyFramePath = d.path; state.easyFrameUrl = d.url; state.easyFrameName = d.filename;
          state.easyFrameMeta = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
          setEasyMode('i2v');
        } else if (state.tab === 'enhance') {
          state.enhSourcePath = d.path; state.enhSourceUrl = d.url; state.enhSourceName = d.filename;
          state.enhSourceMeta = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
          state.enhResult = null;
          renderEnhanceStage();
        } else if (state.tab === 'image') {
          state.imgI2IPath = d.path;
          $('img-i2i-drop').classList.add('hidden');
          $('img-i2i-card').classList.remove('hidden');
          $('img-i2i-thumb').src = d.url;
          $('img-i2i-name').textContent = d.filename;
          $('img-i2i-meta').textContent = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
        } else if (state.tab === 'video') {
          state.vidI2VPath = d.path;
          $('vid-i2v-drop').classList.add('hidden');
          $('vid-i2v-card').classList.remove('hidden');
          $('vid-i2v-thumb').src = d.url;
          $('vid-i2v-name').textContent = d.filename;
          $('vid-i2v-meta').textContent = `${d.width}×${d.height} · ${d.file_size_mb} MB`;
        }
      } catch (err) { toast(`Paste upload failed: ${err.message}`, 'danger'); }
    });

    // Keyboard shortcuts
    document.addEventListener('keydown', (e) => {
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === 'e') {
        e.preventDefault();
        const next = state.uiMode === 'studio' ? 'simple' : 'studio';
        applyUiMode(next);
        toast(
          next === 'simple'
            ? 'Switched to Easy Mode'
            : 'Studio Mode — press ⌘⇧E or click ← Easy Mode anytime to return',
          'ok',
          2400
        );
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        if (document.querySelector('.modal-backdrop:not(.hidden)')) return;
        e.preventDefault();
        if (state.uiMode === 'simple') {
          if (state.smpView === 'task') {
            if (state.smpTask === 'fix') runSimpleFixPhoto();
            else if (state.smpTask === '3d') runSimple3dPhoto();
            else if (state.smpTask === 'animate') runSimpleAnimatePhoto();
            else if (state.smpTask === 'picture') runSimpleMakePicture();
          }
          return;
        }
        if (state.tab === 'easy') runEasyGenerate();
        else if (state.tab === 'image') runImageGenerate();
        else if (state.tab === 'video') runVideoGenerate();
        else if (state.tab === 'enhance') runEnhancePhoto();
        return;
      }
      if (e.key === 'Escape') {
        if (!$('online-confirm-modal').classList.contains('hidden')) {
          resolveOnlineConfirm(false);
          return;
        }
        if (!$('lightbox-modal').classList.contains('hidden')) closeLightbox();
        $('custom-modal').classList.add('hidden');
        $('specs-modal').classList.add('hidden');
        $('sys-popover').classList.add('hidden');
        $('sys-toggle-btn').setAttribute('aria-expanded', 'false');
        $('logs-drawer').classList.add('hidden');
        return;
      }
      if (!$('lightbox-modal').classList.contains('hidden')) {
        if (e.key === 'ArrowLeft') $('lb-prev-btn').click();
        if (e.key === 'ArrowRight') $('lb-next-btn').click();
      }
    });
  }

  async function refreshAppVersions() {
    try {
      const v = await api('/api/app/version');
      const commit = v.studio_commit ? ` (${v.studio_commit})` : '';
      $('sys-app-versions').textContent = `v${v.studio_version}${commit} · mlx-gen ${v.mlx_gen} · ltx ${v.ltx_2_mlx}`;
      const smpVer = $('smp-version-label');
      if (smpVer && v.studio_version) smpVer.textContent = `v${v.studio_version}`;
    } catch {}
  }

  async function checkForReleaseUpdate() {
    const allowed = await confirmOnlineAction({
      action: 'Check GitHub Releases for a newer app version',
      target: 'api.github.com'
    });
    if (!allowed) return;
    try {
      const res = await api('/api/app/check-release', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ allow_online_once: true })
      });
      const link = $('sys-release-link');
      const dlBtn = $('sys-release-download-btn');
      if (res.update_available) {
        if (link) {
          link.href = res.dmg_url || res.release_url || '#';
          link.textContent = `Download v${res.latest_version}`;
          link.classList.remove('hidden');
        }
        if (dlBtn && res.dmg_url) {
          dlBtn.dataset.dmgUrl = res.dmg_url;
          dlBtn.dataset.shaUrl = res.sha256_url || '';
          dlBtn.textContent = `Download & Verify v${res.latest_version}`;
          dlBtn.classList.remove('hidden');
        }
        if (state.uiMode === 'studio') {
          $('sys-popover').classList.remove('hidden');
          $('sys-toggle-btn').setAttribute('aria-expanded', 'true');
        }
        toast(`Update available: v${res.latest_version} (current v${res.current_version})`, 'ok', 6000);
      } else {
        if (link) link.classList.add('hidden');
        toast(`You are up to date (v${res.current_version})`, 'ok', 3500);
      }
    } catch (err) {
      toast(`Release check failed: ${err.message}`, 'danger');
    }
  }
  window.checkForReleaseUpdate = checkForReleaseUpdate;

  async function triggerStudioUpdate() {
    if (state.activeJobId) {
      toast('Stop the active render before updating.', 'danger');
      return;
    }
    const allowed = await confirmOnlineAction({
      action: 'Update AI Media Studio & MLX engines',
      target: 'github.com · pypi.org'
    });
    if (!allowed) return;
    try {
      const { job_id } = await api('/api/app/update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ allow_online_once: true })
      });
      $('logs-drawer').classList.remove('hidden');
      renderLogs();
      attachJobStream(job_id, 'Updating app & MLX engines...', async () => {
        await refreshAppVersions();
        toast('Update complete. Restart the app to apply any code updates.', 'ok', 5000);
      });
    } catch (err) {
      toast(`Update failed: ${err.message}`, 'danger');
    }
  }
  window.triggerStudioUpdate = triggerStudioUpdate;

  /* ---------------- Boot ---------------- */
  (async function boot() {
    applyTheme(state.theme);
    initFlatRanges();
    bindEvents();
    addLog('AI Media Studio UI initialized.');

    // Render initial mode & tab immediately
    applyUiMode(state.uiMode);

    // Command Palette, token meters, URL scheme & Lightbox keyboard triage
    $('cmd-input')?.addEventListener('input', () => { _cmdActiveIdx = 0; renderCommandList(); });
    $('cmd-input')?.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { e.preventDefault(); _cmdActiveIdx = Math.min(_cmdFiltered.length - 1, _cmdActiveIdx + 1); renderCommandList(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); _cmdActiveIdx = Math.max(0, _cmdActiveIdx - 1); renderCommandList(); }
      else if (e.key === 'Enter' && _cmdFiltered[_cmdActiveIdx]) {
        e.preventDefault();
        const entry = _cmdFiltered[_cmdActiveIdx];
        $('cmd-palette-modal')?.classList.add('hidden');
        entry.run();
      }
    });
    $('smp-pic-prompt')?.addEventListener('input', () => updateTokenMeter('smp-pic-prompt', 'smp-pic-token-meter', true));
    $('img-prompt')?.addEventListener('input', () => updateTokenMeter('img-prompt', 'img-token-meter', false));
    window.addEventListener('studio:open-url', (e) => {
      const task = e?.detail?.task;
      if (['fix', '3d', 'animate', 'picture'].includes(task)) {
        applyUiMode('simple');
        openSimpleView('task', task);
      }
    });
    window.addEventListener('studio:host-pressure', (e) => {
      const d = (e && e.detail) || {};
      if (d.level === 'critical') toast('Critical macOS memory pressure — paused 3D preview to protect your render.', 'danger', 5000);
      else if (d.thermal === 'serious' || d.thermal === 'critical') toast(`Thermal state: ${d.thermal} — reducing background load.`, 'default', 4000);
    });
    document.addEventListener('keydown', (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        toggleCommandPalette();
        return;
      }
      const lbOpen = !$('lightbox-modal')?.classList.contains('hidden');
      if (!lbOpen) return;
      const tag = (e.target && e.target.tagName) || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const item = state.lbItems[state.lbIndex];
      if (!item) return;
      if (e.key >= '1' && e.key <= '5') {
        api(`/api/history/${encodeURIComponent(item.id)}/rating`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ rating: Number(e.key) })
        }).then(() => { item.rating = Number(e.key); toast(`Rated ${e.key}/5 ★`, 'ok'); }).catch(() => {});
      } else if (e.key === 'r' || e.key === 'R') {
        revealInFinder(item.output_path);
      } else if (e.key === 'c' || e.key === 'C') {
        copyTextToClipboard(item.prompt, 'Prompt');
      } else if (e.key === ',' || e.key === '.') {
        const vid = $('lb-media-wrap')?.querySelector('video');
        if (vid) { vid.pause(); vid.currentTime = Math.max(0, vid.currentTime + (e.key === '.' ? 1 / 24 : -1 / 24)); }
      }
    });

    await Promise.allSettled([refreshStatus(), refreshModels(), refreshPresets(), refreshCustomPresets(), refreshHistory(), refreshAppVersions()]);
    renderEasyAutoLine();
    renderSimpleDownloadBoxes();
    renderSimpleOnboardingAndBadges();
    renderSimpleRecentAndCreations();

    // 4s visibility-aware poll
    setInterval(() => {
      if (!document.hidden) refreshStatus();
    }, 4000);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) refreshStatus();
    });
  })();
})();
