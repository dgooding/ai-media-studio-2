/* AI Media Studio — Next-Gen WebGL2 3D Gaussian Splat Viewer v2
 * - Static GPU Data Textures (RGBA32F) + Dedicated Web Worker 16-bit Radix Sort (4-byte index upload)
 * - Spherical Harmonics (DC + Degree 1 view-dependent lighting)
 * - Mip-Splatting EWA Anti-Aliasing + Premultiplied Alpha + ACES Filmic Tone Mapping
 * - Native .PLY and .SPZ (Niantic v2 gzip) Decoder
 * - 3 Camera Modes: Orbit, Walk Inside (6DoF + Click-to-Teleport), and Dollhouse
 * 100% Offline, Zero External Dependencies, Strict CSP Safe.
 */
(() => {
  'use strict';

  const SH_C0 = 0.28209479177387814;
  const SPZ_MAGIC = 0x5053474e;
  const SPZ_COLOR_SCALE = 0.15;
  const TEX_W = 2048;

  function sigmoid(x) {
    if (x >= 0) {
      const e = Math.exp(-Math.min(x, 60));
      return 1 / (1 + e);
    }
    const e = Math.exp(Math.max(x, -60));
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

  async function gunzipBuffer(buffer) {
    if (typeof DecompressionStream === 'undefined') {
      throw new Error('This browser does not support DecompressionStream for .SPZ files.');
    }
    const ds = new DecompressionStream('gzip');
    const stream = new Blob([buffer]).stream().pipeThrough(ds);
    return new Response(stream).arrayBuffer();
  }

  function parseSpzPayload(rawBuffer) {
    const dv = new DataView(rawBuffer);
    if (rawBuffer.byteLength < 16) throw new Error('Invalid SPZ: truncated header');
    const magic = dv.getUint32(0, true);
    if (magic !== SPZ_MAGIC) throw new Error('Invalid SPZ magic header');
    const version = dv.getUint32(4, true);
    if (version !== 2) throw new Error(`Unsupported SPZ version: ${version}`);
    const count = dv.getUint32(8, true);
    if (count <= 0) throw new Error('SPZ contains zero Gaussians');
    const shDegree = dv.getUint8(12);
    const fracBits = dv.getUint8(13);
    if (shDegree > 3) throw new Error(`Invalid SPZ shDegree: ${shDegree} (must be 0-3)`);
    if (fracBits > 24) throw new Error(`Invalid SPZ fracBits: ${fracBits} (must be 0-24)`);
    const restN = shDegree === 1 ? 9 : shDegree === 2 ? 24 : shDegree === 3 ? 45 : 0;
    const expected = 16 + count * 19 + count * restN;
    if (rawBuffer.byteLength !== expected) throw new Error(
      `Invalid SPZ payload size: got ${rawBuffer.byteLength}, expected ${expected}`
    );
    return {
      format: 'spz',
      version,
      count,
      shDegree,
      fracBits,
      restN,
      u8: new Uint8Array(rawBuffer)
    };
  }

  function parsePly(buffer) {
    const u8 = new Uint8Array(buffer);
    const maxHead = Math.min(u8.length, 65536);
    const headStr = new TextDecoder('ascii').decode(u8.subarray(0, maxHead));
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
        props[parts[2]] = { offset: stride, type: parts[1] };
        stride += typeByteSize(parts[1]);
      }
    }
    if (format !== 'binary_little_endian') throw new Error(`Unsupported PLY format: ${format}`);
    if (vertexCount <= 0 || stride <= 0) throw new Error('PLY contains zero vertices');
    for (const k of ['x', 'y', 'z']) {
      if (!props[k]) throw new Error(`PLY missing required property '${k}'`);
    }
    const dv = new DataView(buffer, dataStart);
    const maxAvail = Math.min(vertexCount, Math.floor((buffer.byteLength - dataStart) / stride));
    return { format: 'ply', dv, count: maxAvail, stride, props };
  }

  function buildSceneData(parsed, maxPoints) {
    const count = parsed.count;
    const target = maxPoints > 0 && maxPoints < count ? maxPoints : count;
    const pickIndices = new Uint32Array(target);
    if (target === count) {
      for (let i = 0; i < count; i++) pickIndices[i] = i;
    } else {
      for (let k = 0; k < target; k++) pickIndices[k] = Math.floor((k * count) / target);
    }

    const n = pickIndices.length;
    const texH = Math.max(1, Math.ceil(n / TEX_W));
    const texLen = TEX_W * texH * 4;

    const positions = new Float32Array(n * 3); // kept for Worker sort + raycast teleport
    const texPosOp = new Float32Array(texLen);  // x, y, z, alpha
    const texCol = new Float32Array(texLen);    // r, g, b, shFlag
    const texCovA = new Float32Array(texLen);   // c0, c1, c2, c3
    const texCovB = new Float32Array(texLen);   // c4, c5, 0, 0
    const covTmp = new Float32Array(6);

    let hasSH1 = false;
    let texSH1 = null;
    let sh1H = 1;

    const xs = [], ys = [], zs = [];
    const sampleStep = Math.max(1, (n / 4096) | 0);

    if (parsed.format === 'spz') {
      const { u8, fracBits, restN } = parsed;
      hasSH1 = restN >= 9;
      if (hasSH1) {
        sh1H = Math.max(1, Math.ceil((n * 3) / TEX_W));
        texSH1 = new Float32Array(TEX_W * sh1H * 4);
      }
      const posOff = 16;
      const alpOff = posOff + count * 9;
      const colOff = alpOff + count;
      const sclOff = colOff + count * 3;
      const rotOff = sclOff + count * 3;
      const shOff = rotOff + count * 3;
      const invScale = 1.0 / (1 << fracBits);

      for (let k = 0; k < n; k++) {
        const i = pickIndices[k];
        const p9 = posOff + i * 9;
        let rx = u8[p9] | (u8[p9 + 1] << 8) | (u8[p9 + 2] << 16);
        let ry = u8[p9 + 3] | (u8[p9 + 4] << 8) | (u8[p9 + 5] << 16);
        let rz = u8[p9 + 6] | (u8[p9 + 7] << 8) | (u8[p9 + 8] << 16);
        if (rx & 0x800000) rx -= 0x1000000;
        if (ry & 0x800000) ry -= 0x1000000;
        if (rz & 0x800000) rz -= 0x1000000;

        const x = rx * invScale;
        const y = -(ry * invScale);
        const z = -(rz * invScale);

        positions[k * 3] = x;
        positions[k * 3 + 1] = y;
        positions[k * 3 + 2] = z;

        if (k % sampleStep === 0 && Number.isFinite(z)) {
          xs.push(x); ys.push(y); zs.push(z);
        }

        const c3 = i * 3;
        const dc0 = (u8[colOff + c3] / 255.0 - 0.5) / SPZ_COLOR_SCALE;
        const dc1 = (u8[colOff + c3 + 1] / 255.0 - 0.5) / SPZ_COLOR_SCALE;
        const dc2 = (u8[colOff + c3 + 2] / 255.0 - 0.5) / SPZ_COLOR_SCALE;
        const r = Math.max(0, Math.min(2, 0.5 + SH_C0 * dc0));
        const g = Math.max(0, Math.min(2, 0.5 + SH_C0 * dc1));
        const b = Math.max(0, Math.min(2, 0.5 + SH_C0 * dc2));
        const a = u8[alpOff + i] / 255.0;

        const sx = Math.exp(Math.max(-10, Math.min(4, u8[sclOff + c3] / 16.0 - 10.0)));
        const sy = Math.exp(Math.max(-10, Math.min(4, u8[sclOff + c3 + 1] / 16.0 - 10.0)));
        const sz = Math.exp(Math.max(-10, Math.min(4, u8[sclOff + c3 + 2] / 16.0 - 10.0)));

        const qx = (u8[rotOff + c3] - 127.5) / 127.5;
        const qy = -((u8[rotOff + c3 + 1] - 127.5) / 127.5);
        const qz = -((u8[rotOff + c3 + 2] - 127.5) / 127.5);
        const qw = Math.sqrt(Math.max(0, 1 - (qx * qx + qy * qy + qz * qz)));

        quatToCov3D(qw, qx, qy, qz, sx, sy, sz, covTmp, 0);

        const t4 = k * 4;
        texPosOp[t4] = x; texPosOp[t4 + 1] = y; texPosOp[t4 + 2] = z; texPosOp[t4 + 3] = a;
        texCol[t4] = r; texCol[t4 + 1] = g; texCol[t4 + 2] = b; texCol[t4 + 3] = hasSH1 ? 1.0 : 0.0;
        texCovA[t4] = covTmp[0]; texCovA[t4 + 1] = covTmp[1]; texCovA[t4 + 2] = covTmp[2]; texCovA[t4 + 3] = covTmp[3];
        texCovB[t4] = covTmp[4]; texCovB[t4 + 1] = covTmp[5];

        if (hasSH1) {
          const sb = shOff + i * restN;
          const b0 = (k * 3) * 4;
          // 3 SH1 basis coefficients (x, y, z) x RGB
          for (let c = 0; c < 3; c++) {
            const o = b0 + c * 4;
            texSH1[o + 0] = (u8[sb + c * 3 + 0] - 128.0) / 128.0;
            texSH1[o + 1] = (u8[sb + c * 3 + 1] - 128.0) / 128.0;
            texSH1[o + 2] = (u8[sb + c * 3 + 2] - 128.0) / 128.0;
            texSH1[o + 3] = 0;
          }
        }
      }
    } else {
      const { dv, stride, props } = parsed;
      const pX = props.x, pY = props.y, pZ = props.z;
      const pDC0 = props.f_dc_0, pDC1 = props.f_dc_1, pDC2 = props.f_dc_2;
      const pRed = props.red, pGreen = props.green, pBlue = props.blue;
      const pOp = props.opacity;
      const pS0 = props.scale_0, pS1 = props.scale_1, pS2 = props.scale_2;
      const pR0 = props.rot_0, pR1 = props.rot_1, pR2 = props.rot_2, pR3 = props.rot_3;

      const restProps = [];
      for (let r = 0; r < 9; r++) {
        if (props[`f_rest_${r}`]) restProps.push(props[`f_rest_${r}`]);
      }
      hasSH1 = restProps.length === 9;
      const totalRest = Object.keys(props).filter((k) => k.startsWith('f_rest_')).length;
      const restStride = totalRest >= 45 ? 15 : totalRest >= 24 ? 8 : 3;
      if (hasSH1) {
        sh1H = Math.max(1, Math.ceil((n * 3) / TEX_W));
        texSH1 = new Float32Array(TEX_W * sh1H * 4);
      }

      for (let k = 0; k < n; k++) {
        const i = pickIndices[k];
        const base = i * stride;
        const x = readProp(dv, base + pX.offset, pX.type);
        const y = -readProp(dv, base + pY.offset, pY.type);
        const z = -readProp(dv, base + pZ.offset, pZ.type);
        positions[k * 3] = x;
        positions[k * 3 + 1] = y;
        positions[k * 3 + 2] = z;

        if (k % sampleStep === 0 && Number.isFinite(z)) {
          xs.push(x); ys.push(y); zs.push(z);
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

        const sx = pS0 ? Math.exp(Math.max(-10, Math.min(4, readProp(dv, base + pS0.offset, pS0.type)))) : 0.015;
        const sy = pS1 ? Math.exp(Math.max(-10, Math.min(4, readProp(dv, base + pS1.offset, pS1.type)))) : 0.015;
        const sz = pS2 ? Math.exp(Math.max(-10, Math.min(4, readProp(dv, base + pS2.offset, pS2.type)))) : 0.015;

        const qw = pR0 ? readProp(dv, base + pR0.offset, pR0.type) : 1;
        const qx = pR1 ? readProp(dv, base + pR1.offset, pR1.type) : 0;
        const qy = pR2 ? -readProp(dv, base + pR2.offset, pR2.type) : 0;
        const qz = pR3 ? -readProp(dv, base + pR3.offset, pR3.type) : 0;

        quatToCov3D(qw, qx, qy, qz, sx, sy, sz, covTmp, 0);

        const t4 = k * 4;
        texPosOp[t4] = x; texPosOp[t4 + 1] = y; texPosOp[t4 + 2] = z; texPosOp[t4 + 3] = Math.max(0, Math.min(1, a));
        texCol[t4] = Math.max(0, Math.min(2, r));
        texCol[t4 + 1] = Math.max(0, Math.min(2, g));
        texCol[t4 + 2] = Math.max(0, Math.min(2, b));
        texCol[t4 + 3] = hasSH1 ? 1.0 : 0.0;
        texCovA[t4] = covTmp[0]; texCovA[t4 + 1] = covTmp[1]; texCovA[t4 + 2] = covTmp[2]; texCovA[t4 + 3] = covTmp[3];
        texCovB[t4] = covTmp[4]; texCovB[t4 + 1] = covTmp[5];

        if (hasSH1) {
          const b0 = (k * 3) * 4;
          for (let c = 0; c < 3; c++) {
            const pR = props[`f_rest_${c}`];
            const pG = props[`f_rest_${restStride + c}`];
            const pB = props[`f_rest_${restStride * 2 + c}`];
            const o = b0 + c * 4;
            texSH1[o + 0] = pR ? readProp(dv, base + pR.offset, pR.type) : 0;
            texSH1[o + 1] = pG ? readProp(dv, base + pG.offset, pG.type) : 0;
            texSH1[o + 2] = pB ? readProp(dv, base + pB.offset, pB.type) : 0;
            texSH1[o + 3] = 0;
          }
        }
      }
    }

    xs.sort((a, b) => a - b);
    ys.sort((a, b) => a - b);
    zs.sort((a, b) => a - b);
    const pct = (arr, p, def) => (arr.length ? arr[Math.min(arr.length - 1, Math.floor(arr.length * p))] : def);
    const negZ = zs.filter((v) => v < -0.05).map((v) => -v).sort((a, b) => a - b);
    const medianDepth = negZ.length ? Math.max(0.8, Math.min(20, pct(negZ, 0.42, 3.0))) : 3.0;
    const bounds = {
      min: [pct(xs, 0.05, -2), pct(ys, 0.05, -1.5), pct(zs, 0.05, -5)],
      max: [pct(xs, 0.95, 2), pct(ys, 0.95, 1.5), pct(zs, 0.95, 0)],
      center: [pct(xs, 0.5, 0), pct(ys, 0.5, 0), pct(zs, 0.5, -3)]
    };

    return {
      totalInFile: count,
      count: n,
      texH,
      sh1H,
      hasSH1,
      positions,
      texPosOp,
      texCol,
      texCovA,
      texCovB,
      texSH1,
      medianDepth,
      bounds
    };
  }

  const VERT_SRC = `#version 300 es
  precision highp float;
  precision highp int;

  layout(location = 0) in vec2 aCorner;
  layout(location = 1) in uint aSplatIndex;

  uniform sampler2D uTexPosOp;
  uniform sampler2D uTexCol;
  uniform sampler2D uTexCovA;
  uniform sampler2D uTexCovB;
  uniform sampler2D uTexSH1;
  uniform int uHasSH1;

  uniform mat4 uView;
  uniform mat4 uProj;
  uniform vec3 uCamPos;
  uniform vec2 uViewport;
  uniform vec2 uFocal;

  out vec4 vColor;
  out vec2 vOffset;

  const float SH_C1 = 0.4886025119029199;

  ivec2 idxToUV(int idx) {
    return ivec2(idx & 2047, idx >> 11);
  }

  void main() {
    int idx = int(aSplatIndex);
    ivec2 uv = idxToUV(idx);
    vec4 posOp = texelFetch(uTexPosOp, uv, 0);
    if (posOp.w < 0.015) {
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      return;
    }

    vec3 aPos = posOp.xyz;
    vec4 cam = uView * vec4(aPos, 1.0);
    if (cam.z >= -0.05) {
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      return;
    }

    vec4 covA = texelFetch(uTexCovA, uv, 0);
    vec4 covB = texelFetch(uTexCovB, uv, 0);
    vec4 col = texelFetch(uTexCol, uv, 0);

    float z = -cam.z;
    float invZ = 1.0 / z;
    float invZ2 = invZ * invZ;

    mat3 Vrk = mat3(
      covA.x, covA.y, covA.z,
      covA.y, covA.w, covB.x,
      covA.z, covB.x, covB.y
    );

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

    // Mip-Splatting EWA anti-aliasing with energy-preserving opacity compensation
    float detOrig = max(1e-6, cov[0][0] * cov[1][1] - cov[0][1] * cov[0][1]);
    float cxx = cov[0][0] + 0.30;
    float cxy = cov[0][1];
    float cyy = cov[1][1] + 0.30;
    float detBlur = max(1e-6, cxx * cyy - cxy * cxy);
    float aaComp = sqrt(clamp(detOrig / detBlur, 0.05, 1.0));

    float mid = 0.5 * (cxx + cyy);
    float rad = sqrt(max(0.0, mid * mid - detBlur));
    float lam1 = mid + rad;
    float lam2 = max(0.05, mid - rad);

    vec2 eigVec = (abs(cxy) > 1e-6) ? normalize(vec2(cxy, lam1 - cxx)) : vec2(1.0, 0.0);
    float maxRadius = 256.0;
    vec2 maj = eigVec * min(sqrt(lam1) * 2.6, maxRadius);
    vec2 minA = vec2(-eigVec.y, eigVec.x) * min(sqrt(lam2) * 2.6, maxRadius);

    vec4 clip = uProj * cam;
    vec2 ndcCenter = clip.xy / clip.w;
    vec2 screenOff = (aCorner.x * maj + aCorner.y * minA) * 2.0 / uViewport;

    vec3 rgb = col.rgb;
    if (uHasSH1 == 1 && col.w > 0.5) {
      vec3 dir = normalize(aPos - uCamPos);
      int sb = idx * 3;
      vec3 sh0 = texelFetch(uTexSH1, idxToUV(sb + 0), 0).rgb;
      vec3 sh1 = texelFetch(uTexSH1, idxToUV(sb + 1), 0).rgb;
      vec3 sh2 = texelFetch(uTexSH1, idxToUV(sb + 2), 0).rgb;
      rgb += SH_C1 * (-sh0 * dir.y + sh1 * dir.z - sh2 * dir.x);
      rgb = max(rgb, vec3(0.0));
    }

    gl_Position = vec4(ndcCenter + screenOff, clip.z / clip.w, 1.0);
    vColor = vec4(rgb, clamp(posOp.w * aaComp, 0.0, 1.0));
    vOffset = aCorner * 2.6;
  }`;

  const FRAG_SRC = `#version 300 es
  precision highp float;

  in vec4 vColor;
  in vec2 vOffset;
  uniform float uExposure;
  uniform float uContrast;
  out vec4 fragColor;

  vec3 acesFilm(vec3 x) {
    const float a = 2.51;
    const float b = 0.03;
    const float c = 2.43;
    const float d = 0.59;
    const float e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
  }

  void main() {
    float r2 = dot(vOffset, vOffset);
    if (r2 > 6.76) discard;
    float w = exp(-0.5 * r2);
    float alpha = vColor.a * w;
    if (alpha < 0.006) discard;
    vec3 col = vColor.rgb * uExposure;
    if (abs(uExposure - 1.0) > 0.01 || abs(uContrast - 1.0) > 0.01) {
      col = acesFilm(col * 1.15);
      col = clamp((col - 0.5) * uContrast + 0.5, 0.0, 1.0);
    } else {
      col = clamp(col, 0.0, 1.0);
    }
    // Premultiplied alpha eliminates dark halos on soft splat edges
    fragColor = vec4(col * alpha, alpha);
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

  function createDataTexture(gl, unit, width, height, data) {
    const tex = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, width, height, 0, gl.RGBA, gl.FLOAT, data);
    return tex;
  }

  class SplatViewer {
    constructor(canvas, opts = {}) {
      this.canvas = canvas;
      this.onStats = opts.onStats || null;
      this.onCameraMode = opts.onCameraMode || null;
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

      this.uTexPosOp = gl.getUniformLocation(this.prog, 'uTexPosOp');
      this.uTexCol = gl.getUniformLocation(this.prog, 'uTexCol');
      this.uTexCovA = gl.getUniformLocation(this.prog, 'uTexCovA');
      this.uTexCovB = gl.getUniformLocation(this.prog, 'uTexCovB');
      this.uTexSH1 = gl.getUniformLocation(this.prog, 'uTexSH1');
      this.uHasSH1 = gl.getUniformLocation(this.prog, 'uHasSH1');
      this.uView = gl.getUniformLocation(this.prog, 'uView');
      this.uProj = gl.getUniformLocation(this.prog, 'uProj');
      this.uCamPos = gl.getUniformLocation(this.prog, 'uCamPos');
      this.uViewport = gl.getUniformLocation(this.prog, 'uViewport');
      this.uFocal = gl.getUniformLocation(this.prog, 'uFocal');
      this.uExposure = gl.getUniformLocation(this.prog, 'uExposure');
      this.uContrast = gl.getUniformLocation(this.prog, 'uContrast');

      this.vao = gl.createVertexArray();
      gl.bindVertexArray(this.vao);

      this.cornerBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.cornerBuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

      this.indexBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.indexBuf);
      gl.enableVertexAttribArray(1);
      gl.vertexAttribIPointer(1, 1, gl.UNSIGNED_INT, 0, 0);
      gl.vertexAttribDivisor(1, 1);

      gl.bindVertexArray(null);

      gl.disable(gl.DEPTH_TEST);
      gl.enable(gl.BLEND);
      // Premultiplied alpha blending (eliminates dark fringes)
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.clearColor(0.04, 0.04, 0.05, 1.0);

      this.textures = {};
      this.parsed = null;
      this.scene = null;
      this.roomMeta = null;
      this.maxPoints = opts.maxPoints != null ? opts.maxPoints : 1000000;
      this.fovDeg = 55;
      this.exposure = 1.0;
      this.contrast = 1.0;
      this.motionMode = 'manual';
      this.motionT = 0;

      // Camera mode: 'orbit' | 'walk' | 'dollhouse'
      this.cameraMode = 'orbit';
      this.yaw = 0;
      this.pitch = 0;
      this.radius = 3.0;
      this.target = [0, 0, -3.0];
      this.baseRadius = 3.0;
      this.baseTarget = [0, 0, -3.0];
      this.walkPos = [0, 0, 0];
      this.teleportAnim = null;

      // Worker + fallback sort state
      this.worker = null;
      this.workerBusy = false;
      this.sortSeq = 0;
      this.sortOrder = null;
      this.sortKeys = null;
      this.sortDists = null;
      this.buckets = new Uint32Array(65536);
      this.bucketOff = new Uint32Array(65536);
      this.lastSortDir = [99, 99, 99];
      this.lastSortPos = [99, 99, 99];
      this._initSortWorker();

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
      this.downX = 0;
      this.downY = 0;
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

    _initSortWorker() {
      if (typeof Worker === 'undefined') return;
      try {
        this.worker = new Worker('/splat_sort_worker.js');
        this.worker.onmessage = (e) => {
          this.workerBusy = false;
          const msg = e.data;
          if (!msg || msg.type !== 'sorted' || !this.scene || this.disposed) return;
          const order = new Uint32Array(msg.order);
          if (order.length !== this.scene.count) return;
          this.sortOrder = order;
          const gl = this.gl;
          gl.bindBuffer(gl.ARRAY_BUFFER, this.indexBuf);
          gl.bufferSubData(gl.ARRAY_BUFFER, 0, order);
        };
        this.worker.onerror = () => {
          this.worker = null;
          this.workerBusy = false;
        };
      } catch {
        this.worker = null;
      }
    }

    _bindEvents() {
      this._onDown = (e) => {
        if (!this.scene) return;
        this.dragging = true;
        this.dragPan = e.shiftKey || e.button === 2 || e.button === 1;
        this.downX = e.clientX;
        this.downY = e.clientY;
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
        if (this.cameraMode === 'walk') {
          this.yaw -= dx * 0.0042;
          this.pitch = Math.max(-1.45, Math.min(1.45, this.pitch - dy * 0.0042));
        } else if (this.dragPan) {
          const panScale = this.radius * 0.0014;
          const right = [Math.cos(this.yaw), 0, -Math.sin(this.yaw)];
          this.target[0] -= right[0] * dx * panScale;
          this.target[1] += dy * panScale;
          this.target[2] -= right[2] * dx * panScale;
        } else {
          this.yaw -= dx * 0.0045;
          const maxPitch = this.cameraMode === 'dollhouse' ? 1.48 : 1.15;
          this.pitch = Math.max(-maxPitch, Math.min(maxPitch, this.pitch - dy * 0.0045));
        }
      };
      this._onUp = (e) => {
        const wasDragging = this.dragging;
        this.dragging = false;
        if (wasDragging && this.cameraMode === 'walk' && e && e.button === 0) {
          const moved = Math.hypot(e.clientX - this.downX, e.clientY - this.downY);
          if (moved < 5) {
            this.teleportToClientPoint(e.clientX, e.clientY);
          }
        }
      };
      this._onWheel = (e) => {
        if (!this.scene) return;
        e.preventDefault();
        if (this.cameraMode === 'walk') {
          const fwd = [-Math.sin(this.yaw), 0, -Math.cos(this.yaw)];
          const step = -e.deltaY * 0.003;
          this.walkPos[0] += fwd[0] * step;
          this.walkPos[2] += fwd[2] * step;
        } else {
          const factor = Math.exp(e.deltaY * 0.0012);
          this.radius = Math.max(0.35, Math.min(36, this.radius * factor));
        }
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
          if (d.level === 'critical') this._pausedForPressure = true;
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

    async loadUrl(url, maxPoints = null, meta = null) {
      if (this.disposed) return null;
      this._loadSeq = (this._loadSeq || 0) + 1;
      const seq = this._loadSeq;
      const resp = await fetch(url);
      if (this.disposed || seq !== this._loadSeq) return null;
      if (!resp.ok) throw new Error(`Failed to fetch splat: HTTP ${resp.status}`);
      const buf = await resp.arrayBuffer();
      if (this.disposed || seq !== this._loadSeq) return null;
      const head = new Uint8Array(buf, 0, Math.min(2, buf.byteLength));
      let parsed;
      if (head.length >= 2 && head[0] === 0x1f && head[1] === 0x8b) {
        const raw = await gunzipBuffer(buf);
        if (this.disposed || seq !== this._loadSeq) return null;
        parsed = parseSpzPayload(raw);
      } else {
        parsed = parsePly(buf);
      }
      if (this.disposed || seq !== this._loadSeq) return null;
      if (maxPoints !== null) this.maxPoints = maxPoints;
      this.roomMeta = meta || null;
      this.parsed = parsed;
      this._rebuildScene();
      if (this.roomMeta && this.roomMeta.room_mode === 'walk') {
        this.setCameraMode('walk');
      } else {
        this.resetCamera();
      }
      return { total: this.scene.totalInFile, rendered: this.scene.count, hasSH1: this.scene.hasSH1 };
    }

    setPointBudget(maxPoints) {
      this.maxPoints = maxPoints;
      if (this.parsed) this._rebuildScene();
    }

    setGrading({ exposure, contrast } = {}) {
      if (exposure != null && Number.isFinite(Number(exposure))) this.exposure = Number(exposure);
      if (contrast != null && Number.isFinite(Number(contrast))) this.contrast = Number(contrast);
    }

    setCameraMode(mode) {
      const m = (mode === 'walk' || mode === 'dollhouse') ? mode : 'orbit';
      this.cameraMode = m;
      this.teleportAnim = null;
      if (!this.scene) return;
      const b = this.scene.bounds;
      const span = Math.max(
        1.5,
        b.max[0] - b.min[0],
        b.max[1] - b.min[1],
        b.max[2] - b.min[2]
      );
      if (m === 'walk') {
        this.motionMode = 'manual';
        this.fovDeg = Math.max(65, Math.min(82, this.fovDeg < 62 ? 72 : this.fovDeg));
        if (this.roomMeta && Array.isArray(this.roomMeta.spawn) && this.roomMeta.spawn.length === 3) {
          this.walkPos = [...this.roomMeta.spawn];
        } else {
          const eyeY = Math.min(b.max[1] - 0.2, b.min[1] + Math.max(0.5, (b.max[1] - b.min[1]) * 0.52));
          this.walkPos = [b.center[0], eyeY, b.center[2]];
        }
        this.pitch = 0;
      } else if (m === 'dollhouse') {
        this.motionMode = 'manual';
        this.target = [...b.center];
        this.radius = Math.max(2.5, span * 1.15);
        this.pitch = 0.72;
        this.yaw = 0.65;
      } else {
        this.resetCamera();
      }
      this.lastSortDir = [99, 99, 99];
      if (this.onCameraMode) this.onCameraMode(this.cameraMode);
    }

    teleportToClientPoint(clientX, clientY) {
      if (!this.scene || this.cameraMode !== 'walk') return;
      const rect = this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const nx = ((clientX - rect.left) / rect.width) * 2 - 1;
      const ny = 1 - ((clientY - rect.top) / rect.height) * 2;
      const fovRad = (this.fovDeg * Math.PI) / 180;
      const aspect = rect.width / rect.height;
      const tanHalf = Math.tan(fovRad * 0.5);

      const { eye, target } = this._getCameraPose();
      const fwd = normalize3([target[0] - eye[0], target[1] - eye[1], target[2] - eye[2]]);
      const right = normalize3(cross3(fwd, [0, 1, 0]));
      const up = cross3(right, fwd);
      const rayDir = normalize3([
        fwd[0] + right[0] * nx * tanHalf * aspect + up[0] * ny * tanHalf,
        fwd[1] + right[1] * nx * tanHalf * aspect + up[1] * ny * tanHalf,
        fwd[2] + right[2] * nx * tanHalf * aspect + up[2] * ny * tanHalf
      ]);

      // Find nearest splat cluster along click ray within [0.5m, 12m]
      const pos = this.scene.positions;
      const n = this.scene.count;
      const stride = Math.max(1, (n / 18000) | 0);
      let bestT = Infinity;
      let hit = null;
      for (let i = 0; i < n; i += stride) {
        const px = pos[i * 3] - eye[0];
        const py = pos[i * 3 + 1] - eye[1];
        const pz = pos[i * 3 + 2] - eye[2];
        const t = px * rayDir[0] + py * rayDir[1] + pz * rayDir[2];
        if (t < 0.55 || t > 12.0 || t >= bestT) continue;
        const dx = px - rayDir[0] * t;
        const dy = py - rayDir[1] * t;
        const dz = pz - rayDir[2] * t;
        const perp2 = dx * dx + dy * dy + dz * dz;
        const maxR = 0.04 * t;
        if (perp2 <= maxR * maxR) {
          bestT = t;
          hit = [pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2]];
        }
      }
      if (!hit) return;
      // Stop slightly short of wall/surface and preserve eye height
      const pullBack = Math.max(0.35, bestT - 0.55);
      const dest = [
        eye[0] + rayDir[0] * pullBack,
        this.walkPos[1],
        eye[2] + rayDir[2] * pullBack
      ];
      this.teleportAnim = {
        start: performance.now(),
        dur: 420,
        from: [...this.walkPos],
        to: dest
      };
    }

    _deleteTextures() {
      const gl = this.gl;
      for (const k of Object.keys(this.textures)) {
        if (this.textures[k]) gl.deleteTexture(this.textures[k]);
      }
      this.textures = {};
    }

    _rebuildScene() {
      const gl = this.gl;
      this._deleteTextures();
      this.scene = buildSceneData(this.parsed, this.maxPoints);
      const n = this.scene.count;

      this.textures.posOp = createDataTexture(gl, 0, TEX_W, this.scene.texH, this.scene.texPosOp);
      this.textures.col = createDataTexture(gl, 1, TEX_W, this.scene.texH, this.scene.texCol);
      this.textures.covA = createDataTexture(gl, 2, TEX_W, this.scene.texH, this.scene.texCovA);
      this.textures.covB = createDataTexture(gl, 3, TEX_W, this.scene.texH, this.scene.texCovB);
      const dummySH = this.scene.hasSH1 ? this.scene.texSH1 : new Float32Array(TEX_W * 4);
      this.textures.sh1 = createDataTexture(gl, 4, TEX_W, this.scene.hasSH1 ? this.scene.sh1H : 1, dummySH);

      // Free temporary JS texture arrays now that they live in GPU memory
      this.scene.texPosOp = null;
      this.scene.texCol = null;
      this.scene.texCovA = null;
      this.scene.texCovB = null;
      this.scene.texSH1 = null;

      this.sortOrder = new Uint32Array(n);
      for (let i = 0; i < n; i++) this.sortOrder[i] = i;
      this.sortKeys = new Uint16Array(n);
      this.sortDists = new Float32Array(n);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.indexBuf);
      gl.bufferData(gl.ARRAY_BUFFER, this.sortOrder, gl.DYNAMIC_DRAW);

      if (this.worker) {
        const posCopy = new Float32Array(this.scene.positions);
        this.worker.postMessage({ type: 'init', count: n, positions: posCopy.buffer }, [posCopy.buffer]);
      }

      this.baseRadius = this.scene.medianDepth;
      this.baseTarget = [0, 0, -this.scene.medianDepth];
      this.lastSortDir = [99, 99, 99];
      this._sortSync(this._getEye());
      if (this.onStats) {
        this.onStats({ rendered: n, total: this.scene.totalInFile, fps: this.currentFps, hasSH1: this.scene.hasSH1 });
      }
    }

    resetCamera() {
      this.teleportAnim = null;
      if (this.cameraMode === 'walk') {
        this.setCameraMode('walk');
        return;
      }
      if (this.cameraMode === 'dollhouse') {
        this.setCameraMode('dollhouse');
        return;
      }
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
      this.fovDeg = Math.max(30, Math.min(95, Number(deg) || 55));
    }

    _getCameraPose(overridePose = null) {
      if (this.cameraMode === 'walk' && !overridePose) {
        const cp = Math.cos(this.pitch);
        const dir = [-Math.sin(this.yaw) * cp, Math.sin(this.pitch), -Math.cos(this.yaw) * cp];
        const eye = this.walkPos;
        return {
          eye: [eye[0], eye[1], eye[2]],
          target: [eye[0] + dir[0], eye[1] + dir[1], eye[2] + dir[2]]
        };
      }
      let yaw = this.yaw;
      let pitch = this.pitch;
      let radius = this.radius;
      if (overridePose) {
        yaw = overridePose.yaw;
        pitch = overridePose.pitch;
        radius = overridePose.radius;
      } else if (this._reducedMotion) {
        // Respect prefers-reduced-motion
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

    _sortSync(eye, targetOverride = null) {
      if (!this.scene) return;
      const tgt = targetOverride || (this.cameraMode === 'walk' ? this._getCameraPose().target : this.target);
      const dx = tgt[0] - eye[0];
      const dy = tgt[1] - eye[1];
      const dz = tgt[2] - eye[2];
      const dLen = Math.hypot(dx, dy, dz) || 1;
      const vx = dx / dLen, vy = dy / dLen, vz = dz / dLen;
      this.lastSortDir = [vx, vy, vz];
      this.lastSortPos = [eye[0], eye[1], eye[2]];

      const { count, positions } = this.scene;
      const ex = eye[0], ey = eye[1], ez = eye[2];
      let minD = Infinity, maxD = -Infinity;
      const dists = this.sortDists;
      for (let i = 0; i < count; i++) {
        const i3 = i * 3;
        const d = (positions[i3] - ex) * vx + (positions[i3 + 1] - ey) * vy + (positions[i3 + 2] - ez) * vz;
        dists[i] = d;
        if (d < minD) minD = d;
        if (d > maxD) maxD = d;
      }
      const span = Math.max(1e-4, maxD - minD);
      const invSpan = 65535.0 / span;
      const buckets = this.buckets;
      buckets.fill(0);
      for (let i = 0; i < count; i++) {
        const b = Math.max(0, Math.min(65535, ((maxD - dists[i]) * invSpan) | 0));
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
        order[this.bucketOff[this.sortKeys[i]]++] = i;
      }
      const gl = this.gl;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.indexBuf);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, order);
    }

    _requestSort(eye, target) {
      if (!this.scene) return;
      const dx = target[0] - eye[0];
      const dy = target[1] - eye[1];
      const dz = target[2] - eye[2];
      const dLen = Math.hypot(dx, dy, dz) || 1;
      const vx = dx / dLen, vy = dy / dLen, vz = dz / dLen;

      const dotMoved = vx * this.lastSortDir[0] + vy * this.lastSortDir[1] + vz * this.lastSortDir[2];
      const posMoved = Math.hypot(eye[0] - this.lastSortPos[0], eye[1] - this.lastSortPos[1], eye[2] - this.lastSortPos[2]);
      if (dotMoved > 0.9993 && posMoved < 0.03) return;

      if (this.worker) {
        if (this.workerBusy) return;
        this.workerBusy = true;
        this.lastSortDir = [vx, vy, vz];
        this.lastSortPos = [eye[0], eye[1], eye[2]];
        this.sortSeq += 1;
        this.worker.postMessage({
          type: 'sort',
          seq: this.sortSeq,
          ex: eye[0], ey: eye[1], ez: eye[2],
          vx, vy, vz
        });
      } else {
        this._sortSync(eye, target);
      }
    }

    _stepKeys(dt) {
      if (this.teleportAnim) {
        const u = Math.min(1, (performance.now() - this.teleportAnim.start) / this.teleportAnim.dur);
        const ease = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
        this.walkPos[0] = this.teleportAnim.from[0] + (this.teleportAnim.to[0] - this.teleportAnim.from[0]) * ease;
        this.walkPos[1] = this.teleportAnim.from[1] + (this.teleportAnim.to[1] - this.teleportAnim.from[1]) * ease;
        this.walkPos[2] = this.teleportAnim.from[2] + (this.teleportAnim.to[2] - this.teleportAnim.from[2]) * ease;
        if (u >= 1) this.teleportAnim = null;
      }
      if (!this.scene || !this.keys.size) return;
      const spd = (this.cameraMode === 'walk' ? 2.2 : this.baseRadius * 0.65) * dt;
      const fwd = [-Math.sin(this.yaw), 0, -Math.cos(this.yaw)];
      const right = [Math.cos(this.yaw), 0, -Math.sin(this.yaw)];
      const dest = this.cameraMode === 'walk' ? this.walkPos : this.target;
      if (this.keys.has('w') || this.keys.has('arrowup')) {
        dest[0] += fwd[0] * spd; dest[2] += fwd[2] * spd;
      }
      if (this.keys.has('s') || this.keys.has('arrowdown')) {
        dest[0] -= fwd[0] * spd; dest[2] -= fwd[2] * spd;
      }
      if (this.keys.has('a') || this.keys.has('arrowleft')) {
        dest[0] -= right[0] * spd; dest[2] -= right[2] * spd;
      }
      if (this.keys.has('d') || this.keys.has('arrowright')) {
        dest[0] += right[0] * spd; dest[2] += right[2] * spd;
      }
      if (this.cameraMode === 'walk') {
        if (this.keys.has('e')) dest[1] += spd * 0.6;
        if (this.keys.has('q')) dest[1] -= spd * 0.6;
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

    renderOnce(overridePose = null, forceSyncSort = false) {
      const gl = this.gl;
      gl.clear(gl.COLOR_BUFFER_BIT);
      if (!this.scene || this.scene.count === 0) return;

      const w = this.canvas.width;
      const h = this.canvas.height;
      const fovRad = (this.fovDeg * Math.PI) / 180;
      const fy = (h * 0.5) / Math.tan(fovRad * 0.5);
      const fx = fy;

      const { eye, target } = this._getCameraPose(overridePose);
      if (forceSyncSort) this._sortSync(eye, target);
      else this._requestSort(eye, target);

      const view = mat4LookAt(eye, target, [0, 1, 0]);
      const proj = mat4Perspective(fovRad, w / Math.max(1, h), 0.05, 120.0);

      gl.useProgram(this.prog);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.textures.posOp);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.textures.col);
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, this.textures.covA);
      gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, this.textures.covB);
      gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, this.textures.sh1);

      gl.uniform1i(this.uTexPosOp, 0);
      gl.uniform1i(this.uTexCol, 1);
      gl.uniform1i(this.uTexCovA, 2);
      gl.uniform1i(this.uTexCovB, 3);
      gl.uniform1i(this.uTexSH1, 4);
      gl.uniform1i(this.uHasSH1, this.scene.hasSH1 ? 1 : 0);

      gl.uniformMatrix4fv(this.uView, false, view);
      gl.uniformMatrix4fv(this.uProj, false, proj);
      gl.uniform3f(this.uCamPos, eye[0], eye[1], eye[2]);
      gl.uniform2f(this.uViewport, w, h);
      gl.uniform2f(this.uFocal, fx, fy);
      gl.uniform1f(this.uExposure, this.exposure);
      gl.uniform1f(this.uContrast, this.contrast);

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
        if (this._visible && !this._pausedForPressure && this.scene) {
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
              this.onStats({ rendered: this.scene.count, total: this.scene.totalInFile, fps: this.currentFps, hasSH1: this.scene.hasSH1 });
            }
          }
        }
        this.rafId = requestAnimationFrame(tick);
      };
      this.rafId = requestAnimationFrame(tick);
    }

    autoFitCamera() {
      if (!this.scene || !this.scene.bounds) return;
      this.target = [...this.scene.bounds.center];
      this.lastSortDir = [99, 99, 99];
    }

    capturePngBlob() {
      this.renderOnce(null, true);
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
      this.renderOnce(null, true);
      return new Promise((resolve) => {
        this.canvas.toBlob((blob) => {
          this.canvas.width = prevW;
          this.canvas.height = prevH;
          gl.viewport(0, 0, prevW, prevH);
          this.renderOnce(null, true);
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
        this.renderOnce(pose, true);
        frames.push(this.canvas.toDataURL('image/jpeg', 0.88));
      }
      this.renderOnce(null, true);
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
        this.renderOnce(pose, true);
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
      this.renderOnce(null, true);
      return frames;
    }

    destroy() {
      this.disposed = true;
      if (this.rafId) cancelAnimationFrame(this.rafId);
      if (this.worker) {
        this.worker.terminate();
        this.worker = null;
      }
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
        this._deleteTextures();
        if (this.cornerBuf) gl.deleteBuffer(this.cornerBuf);
        if (this.indexBuf) gl.deleteBuffer(this.indexBuf);
        if (this.vao) gl.deleteVertexArray(this.vao);
        if (this.prog) gl.deleteProgram(this.prog);
      }
      this.sortOrder = null;
      this.sortKeys = null;
      this.sortDists = null;
      this.scene = null;
      this.parsed = null;
    }
  }

  window.SplatViewer = SplatViewer;
})();
