/* AI Media Studio — Dedicated Web Worker for 16-bit Back-to-Front Splat Depth Sorting */
'use strict';

let positions = null;
let count = 0;
let dists = null;
let keys = null;
const buckets = new Uint32Array(65536);
const bucketOff = new Uint32Array(65536);

self.onmessage = (e) => {
  const msg = e.data;
  if (!msg) return;
  if (msg.type === 'init') {
    positions = new Float32Array(msg.positions);
    count = msg.count | 0;
    dists = new Float32Array(count);
    keys = new Uint16Array(count);
    return;
  }
  if (msg.type === 'sort') {
    if (!positions || count <= 0) return;
    const ex = msg.ex, ey = msg.ey, ez = msg.ez;
    const vx = msg.vx, vy = msg.vy, vz = msg.vz;
    const order = msg.order ? new Uint32Array(msg.order) : new Uint32Array(count);

    let minD = Infinity;
    let maxD = -Infinity;
    for (let i = 0; i < count; i++) {
      const i3 = i * 3;
      const d = (positions[i3] - ex) * vx + (positions[i3 + 1] - ey) * vy + (positions[i3 + 2] - ez) * vz;
      dists[i] = d;
      if (d < minD) minD = d;
      if (d > maxD) maxD = d;
    }

    const span = Math.max(1e-4, maxD - minD);
    const invSpan = 65535.0 / span;
    buckets.fill(0);
    for (let i = 0; i < count; i++) {
      // Back-to-front: farthest gets lowest bucket index
      const b = Math.max(0, Math.min(65535, ((maxD - dists[i]) * invSpan) | 0));
      keys[i] = b;
      buckets[b]++;
    }
    let sum = 0;
    for (let b = 0; b < 65536; b++) {
      bucketOff[b] = sum;
      sum += buckets[b];
    }
    for (let i = 0; i < count; i++) {
      order[bucketOff[keys[i]]++] = i;
    }

    self.postMessage({ type: 'sorted', seq: msg.seq, order: order.buffer }, [order.buffer]);
  }
};
