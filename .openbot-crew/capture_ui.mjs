#!/usr/bin/env node
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";

const [url, desktopOut, narrowOut] = process.argv.slice(2);
if (!url || !desktopOut || !narrowOut) {
  console.error("Usage: capture_ui.mjs <url> <desktop_out_png> <narrow_out_png>");
  process.exit(2);
}

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const PORT = 9222 + Math.floor(Math.random() * 500);
const USER_DATA = fs.mkdtempSync(path.join(os.tmpdir(), "openbot-cdp-"));

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitForJson(endpoint, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(endpoint);
      if (res.ok) return await res.json();
    } catch {}
    await sleep(150);
  }
  throw new Error(`Timed out waiting for ${endpoint}`);
}

class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.listeners = new Map();
    this.ready = new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve, { once: true });
      this.ws.addEventListener("error", reject, { once: true });
    });
    this.ws.addEventListener("message", (evt) => {
      const msg = JSON.parse(String(evt.data));
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(JSON.stringify(msg.error)));
        else resolve(msg.result);
      } else if (msg.method && this.listeners.has(msg.method)) {
        for (const fn of this.listeners.get(msg.method)) fn(msg.params);
      }
    });
  }
  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  close() {
    try { this.ws.close(); } catch {}
  }
}

async function main() {
  fs.mkdirSync(path.dirname(desktopOut), { recursive: true });
  fs.mkdirSync(path.dirname(narrowOut), { recursive: true });

  const chrome = spawn(
    CHROME,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--no-default-browser-check",
      `--user-data-dir=${USER_DATA}`,
      `--remote-debugging-port=${PORT}`,
      "about:blank",
    ],
    { stdio: "ignore" }
  );

  let cdp;
  try {
    const targets = await waitForJson(`http://127.0.0.1:${PORT}/json/list`);
    const pageTarget = targets.find((t) => t.type === "page") || targets[0];
    if (!pageTarget?.webSocketDebuggerUrl) {
      throw new Error("No page target exposed by headless Chrome");
    }

    cdp = new CDP(pageTarget.webSocketDebuggerUrl);
    await cdp.ready;

    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    await cdp.send("Network.enable");
    await cdp.send("Log.enable");

    const consoleErrors = [];
    const pageErrors = [];
    let mainStatus = null;
    const origin = new URL(url).origin;

    cdp.on("Runtime.consoleAPICalled", (p) => {
      if (p.type === "error") {
        const text = (p.args || []).map((a) => a.value ?? a.description ?? "").join(" ");
        consoleErrors.push(text);
      }
    });
    cdp.on("Runtime.exceptionThrown", (p) => {
      pageErrors.push(p.exceptionDetails?.exception?.description || p.exceptionDetails?.text || "unknown exception");
    });
    cdp.on("Log.entryAdded", (p) => {
      if (p.entry?.level === "error") {
        consoleErrors.push(`[log] ${p.entry.text} ${p.entry.url || ""}`.trim());
      }
    });
    cdp.on("Network.responseReceived", (p) => {
      if (p.type === "Document" && (p.response.url === url || p.response.url === `${origin}/`)) {
        mainStatus = p.response.status;
      }
    });

    async function captureViewport(width, height, outPath, navigate) {
      await cdp.send("Emulation.setDeviceMetricsOverride", {
        width,
        height,
        deviceScaleFactor: 1,
        mobile: false,
      });
      if (navigate) {
        const loaded = new Promise((resolve) => {
          const handler = () => resolve();
          cdp.on("Page.loadEventFired", handler);
        });
        await cdp.send("Page.navigate", { url });
        await Promise.race([loaded, sleep(15000)]);
        await sleep(1200);
      } else {
        await sleep(800);
      }

      const metrics = await cdp.send("Runtime.evaluate", {
        expression: `(() => {
          const actions = document.querySelector('.smp-top-actions');
          // Pick the first VISIBLE topbar: the Studio <header class="topbar">
          // precedes .smp-topbar in DOM order and is hidden in Simple mode,
          // so a plain querySelector would measure height 0 (Cycle 001 follow-up).
          const topbar = [...document.querySelectorAll('.smp-topbar, header, .topbar')]
            .find((el) => el.getBoundingClientRect().height > 0);
          const overlaps = [];
          const a = actions ? actions.getBoundingClientRect() : null;
          if (a && a.width > 0 && a.height > 0) {
            for (const el of document.querySelectorAll('.smp-brand > *')) {
              const b = el.getBoundingClientRect();
              if (b.width <= 0 || b.height <= 0) continue;
              const hit = !(b.right <= a.left + 0.5 || a.right <= b.left + 0.5 ||
                            b.bottom <= a.top + 0.5 || a.bottom <= b.top + 0.5);
              if (hit) overlaps.push(el.id || el.className || el.tagName);
            }
          } else if (topbar && topbar.tagName === 'HEADER' && topbar.classList.contains('topbar')) {
            // Studio mode: check pairwise overlap among visible direct groups
            // (.brand, .top-nav, .top-right) within the <header class="topbar">.
            const groups = ['.brand', '.top-nav', '.top-right'];
            for (let i = 0; i < groups.length; i++) {
              for (let j = i + 1; j < groups.length; j++) {
                const el1 = topbar.querySelector(groups[i]);
                const el2 = topbar.querySelector(groups[j]);
                if (!el1 || !el2) continue;
                const b1 = el1.getBoundingClientRect();
                const b2 = el2.getBoundingClientRect();
                if (b1.width <= 0 || b1.height <= 0 || b2.width <= 0 || b2.height <= 0) continue;
                const hit = !(b1.right <= b2.left + 0.5 || b2.right <= b1.left + 0.5 ||
                              b1.bottom <= b2.top + 0.5 || b2.bottom <= b1.top + 0.5);
                if (hit) overlaps.push(groups[i] + ' vs ' + groups[j]);
              }
            }
          }
          return {
            scrollWidth: document.documentElement.scrollWidth,
            innerWidth: window.innerWidth,
            scrollHeight: document.documentElement.scrollHeight,
            title: document.title,
            headerHeight: topbar?.getBoundingClientRect().height || 0,
            topbarOverlaps: overlaps
          };
        })()`,
        returnByValue: true,
      });
      const info = metrics.result?.value || {};
      const shot = await cdp.send("Page.captureScreenshot", {
        format: "png",
        fromSurface: true,
      });
      const buf = Buffer.from(shot.data, "base64");
      fs.writeFileSync(outPath, buf);
      return {
        outPath,
        bytes: buf.length,
        width,
        height,
        scrollWidth: info.scrollWidth,
        innerWidth: info.innerWidth,
        overflow: info.scrollWidth > info.innerWidth + 1,
        title: info.title,
        headerHeight: info.headerHeight,
        topbarOverlaps: info.topbarOverlaps || [],
      };
    }

    const desktop = await captureViewport(1440, 900, desktopOut, true);
    const narrow = await captureViewport(880, 900, narrowOut, false);

    const hasOverlaps = desktop.topbarOverlaps.length > 0 || narrow.topbarOverlaps.length > 0;
    const summary = {
      url,
      httpStatus: mainStatus,
      consoleErrors,
      pageErrors,
      desktop,
      narrow,
      ok:
        mainStatus === 200 &&
        consoleErrors.length === 0 &&
        pageErrors.length === 0 &&
        !desktop.overflow &&
        !narrow.overflow &&
        desktop.headerHeight > 0 &&
        narrow.headerHeight > 0 &&
        !hasOverlaps,
    };
    console.log(JSON.stringify(summary, null, 2));
    if (!summary.ok) process.exitCode = 1;
  } finally {
    if (cdp) cdp.close();
    chrome.kill("SIGTERM");
    await sleep(300);
    try { fs.rmSync(USER_DATA, { recursive: true, force: true }); } catch {}
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
