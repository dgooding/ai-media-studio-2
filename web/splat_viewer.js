/* Local Zero-Dependency WebGL2 3D Gaussian Splat Viewer (100% Offline, Strict CSP Safe) */
(() => {
  'use strict';

  const SH_C0 = 0.28209479177387814;

  function sigmoid(x) {
    if (x >= 0) {
      const e = Math.exp(-x);
      return 1 / (1 + e);
    }
    const e = Math.exp(x);
    return e / (1 + e);
  }

  function mat4Perspective(fovRad, aspect, near, far) {
    const f = 1.0 / Math.tan(fovRad * 0.5);
    const nf = 1.0 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0
    ]);
  }

  function normalize3(v) {
    const l = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / l, v[1] / l, v[2] / l];
  }

  function cross3(a, b) {
    return [
      a[1] * b[2] - a[2] * b[1],
      a[2] * b[0] - a[0] * b[2],
      a[0] * b[1] - a[1] * b[0]
    ];
  }

  function dot3(a, b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  }

  function mat4LookAt(eye, target, up) {
    const z = normalize3([eye[0] - target[0], eye[1] - target[1], eye[2] - target[2]]);
    let x = cross3(up, z);
    if (Math.hypot(x[0], x[1], x[2]) < 1e-5) x = [1, 0, 0];
    x = normalize3(x);
    const y = cross3(z, x);
    return new Float32Array([
      x[0], y[0], z[0], 0,
      x[1], y[1], z[1], 0,
      x[2], y[2], z[2], 0,
      -dot3(x, eye), -dot3(y, eye), -dot3(z, eye), 1
    ]);
  }

  function quatToCov3D(qw, qx, qy, qz, sx, sy, sz, out, oIdx) {
    const n = Math.hypot(qw, qx, qy, qz) || 1;
    const w = qw / n, x = qx / n, y = qy / n, z = qz / n;
    const r00 = 1 - 2 * (y * y + z * z);
    const r01 = 2 * (x * y - w * z);
    const r02 = 2 * (x * z + w * y);
    const r10 = 2 * (x * y + w * z);
    const r11 = 1 - 2 * (x * x + z * z);
    const r12 = 2 * (y * z - w * x);
    const r20 = 2 * (x * z - w * y);
    const r21 = 2 * (y * z + w * x);
    const r22 = 1 - 2 * (x * x + y * y);

    const m00 = r00 * sx, m01 = r01 * sy, m02 = r02 * sz;
    const m10 = r10 * sx, m11 = r11 * sy, m12 = r12 * sz;
    const m20 = r20 * sx, m21 = r21 * sy, m22 = r22 * sz;

    out[oIdx + 0] = m00 * m00 + m01 * m01 + m02 * m02;
    out[oIdx + 1] = m00 * m10 + m01 * m11 + m02 * m12;
    out[oIdx + 2] = m00 * m20 + m01 * m21 + m02 * m22;
    out[oIdx + 3] = m10 * m10 + m11 * m11 + m12 * m12;
    out[oIdx + 4] = m10 * m20 + m11 * m21 + m12 * m22;
    out[oIdx + 5] = m20 * m20 + m21 * m21 + m22 * m22;
  }

  function typeByteSize(t) {
    switch (t) {
      case 'char': case 'uchar': case 'int8': case 'uint8': return 1;
      case 'short': case 'ushort': case 'int16': case 'uint16': return 2;
      case 'int': case 'uint': case 'int32': case 'uint32': case 'float': case 'float32': return 4;
      case 'double': case 'float64': return 8;
      default: return 4;
    }
  }

  function readProp(dv, off, type) {
    switch (type) {
      case 'float': case 'float32': return dv.getFloat32(off, true);
      case 'double': case 'float64': return dv.getFloat64(off, true);
      case 'uchar': case 'uint8': return dv.getUint8(off);
      case 'char': case 'int8': return dv.getInt8(off);
      case 'ushort': case 'uint16': return dv.getUint16(off, true);
      case 'short': case 'int16': return dv.getInt16(off, true);
      case 'uint': case 'uint32': return dv.getUint32(off, true);
      case 'int': case 'int32': return dv.getInt32(off, true);
      default: return dv.getFloat32(off, true);
    }
  }

  function parsePly(buffer) {
    const u8 = new Uint8Array(buffer);
    const maxHead = Math.min(u8.length, 65536);
    const decoder = new TextDecoder('ascii');
    const headStr = decoder.decode(u8.subarray(0, maxHead));
    const endMarker = 'end_header';
    const endIdx = headStr.indexOf(endMarker);
    if (endIdx < 0) throw new Error('Invalid PLY: missing end_header');
    let dataStart = endIdx + endMarker.length;
    if (u8[dataStart] === 13 && u8[dataStart + 1] === 10) dataStart += 2;
    else if (u8[dataStart] === 10) dataStart += 1;

    const lines = headStr.slice(0, endIdx).split(/\r?\n/);
    let format = '';
    let vertexCount = 0;
    let inVertex = false;
    let stride = 0;
    const props = {};
    for (const raw of lines) {
      const line = raw.trim();
      if (!line || line.startsWith('comment')) continue;
      const parts = line.split(/\s+/);
      if (parts[0] === 'format') format = parts[1];
      else if (parts[0] === 'element') {
        inVertex = parts[1] === 'vertex';
        if (inVertex) vertexCount = parseInt(parts[2], 10) || 0;
      } else if (parts[0] === 'property' && inVertex) {
        if (parts[1] === 'list') continue;
        const type = parts[1];
        const name = parts[2];
        props[name] = { offset: stride, type };
        stride += typeByteSize(type);
      }
    }
    if (format !== 'binary_little_endian') {
      throw new Error(`Unsupported PLY format: ${format}`);
    }
    if (vertexCount <= 0 || stride <= 0) {
      throw new Error('PLY contains zero vertices');
    }

    const req = ['x', 'y', 'z'];
    for (const k of req) {
      if (!props[k]) throw new Error(`PLY missing required property '${k}'`);
    }

    const dv = new DataView(buffer, dataStart);
    const maxAvail = Math.min(vertexCount, Math.floor((buffer.byteLength - dataStart) / stride));
    return { dv, count: maxAvail, stride, props };
  }

  function buildSceneData(parsed, maxPoints) {
    const { dv, count, stride, props } = parsed;
    const pX = props.x, pY = props.y, pZ = props.z;
    const pDC0 = props.f_dc_0, pDC1 = props.f_dc_1, pDC2 = props.f_dc_2;
    const pRed = props.red, pGreen = props.green, pBlue = props.blue;
    const pOp = props.opacity;
    const pS0 = props.scale_0, pS1 = props.scale_1, pS2 = props.scale_2;
    const pR0 = props.rot_0, pR1 = props.rot_1, pR2 = props.rot_2, pR3 = props.rot_3;

    // Step 1: fast stride sample for median depth + importance threshold
    const target = maxPoints > 0 && maxPoints < count ? maxPoints : count;
    const pickIndices = new Uint32Array(target);

    if (target === count) {
      for (let i = 0; i < count; i++) pickIndices[i] = i;
    } else {
      // Uniform evenly-spaced sampling preserves dense pixel-aligned coverage across faces,
      // hair, and flat walls without Swiss-cheese holes from opacity/scale thresholding.
      for (let k = 0; k < target; k++) {
        pickIndices[k] = Math.floor((k * count) / target);
      }
    }

    const n = pickIndices.length;
    const positions = new Float32Array(n * 3);
    const colors = new Float32Array(n * 4);
    const covA = new Float32Array(n * 3); // xx, xy, xz
    const covB = new Float32Array(n * 3); // yy, yz, zz
    const covTmp = new Float32Array(6);

    const zSamples = [];
    const sampleStep = Math.max(1, (n / 4096) | 0);

    for (let k = 0; k < n; k++) {
      const i = pickIndices[k];
      const base = i * stride;
      // OpenCV camera space (X right, Y down, Z forward) -> WebGL (X right, Y up, Z backward)
      const x = readProp(dv, base + pX.offset, pX.type);
      const y = -readProp(dv, base + pY.offset, pY.type);
      const z = -readProp(dv, base + pZ.offset, pZ.type);
      positions[k * 3 + 0] = x;
      positions[k * 3 + 1] = y;
      positions[k * 3 + 2] = z;

      if (k % sampleStep === 0 && Number.isFinite(z) && z < -0.05) {
        zSamples.push(-z);
      }

      let r = 0.8, g = 0.8, b = 0.8;
      if (pDC0 && pDC1 && pDC2) {
        r = 0.5 + SH_C0 * readProp(dv, base + pDC0.offset, pDC0.type);
        g = 0.5 + SH_C0 * readProp(dv, base + pDC1.offset, pDC1.type);
        b = 0.5 + SH_C0 * readProp(dv, base + pDC2.offset, pDC2.type);
      } else if (pRed && pGreen && pBlue) {
        r = readProp(dv, base + pRed.offset, pRed.type) / 255;
        g = readProp(dv, base + pGreen.offset, pGreen.type) / 255;
        b = readProp(dv, base + pBlue.offset, pBlue.type) / 255;
      }
      const a = pOp ? sigmoid(readProp(dv, base + pOp.offset, pOp.type)) : 0.9;
      colors[k * 4 + 0] = Math.max(0, Math.min(1, r));
      colors[k * 4 + 1] = Math.max(0, Math.min(1, g));
      colors[k * 4 + 2] = Math.max(0, Math.min(1, b));
      colors[k * 4 + 3] = Math.max(0, Math.min(1, a));

      const sx = pS0 ? Math.exp(Math.max(-10, Math.min(4, readProp(dv, base + pS0.offset, pS0.type)))) : 0.015;
      const sy = pS1 ? Math.exp(Math.max(-10, Math.min(4, readProp(dv, base + pS1.offset, pS1.type)))) : 0.015;
      const sz = pS2 ? Math.exp(Math.max(-10, Math.min(4, readProp(dv, base + pS2.offset, pS2.type)))) : 0.015;

      const qw = pR0 ? readProp(dv, base + pR0.offset, pR0.type) : 1;
      const qx = pR1 ? readProp(dv, base + pR1.offset, pR1.type) : 0;
      const qy = pR2 ? -readProp(dv, base + pR2.offset, pR2.type) : 0;
      const qz = pR3 ? -readProp(dv, base + pR3.offset, pR3.type) : 0;

      quatToCov3D(qw, qx, qy, qz, sx, sy, sz, covTmp, 0);
      covA[k * 3 + 0] = covTmp[0];
      covA[k * 3 + 1] = covTmp[1];
      covA[k * 3 + 2] = covTmp[2];
      covB[k * 3 + 0] = covTmp[3];
      covB[k * 3 + 1] = covTmp[4];
      covB[k * 3 + 2] = covTmp[5];
    }

    zSamples.sort((a, b) => a - b);
    const medianDepth = zSamples.length ? Math.max(0.8, Math.min(20, zSamples[Math.floor(zSamples.length * 0.42)])) : 3.0;

    return {
      totalInFile: count,
      count: n,
      positions,
      colors,
      covA,
      covB,
      medianDepth
    };
  }

  const VERT_SRC = `#version 300 es
  precision highp float;

  layout(location = 0) in vec2 aCorner;
  layout(location = 1) in vec3 aPos;
  layout(location = 2) in vec4 aColor;
  layout(location = 3) in vec3 aCovA;
  layout(location = 4) in vec3 aCovB;

  uniform mat4 uView;
  uniform mat4 uProj;
  uniform vec2 uViewport;
  uniform vec2 uFocal;

  out vec4 vColor;
  out vec2 vOffset;

  void main() {
    vec4 cam = uView * vec4(aPos, 1.0);
    if (cam.z >= -0.05 || aColor.a < 0.015) {
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      return;
    }

    float z = -cam.z;
    float invZ = 1.0 / z;
    float invZ2 = invZ * invZ;

    // 3D covariance in world space
    mat3 Vrk = mat3(
      aCovA.x, aCovA.y, aCovA.z,
      aCovA.y, aCovB.x, aCovB.y,
      aCovA.z, aCovB.y, aCovB.z
    );

    // Jacobian of perspective projection
    float limX = 1.3 * (0.5 * uViewport.x) / uFocal.x;
    float limY = 1.3 * (0.5 * uViewport.y) / uFocal.y;
    float tx = clamp(cam.x * invZ, -limX, limX) * z;
    float ty = clamp(cam.y * invZ, -limY, limY) * z;

    mat3 J = mat3(
      uFocal.x * invZ, 0.0, 0.0,
      0.0, uFocal.y * invZ, 0.0,
      uFocal.x * tx * invZ2, uFocal.y * ty * invZ2, 0.0
    );
    mat3 W = mat3(uView);
    mat3 T = J * W;
    mat3 cov = T * Vrk * transpose(T);

    // Low-pass filter prevents sub-pixel aliasing and smooths stride gaps
    float cxx = cov[0][0] + 0.65;
    float cxy = cov[0][1];
    float cyy = cov[1][1] + 0.65;

    float mid = 0.5 * (cxx + cyy);
    float det = cxx * cyy - cxy * cxy;
    float rad = sqrt(max(0.0, mid * mid - det));
    float lam1 = mid + rad;
    float lam2 = max(0.05, mid - rad);

    vec2 eigVec = (abs(cxy) > 1e-6) ? normalize(vec2(cxy, lam1 - cxx)) : vec2(1.0, 0.0);
    float maxRadius = 256.0;
    vec2 maj = eigVec * min(sqrt(lam1) * 2.5, maxRadius);
    vec2 minA = vec2(-eigVec.y, eigVec.x) * min(sqrt(lam2) * 2.5, maxRadius);

    vec4 clip = uProj * cam;
    vec2 ndcCenter = clip.xy / clip.w;
    vec2 screenOff = (aCorner.x * maj + aCorner.y * minA) * 2.0 / uViewport;

    gl_Position = vec4(ndcCenter + screenOff, clip.z / clip.w, 1.0);
    vColor = aColor;
    vOffset = aCorner * 2.5;
  }`;

  const FRAG_SRC = `#version 300 es
  precision highp float;

  in vec4 vColor;
  in vec2 vOffset;
  out vec4 fragColor;

  void main() {
    float r2 = dot(vOffset, vOffset);
    if (r2 > 6.25) discard;
    float w = exp(-0.5 * r2);
    float alpha = vColor.a * w;
    if (alpha < 0.008) discard;
    fragColor = vec4(vColor.rgb, alpha);
  }`;

  function compileShader(gl, type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      const msg = gl.getShaderInfoLog(sh) || 'Shader compile error';
      gl.deleteShader(sh);
      throw new Error(msg);
    }
    return sh;
  }

  class SplatViewer {
    constructor(canvas, opts = {}) {
      this.canvas = canvas;
      this.onStats = opts.onStats || null;
      this.gl = canvas.getContext('webgl2', {
        antialias: false,
        alpha: false,
        preserveDrawingBuffer: true,
        powerPreference: 'high-performance'
      });
      if (!this.gl) throw new Error('WebGL2 is not available in this browser.');

      const gl = this.gl;
      const vs = compileShader(gl, gl.VERTEX_SHADER, VERT_SRC);
      const fs = compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC);
      this.prog = gl.createProgram();
      gl.attachShader(this.prog, vs);
      gl.attachShader(this.prog, fs);
      gl.linkProgram(this.prog);
      if (!gl.getProgramParameter(this.prog, gl.LINK_STATUS)) {
        throw new Error(gl.getProgramInfoLog(this.prog) || 'Program link error');
      }
      gl.deleteShader(vs);
      gl.deleteShader(fs);

      this.uView = gl.getUniformLocation(this.prog, 'uView');
      this.uProj = gl.getUniformLocation(this.prog, 'uProj');
      this.uViewport = gl.getUniformLocation(this.prog, 'uViewport');
      this.uFocal = gl.getUniformLocation(this.prog, 'uFocal');

      this.vao = gl.createVertexArray();
      gl.bindVertexArray(this.vao);

      // Static quad corners
      this.cornerBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.cornerBuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

      this.posBuf = gl.createBuffer();
      this.colBuf = gl.createBuffer();
      this.covABuf = gl.createBuffer();
      this.covBBuf = gl.createBuffer();

      gl.bindVertexArray(null);

      gl.disable(gl.DEPTH_TEST);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.clearColor(0.05, 0.05, 0.06, 1.0);

      this.parsed = null;
      this.scene = null;
      this.maxPoints = opts.maxPoints != null ? opts.maxPoints : 550000;
      this.fovDeg = 55;
      this.motionMode = 'manual';
      this.motionT = 0;

      // Camera orbit state
      this.yaw = 0;
      this.pitch = 0;
      this.radius = 3.0;
      this.target = [0, 0, -3.0];
      this.baseRadius = 3.0;
      this.baseTarget = [0, 0, -3.0];

      // Sorting caches
      this.sortedPos = null;
      this.sortedCol = null;
      this.sortedCovA = null;
      this.sortedCovB = null;
      this.sortKeys = null;
      this.sortOrder = null;
      this.sortDists = null;
      this.buckets = new Uint32Array(65536);
      this.bucketOff = new Uint32Array(65536);
      this.lastSortDir = [99, 99, 99];
      this.lastSortPos = [99, 99, 99];

      this._visible = true;
      this._needsResize = true;
      this._resizeObs = null;
      this._motionMq = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
      this._reducedMotion = !!(this._motionMq && this._motionMq.matches);
      this._onMotionChange = (e) => { this._reducedMotion = !!e.matches; };
      if (this._motionMq && this._motionMq.addEventListener) {
        this._motionMq.addEventListener('change', this._onMotionChange);
      }

      this.keys = new Set();
      this.dragging = false;
      this.dragPan = false;
      this.lastX = 0;
      this.lastY = 0;
      this.fpsAcc = 0;
      this.fpsFrames = 0;
      this.fpsLast = performance.now();
      this.currentFps = 0;
      this.rafId = null;
      this.disposed = false;

      this._bindEvents();
      this.resize();
      this._startLoop();
    }

    _bindEvents() {
      this._onDown = (e) => {
        if (!this.scene) return;
        this.dragging = true;
        this.dragPan = e.shiftKey || e.button === 2 || e.button === 1;
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        this.canvas.setPointerCapture(e.pointerId);
      };
      this._onMove = (e) => {
        if (!this.dragging || !this.scene) return;
        const dx = e.clientX - this.lastX;
        const dy = e.clientY - this.lastY;
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        if (this.dragPan) {
          const panScale = this.radius * 0.0014;
          const right = [Math.cos(this.yaw), 0, -Math.sin(this.yaw)];
          const up = [0, 1, 0];
          this.target[0] -= right[0] * dx * panScale - up[0] * dy * panScale;
          this.target[1] += dy * panScale;
          this.target[2] -= right[2] * dx * panScale;
        } else {
          this.yaw -= dx * 0.0045;
          this.pitch = Math.max(-1.05, Math.min(1.05, this.pitch - dy * 0.0045));
        }
      };
      this._onUp = () => { this.dragging = false; };
      this._onWheel = (e) => {
        if (!this.scene) return;
        e.preventDefault();
        const factor = Math.exp(e.deltaY * 0.0012);
        this.radius = Math.max(0.4, Math.min(24, this.radius * factor));
      };
      this._onDbl = () => this.resetCamera();
      this._onCtx = (e) => e.preventDefault();
      this._onKeyDown = (e) => {
        const target = e.target;
        const tag = (target && target.tagName) || '';
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (target && target.isContentEditable)) return;
        if (document.querySelector('.modal-backdrop:not(.hidden)')) return;
        this.keys.add(e.key.toLowerCase());
      };
      this._onKeyUp = (e) => this.keys.delete(e.key.toLowerCase());
      this._onResize = () => { this._needsResize = true; };
      this._onHostPressure = (e) => {
        const d = (e && e.detail) || {};
        if (d.level === 'warning' || d.level === 'critical') {
          this.motionMode = 'manual';
          if (d.level === 'critical') {
            this._pausedForPressure = true;
          }
        } else {
          this._pausedForPressure = false;
        }
      };
      window.addEventListener('studio:host-pressure', this._onHostPressure);

      if (typeof ResizeObserver !== 'undefined') {
        this._resizeObs = new ResizeObserver((entries) => {
          for (const entry of entries) {
            const cr = entry.contentRect;
            this._visible = cr.width > 0 && cr.height > 0;
          }
          this._needsResize = true;
        });
        this._resizeObs.observe(this.canvas.parentElement || this.canvas);
      }

      this.canvas.addEventListener('pointerdown', this._onDown);
      this.canvas.addEventListener('pointermove', this._onMove);
      this.canvas.addEventListener('pointerup', this._onUp);
      this.canvas.addEventListener('pointercancel', this._onUp);
      this.canvas.addEventListener('wheel', this._onWheel, { passive: false });
      this.canvas.addEventListener('dblclick', this._onDbl);
      this.canvas.addEventListener('contextmenu', this._onCtx);
      window.addEventListener('keydown', this._onKeyDown);
      window.addEventListener('keyup', this._onKeyUp);
      window.addEventListener('resize', this._onResize);
    }

    async loadUrl(url, maxPoints = null) {
      if (maxPoints !== null) this.maxPoints = maxPoints;
      const resp = await fetch(url);
      if (!resp.ok) throw new Error(`Failed to fetch PLY: HTTP ${resp.status}`);
      const buf = await resp.arrayBuffer();
      this.parsed = parsePly(buf);
      this._rebuildScene();
      this.resetCamera();
      return { total: this.scene.totalInFile, rendered: this.scene.count };
    }

    setPointBudget(maxPoints) {
      this.maxPoints = maxPoints;
      if (this.parsed) {
        this._rebuildScene();
      }
    }

    _rebuildScene() {
      const gl = this.gl;
      this.scene = buildSceneData(this.parsed, this.maxPoints);
      const n = this.scene.count;

      this.sortedPos = new Float32Array(n * 3);
      this.sortedCol = new Float32Array(n * 4);
      this.sortedCovA = new Float32Array(n * 3);
      this.sortedCovB = new Float32Array(n * 3);
      this.sortKeys = new Uint16Array(n);
      this.sortOrder = new Uint32Array(n);
      this.sortDists = new Float32Array(n);

      gl.bindVertexArray(this.vao);
      const setupInst = (buf, loc, size, data) => {
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW);
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
        gl.vertexAttribDivisor(loc, 1);
      };
      setupInst(this.posBuf, 1, 3, this.sortedPos);
      setupInst(this.colBuf, 2, 4, this.sortedCol);
      setupInst(this.covABuf, 3, 3, this.sortedCovA);
      setupInst(this.covBBuf, 4, 3, this.sortedCovB);
      gl.bindVertexArray(null);

      this.baseRadius = this.scene.medianDepth;
      this.baseTarget = [0, 0, -this.scene.medianDepth];
      this.lastSortDir = [99, 99, 99];
      this._sortForCamera(this._getEye());
      if (this.onStats) {
        this.onStats({ rendered: n, total: this.scene.totalInFile, fps: this.currentFps });
      }
    }

    resetCamera() {
      this.yaw = 0;
      this.pitch = 0;
      this.radius = this.baseRadius;
      this.target = [...this.baseTarget];
      this.motionT = 0;
      this.lastSortDir = [99, 99, 99];
    }

    setMotionMode(mode) {
      this.motionMode = mode || 'manual';
      if (this.motionMode === 'manual') return;
      this.motionT = 0;
    }

    setFov(deg) {
      this.fovDeg = Math.max(30, Math.min(90, Number(deg) || 55));
    }

    _getCameraPose(overridePose = null) {
      let yaw = this.yaw;
      let pitch = this.pitch;
      let radius = this.radius;
      if (overridePose) {
        yaw = overridePose.yaw;
        pitch = overridePose.pitch;
        radius = overridePose.radius;
      } else if (this._reducedMotion) {
        // Respect prefers-reduced-motion by pausing automatic camera sway/orbit.
      } else if (this.motionMode === 'sway') {
        yaw += Math.sin(this.motionT * 0.9) * 0.16;
        pitch += Math.sin(this.motionT * 0.45) * 0.05;
      } else if (this.motionMode === 'orbit') {
        yaw += Math.sin(this.motionT * 0.55) * 0.34;
        pitch += Math.cos(this.motionT * 0.35) * 0.06;
      } else if (this.motionMode === 'dolly') {
        radius = Math.max(0.5, this.baseRadius * (0.86 + 0.24 * Math.sin(this.motionT * 0.7)));
        yaw += Math.sin(this.motionT * 0.35) * 0.06;
      }
      const cp = Math.cos(pitch);
      const eye = [
        this.target[0] + Math.sin(yaw) * cp * radius,
        this.target[1] + Math.sin(pitch) * radius,
        this.target[2] + Math.cos(yaw) * cp * radius
      ];
      return { eye, target: this.target };
    }

    _getEye() {
      return this._getCameraPose().eye;
    }

    _sortForCamera(eye) {
      if (!this.scene) return;
      const dx = eye[0] - this.target[0];
      const dy = eye[1] - this.target[1];
      const dz = eye[2] - this.target[2];
      const dLen = Math.hypot(dx, dy, dz) || 1;
      const vx = -dx / dLen, vy = -dy / dLen, vz = -dz / dLen;

      const dotMoved = vx * this.lastSortDir[0] + vy * this.lastSortDir[1] + vz * this.lastSortDir[2];
      const posMoved = Math.hypot(eye[0] - this.lastSortPos[0], eye[1] - this.lastSortPos[1], eye[2] - this.lastSortPos[2]);
      if (dotMoved > 0.9992 && posMoved < 0.04) return;

      this.lastSortDir = [vx, vy, vz];
      this.lastSortPos = [eye[0], eye[1], eye[2]];

      const { count, positions, colors, covA, covB } = this.scene;
      const ex = eye[0], ey = eye[1], ez = eye[2];
      let minD = Infinity, maxD = -Infinity;
      const dists = (this.sortDists && this.sortDists.length === count)
        ? this.sortDists
        : (this.sortDists = new Float32Array(count));
      for (let i = 0; i < count; i++) {
        const px = positions[i * 3 + 0] - ex;
        const py = positions[i * 3 + 1] - ey;
        const pz = positions[i * 3 + 2] - ez;
        const d = px * vx + py * vy + pz * vz;
        dists[i] = d;
        if (d < minD) minD = d;
        if (d > maxD) maxD = d;
      }

      const span = Math.max(1e-4, maxD - minD);
      const scale = 65535.0 / span;
      const buckets = this.buckets;
      buckets.fill(0);
      for (let i = 0; i < count; i++) {
        // Back-to-front: farthest gets lowest bucket index
        const norm = 1.0 - (dists[i] - minD) / span;
        const b = Math.max(0, Math.min(65535, (norm * 65535.0) | 0));
        this.sortKeys[i] = b;
        buckets[b]++;
      }
      let sum = 0;
      for (let b = 0; b < 65536; b++) {
        this.bucketOff[b] = sum;
        sum += buckets[b];
      }
      const order = this.sortOrder;
      for (let i = 0; i < count; i++) {
        const b = this.sortKeys[i];
        order[this.bucketOff[b]++] = i;
      }

      const sp = this.sortedPos, sc = this.sortedCol, ca = this.sortedCovA, cb = this.sortedCovB;
      for (let k = 0; k < count; k++) {
        const i = order[k];
        const i3 = i * 3, k3 = k * 3;
        const i4 = i * 4, k4 = k * 4;
        sp[k3] = positions[i3]; sp[k3 + 1] = positions[i3 + 1]; sp[k3 + 2] = positions[i3 + 2];
        sc[k4] = colors[i4]; sc[k4 + 1] = colors[i4 + 1]; sc[k4 + 2] = colors[i4 + 2]; sc[k4 + 3] = colors[i4 + 3];
        ca[k3] = covA[i3]; ca[k3 + 1] = covA[i3 + 1]; ca[k3 + 2] = covA[i3 + 2];
        cb[k3] = covB[i3]; cb[k3 + 1] = covB[i3 + 1]; cb[k3 + 2] = covB[i3 + 2];
      }

      const gl = this.gl;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.posBuf);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, sp);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.colBuf);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, sc);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.covABuf);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, ca);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.covBBuf);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, cb);
    }

    _stepKeys(dt) {
      if (!this.scene || !this.keys.size) return;
      const spd = this.baseRadius * 0.65 * dt;
      const fwd = [-Math.sin(this.yaw), 0, -Math.cos(this.yaw)];
      const right = [Math.cos(this.yaw), 0, -Math.sin(this.yaw)];
      if (this.keys.has('w') || this.keys.has('arrowup')) {
        this.target[0] += fwd[0] * spd; this.target[2] += fwd[2] * spd;
      }
      if (this.keys.has('s') || this.keys.has('arrowdown')) {
        this.target[0] -= fwd[0] * spd; this.target[2] -= fwd[2] * spd;
      }
      if (this.keys.has('a') || this.keys.has('arrowleft')) {
        this.target[0] -= right[0] * spd; this.target[2] -= right[2] * spd;
      }
      if (this.keys.has('d') || this.keys.has('arrowright')) {
        this.target[0] += right[0] * spd; this.target[2] += right[2] * spd;
      }
    }

    resize() {
      const parent = this.canvas.parentElement;
      if (!parent) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(1, Math.floor(parent.clientWidth * dpr));
      const h = Math.max(1, Math.floor(parent.clientHeight * dpr));
      if (this.canvas.width !== w || this.canvas.height !== h) {
        this.canvas.width = w;
        this.canvas.height = h;
      }
      this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    }

    renderOnce(overridePose = null) {
      const gl = this.gl;
      gl.clear(gl.COLOR_BUFFER_BIT);
      if (!this.scene || this.scene.count === 0) return;

      const w = this.canvas.width;
      const h = this.canvas.height;
      const fovRad = (this.fovDeg * Math.PI) / 180;
      const fy = (h * 0.5) / Math.tan(fovRad * 0.5);
      const fx = fy;

      const { eye, target } = this._getCameraPose(overridePose);
      this._sortForCamera(eye);

      const view = mat4LookAt(eye, target, [0, 1, 0]);
      const proj = mat4Perspective(fovRad, w / Math.max(1, h), 0.05, 100.0);

      gl.useProgram(this.prog);
      gl.uniformMatrix4fv(this.uView, false, view);
      gl.uniformMatrix4fv(this.uProj, false, proj);
      gl.uniform2f(this.uViewport, w, h);
      gl.uniform2f(this.uFocal, fx, fy);

      gl.bindVertexArray(this.vao);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, this.scene.count);
      gl.bindVertexArray(null);
    }

    _startLoop() {
      let prev = performance.now();
      const tick = (now) => {
        if (this.disposed) return;
        const dt = Math.min(0.05, (now - prev) / 1000);
        prev = now;

        if (this._needsResize) {
          this.resize();
          this._needsResize = false;
        }
        if (this._visible && !this._pausedForPressure) {
          if (this.scene) {
            if (this.motionMode !== 'manual' && !this._reducedMotion && !this.dragging) {
              this.motionT += dt;
            }
            this._stepKeys(dt);
            this.renderOnce();
            this.fpsFrames++;
            this.fpsAcc += now - this.fpsLast;
            this.fpsLast = now;
            if (this.fpsAcc >= 600) {
              this.currentFps = Math.round((this.fpsFrames * 1000) / this.fpsAcc);
              this.fpsFrames = 0;
              this.fpsAcc = 0;
              if (this.onStats) {
                this.onStats({ rendered: this.scene.count, total: this.scene.totalInFile, fps: this.currentFps });
              }
            }
          }
        }
        this.rafId = requestAnimationFrame(tick);
      };
      this.rafId = requestAnimationFrame(tick);
    }

    autoFitCamera() {
      if (!this.scene || !this.scene.positions || !this.scene.count) return;
      const p = this.scene.positions;
      const n = this.scene.count;
      let cx = 0, cy = 0, cz = 0;
      const stride = Math.max(1, Math.floor(n / 4000));
      let samples = 0;
      for (let i = 0; i < n; i += stride) {
        cx += p[i * 3]; cy += p[i * 3 + 1]; cz += p[i * 3 + 2];
        samples++;
      }
      if (samples > 0) {
        this.target = [cx / samples, cy / samples, cz / samples];
        this.lastSortDir = [99, 99, 99];
      }
    }

    capturePngBlob() {
      this.renderOnce();
      return new Promise((resolve) => this.canvas.toBlob((blob) => resolve(blob), 'image/png'));
    }

    captureHighResPngBlob(scale = 2) {
      const gl = this.gl;
      const prevW = this.canvas.width;
      const prevH = this.canvas.height;
      const s = Math.max(1, Math.min(4, Number(scale) || 2));
      this.canvas.width = Math.min(4096, Math.max(1, Math.round(prevW * s)));
      this.canvas.height = Math.min(4096, Math.max(1, Math.round(prevH * s)));
      gl.viewport(0, 0, this.canvas.width, this.canvas.height);
      this.renderOnce();
      return new Promise((resolve) => {
        this.canvas.toBlob((blob) => {
          this.canvas.width = prevW;
          this.canvas.height = prevH;
          gl.viewport(0, 0, prevW, prevH);
          this.renderOnce();
          resolve(blob);
        }, 'image/png');
      });
    }

    renderTrajectoryFrames(mode, numFrames = 72) {
      if (!this.scene) throw new Error('Load a 3D scene first.');
      const frames = [];
      const activeMode = mode && mode !== 'manual' ? mode : 'sway';
      for (let i = 0; i < numFrames; i++) {
        const u = i / numFrames;
        const theta = u * Math.PI * 2;
        let pose = { yaw: this.yaw, pitch: this.pitch, radius: this.radius };
        if (activeMode === 'orbit') {
          pose.yaw += Math.sin(theta) * 0.34;
          pose.pitch += (Math.cos(theta) - 1) * 0.04;
        } else if (activeMode === 'dolly') {
          pose.radius = Math.max(0.5, this.baseRadius * (1.02 - 0.24 * (0.5 - 0.5 * Math.cos(theta))));
          pose.yaw += Math.sin(theta) * 0.06;
        } else {
          pose.yaw += Math.sin(theta) * 0.16;
          pose.pitch += Math.sin(theta * 2) * 0.03;
        }
        this.lastSortDir = [99, 99, 99];
        this.renderOnce(pose);
        frames.push(this.canvas.toDataURL('image/jpeg', 0.88));
      }
      this.lastSortDir = [99, 99, 99];
      this.renderOnce();
      return frames;
    }

    async renderTrajectoryFramesAsync(mode, numFrames = 72) {
      if (!this.scene) throw new Error('Load a 3D scene first.');
      const frames = [];
      const activeMode = mode && mode !== 'manual' ? mode : 'sway';
      for (let i = 0; i < numFrames; i++) {
        const u = i / numFrames;
        const theta = u * Math.PI * 2;
        const pose = { yaw: this.yaw, pitch: this.pitch, radius: this.radius };
        if (activeMode === 'orbit') {
          pose.yaw += Math.sin(theta) * 0.34;
          pose.pitch += (Math.cos(theta) - 1) * 0.04;
        } else if (activeMode === 'dolly') {
          pose.radius = Math.max(0.5, this.baseRadius * (1.02 - 0.24 * (0.5 - 0.5 * Math.cos(theta))));
          pose.yaw += Math.sin(theta) * 0.06;
        } else {
          pose.yaw += Math.sin(theta) * 0.16;
          pose.pitch += Math.sin(theta * 2) * 0.03;
        }
        this.lastSortDir = [99, 99, 99];
        this.renderOnce(pose);
        const dataUrl = await new Promise((resolve, reject) => {
          this.canvas.toBlob((blob) => {
            if (!blob) { reject(new Error('Frame capture failed')); return; }
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result));
            reader.onerror = () => reject(new Error('Frame read failed'));
            reader.readAsDataURL(blob);
          }, 'image/jpeg', 0.88);
        });
        frames.push(dataUrl);
        await new Promise((resolve) => requestAnimationFrame(resolve));
      }
      this.lastSortDir = [99, 99, 99];
      this.renderOnce();
      return frames;
    }

    destroy() {
      this.disposed = true;
      if (this.rafId) cancelAnimationFrame(this.rafId);
      if (this._resizeObs) {
        this._resizeObs.disconnect();
        this._resizeObs = null;
      }
      if (this._motionMq && this._motionMq.removeEventListener) {
        this._motionMq.removeEventListener('change', this._onMotionChange);
      }
      this.canvas.removeEventListener('pointerdown', this._onDown);
      this.canvas.removeEventListener('pointermove', this._onMove);
      this.canvas.removeEventListener('pointerup', this._onUp);
      this.canvas.removeEventListener('pointercancel', this._onUp);
      this.canvas.removeEventListener('wheel', this._onWheel);
      this.canvas.removeEventListener('dblclick', this._onDbl);
      this.canvas.removeEventListener('contextmenu', this._onCtx);
      window.removeEventListener('keydown', this._onKeyDown);
      window.removeEventListener('keyup', this._onKeyUp);
      window.removeEventListener('resize', this._onResize);
      if (this._onHostPressure) window.removeEventListener('studio:host-pressure', this._onHostPressure);

      const gl = this.gl;
      if (gl) {
        if (this.cornerBuf) gl.deleteBuffer(this.cornerBuf);
        if (this.posBuf) gl.deleteBuffer(this.posBuf);
        if (this.colBuf) gl.deleteBuffer(this.colBuf);
        if (this.covABuf) gl.deleteBuffer(this.covABuf);
        if (this.covBBuf) gl.deleteBuffer(this.covBBuf);
        if (this.vao) gl.deleteVertexArray(this.vao);
        if (this.prog) gl.deleteProgram(this.prog);
      }
      this.sortedPos = null;
      this.sortedCol = null;
      this.sortedCovA = null;
      this.sortedCovB = null;
      this.sortKeys = null;
      this.sortOrder = null;
      this.sortDists = null;
      this.scene = null;
      this.parsed = null;
    }
  }

  window.SplatViewer = SplatViewer;
})();
