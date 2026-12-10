// BC64 web console: main thread (#279).
//
// Creates the module worker (worker.js hosts Pyodide and the emulator), shows loading progress,
// hands over to an 80 x 25 xterm terminal, forwards keys and paste as UTF-8 bytes (no local
// echo: bcOS echoes), writes the printer bytes unchanged, and drives the toolbar and status line.
// There are no timers or polling loops on this thread: everything is driven by worker messages
// and DOM events (one-shot timeouts only clear a notice).

"use strict";

const COLS = 80;
const ROWS = 25;
const SCROLLBACK = 1000;
const FONT_FAMILY = '"Cascadia Mono", "DejaVu Sans Mono", Menlo, Consolas, "Liberation Mono", monospace';
const FONT_MIN = 3;
const FONT_MAX = 28;
const NOTICE_MS = 6000;

const $ = (id) => document.getElementById(id);
const els = {
  version: $("version"),
  reset: $("reset"),
  pause: $("pause"),
  status: $("status"),
  ips: $("ips"),
  notice: $("notice"),
  frame: $("terminal-frame"),
  terminal: $("terminal"),
  overlay: $("overlay"),
  overlayText: $("overlay-text"),
  overlayDetail: $("overlay-detail"),
  overlayActions: $("overlay-actions"),
  retry: $("retry"),
  screen: document.querySelector(".screen"),
  helpButton: $("help-button"),
  helpPanel: $("help-panel"),
};
const DRIVES = ["A", "B"];
const driveEls = {};
for (const drive of DRIVES) {
  const root = $("drive-" + drive);
  driveEls[drive] = {
    root,
    name: root.querySelector('[data-role="name"]'),
    changed: root.querySelector('[data-role="changed"]'),
    download: root.querySelector('[data-role="download"]'),
    swap: root.querySelector('[data-role="swap"]'),
    eject: root.querySelector('[data-role="eject"]'),
    picker: root.querySelector('[data-role="picker"]'),
  };
}
const NOT_AT_PROMPT = "Swap or eject only at the A>, B> or > prompt (not while a program runs or the machine is paused)";

const encoder = new TextEncoder();
let term = null;
let worker = null;
let ready = false;       // the worker posted "ready" (machine powered on)
let lastState = null;    // last "state" message
let runErrorPanel = null;
let noticeTimer = 0;
let fontSize = 14;
let haltedPc = null;      // PC reported by the last "halted" message

// ---------------------------------------------------------------- worker

function send(message, transfer) {
  if (worker) worker.postMessage(message, transfer || []);
}

function sendKeys(text) {
  if (!text) return;
  const data = encoder.encode(text);
  send({ type: "keys", data }, [data.buffer]);
}

function startWorker() {
  worker = new Worker("worker.js", { type: "module" });
  worker.onmessage = (event) => handle(event.data || {});
  worker.onerror = (event) => {
    if (event.preventDefault) event.preventDefault();
    // a worker that failed to start is dead: Retry must create a replacement
    if (worker) worker.terminate();
    worker = null;
    showLoadError("the emulator worker failed to start: " + (event.message || "unknown error"), "");
  };
}

const handlers = {
  progress: (m) => showLoading(m.text),
  ready: onReady,
  out: (m) => { if (term) term.write(m.data); },
  state: onState,
  stats: (m) => { els.ips.textContent = formatRate(m.ips); },
  halted: (m) => {
    if (term) term.write("\r\n[machine halted — press Reset]\r\n");
    haltedPc = m.pc;
    if (els.status.dataset.state === "halted") showHalted();
  },
  error: onError,
  notice: (m) => showNotice(m.text),
  file: onFile,
};

function handle(message) {
  const fn = handlers[message.type];
  if (fn) fn(message);
}

// ---------------------------------------------------------------- loading / errors

function showLoading(text) {
  els.overlay.hidden = false;
  els.frame.classList.add("overlaid");
  els.overlay.classList.remove("failed");
  els.overlayText.textContent = text || "Loading…";
  els.overlayDetail.hidden = true;
  els.overlayActions.hidden = true;
  setStatus("loading", "Loading…");
}

function showLoadError(message, detail, reloadOnRetry) {
  ready = false;
  els.overlay.hidden = false;
  els.frame.classList.add("overlaid");
  els.overlay.classList.add("failed");
  els.overlayText.textContent = "Cannot start the console: " + message;
  els.overlayDetail.textContent = detail && detail !== message ? detail : "";
  els.overlayDetail.hidden = !els.overlayDetail.textContent;
  els.overlayActions.hidden = false;
  els.retry.dataset.reload = reloadOnRetry ? "1" : "";
  setStatus("error", "Load failed");
  updateButtons();
}

function onError(message) {
  if (message.phase === "load") {
    showLoadError(message.message, message.detail);
    return;
  }
  showRunError(message.message, message.detail);
}

function clearRunError() {
  if (runErrorPanel) {
    runErrorPanel.remove();
    runErrorPanel = null;
  }
}

function showRunError(message, detail) {
  clearRunError();
  runErrorPanel = document.createElement("div");
  runErrorPanel.className = "run-error";
  runErrorPanel.setAttribute("role", "alert");
  const head = document.createElement("strong");
  head.textContent = "The emulator stopped with an error: " + message + " Press Reset to start again.";
  const pre = document.createElement("pre");
  pre.textContent = detail || "";
  runErrorPanel.append(head, pre);
  els.screen.append(runErrorPanel);
}

els.retry.addEventListener("click", () => {
  if (els.retry.dataset.reload) {
    location.reload();
    return;
  }
  showLoading("Loading…");
  // always a fresh worker: a failed module fetch can stay cached in the old worker's module map
  if (worker) worker.terminate();
  worker = null;
  startWorker();
});

// ---------------------------------------------------------------- state / status

function hex(value) {
  return Number(value).toString(16).toUpperCase().padStart(4, "0");
}

function formatRate(ips) {
  if (!ips) return "";
  if (ips >= 1e6) return (ips / 1e6).toFixed(2) + " M instr/s";
  return Math.round(ips / 1000) + " k instr/s";
}

function setStatus(state, text) {
  els.status.dataset.state = state;
  els.status.textContent = text;
  els.status.removeAttribute("title");
  if (state !== "running") els.ips.textContent = "";
}

function showHalted() {
  setStatus("halted", haltedPc === null ? "Halted" : "Halted at PC " + hex(haltedPc));
}

function onReady(message) {
  ready = true;
  els.overlay.hidden = true;
  els.frame.classList.remove("overlaid");
  const commit = message.commit ? message.commit.slice(0, 7) : "";
  els.version.textContent = ["ROM " + message.rom, commit].filter(Boolean).join(" · ");
  if (message.buildDate) els.version.title = "built " + message.buildDate;
  term.focus();
  updateButtons();
}

function onState(message) {
  lastState = message;
  if (message.status !== "error") clearRunError();
  if (message.status !== "halted") haltedPc = null;
  switch (message.status) {
    case "running": setStatus("running", "Running"); break;
    case "wait":
      setStatus("wait", message.prompt === "shell" ? "At shell prompt"
        : message.prompt === "monitor" ? "At monitor prompt" : "Waiting for input");
      break;
    case "paused": setStatus("paused", "Paused"); break;
    case "halted": showHalted(); break;
    case "error": setStatus("error", "Error"); break;
    default: setStatus("loading", "Loading…");
  }
  updateButtons();
}

function updateButtons() {
  const status = lastState ? lastState.status : "loading";
  els.reset.disabled = !ready;
  const pausable = ready && (status === "running" || status === "wait" || status === "paused");
  els.pause.disabled = !pausable;
  els.pause.textContent = status === "paused" ? "Resume" : "Pause";
  updateDrives();
}

// ---------------------------------------------------------------- drives

function mediaAllowed() {
  return ready && lastState && lastState.status === "wait"
    && (lastState.prompt === "shell" || lastState.prompt === "monitor");
}

function updateDrives() {
  const allowed = mediaAllowed();
  const drives = (lastState && lastState.drives) || {};
  const changed = new Set((lastState && lastState.changed) || []);
  for (const drive of DRIVES) {
    const d = driveEls[drive];
    const name = drives[drive] || "";
    d.name.textContent = name || "(empty)";
    d.changed.hidden = !(name && changed.has(name));
    d.download.disabled = !(ready && name);
    d.download.title = name ? "Save " + name + " to your computer" : "The drive is empty";
    d.swap.disabled = !allowed;
    d.eject.disabled = !allowed || !name;
    d.swap.title = allowed ? "Insert another disc in drive " + drive : NOT_AT_PROMPT;
    d.eject.title = allowed ? (name ? "Take the disc out of drive " + drive : "The drive is empty") : NOT_AT_PROMPT;
    if (!allowed) d.picker.hidden = true;
    else if (!d.picker.hidden) buildPicker(drive);
  }
}

function buildPicker(drive) {
  const d = driveEls[drive];
  const other = (lastState.drives || {})[drive === "A" ? "B" : "A"] || "";
  d.picker.textContent = "";
  for (const name of lastState.discs || []) {
    if (name === other) continue;
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = name;
    b.addEventListener("click", () => {
      d.picker.hidden = true;
      send({ type: "swap", drive, disc: name });
    });
    d.picker.append(b);
  }
  const blank = document.createElement("button");
  blank.type = "button";
  blank.textContent = "Blank (new, needs format)";
  blank.addEventListener("click", () => {
    d.picker.hidden = true;
    send({ type: "swap", drive, blank: true });
  });
  d.picker.append(blank);
}

for (const drive of DRIVES) {
  const d = driveEls[drive];
  d.swap.addEventListener("click", () => {
    if (!mediaAllowed()) return;
    d.picker.hidden = !d.picker.hidden;
    if (!d.picker.hidden) buildPicker(drive);
  });
  d.eject.addEventListener("click", () => send({ type: "eject", drive }));
  d.download.addEventListener("click", () => send({ type: "download", drive }));
}

function onFile(message) {
  const blob = new Blob([message.data], { type: "application/octet-stream" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = message.name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// Leaving the page asks for confirmation while any session disc is changed.
window.addEventListener("beforeunload", (event) => {
  if (lastState && lastState.changed && lastState.changed.length) {
    event.preventDefault();
    event.returnValue = "";
  }
});

// ---------------------------------------------------------------- help and chips

els.helpButton.addEventListener("click", () => {
  els.helpPanel.hidden = !els.helpPanel.hidden;
  els.helpButton.setAttribute("aria-expanded", String(!els.helpPanel.hidden));
});
els.helpButton.setAttribute("aria-expanded", "false");

for (const chip of document.querySelectorAll(".chip")) {
  chip.addEventListener("click", () => {
    sendKeys(chip.dataset.cmd + "\r");
    if (term) term.focus();
  });
}

function showNotice(text) {
  els.notice.textContent = text;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { els.notice.textContent = ""; }, NOTICE_MS);
}

els.reset.addEventListener("click", () => {
  clearRunError();
  if (term) term.write("\r\n[reset]\r\n");
  send({ type: "reset" });
  term.focus();
});

els.pause.addEventListener("click", () => {
  send({ type: lastState && lastState.status === "paused" ? "resume" : "pause" });
  term.focus();
});

// ---------------------------------------------------------------- terminal

function createTerminal() {
  term = new Terminal({
    cols: COLS,
    rows: ROWS,
    scrollback: SCROLLBACK,
    cursorBlink: false,
    cursorStyle: "block",
    convertEol: false,
    fontFamily: FONT_FAMILY,
    fontSize,
    theme: {
      background: "#000000",
      foreground: "#6dff8b",
      cursor: "#6dff8b",
      cursorAccent: "#000000",
      selectionBackground: "#2f6b3f",
    },
  });
  term.open(els.terminal);
  // onData gives typed keys and a paste as one string; the key map lives in WebMachine.type_keys.
  term.onData(sendKeys);
  els.frame.addEventListener("click", () => term.focus());
  new ResizeObserver(fitFont).observe(els.frame);
  fitFont();
}

// Scale the font so 80 columns fill the frame width; the grid never reflows.
function fitFont() {
  if (!term) return;
  const cs = getComputedStyle(els.frame);
  const available = els.frame.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  if (available <= 0) return;
  for (let attempt = 0; attempt < 3; attempt++) {
    const screen = els.terminal.querySelector(".xterm-screen");
    const width = screen ? screen.getBoundingClientRect().width : 0;
    if (!width) return;
    const next = Math.min(FONT_MAX, Math.max(FONT_MIN, Math.floor(fontSize * available / width * 2) / 2));
    if (Math.abs(next - fontSize) < 0.5) return;
    fontSize = next;
    term.options.fontSize = fontSize;
  }
}

// ---------------------------------------------------------------- start

const xtermCss = document.querySelector('link[data-xterm-css]');
if (typeof Terminal !== "function") {
  // the terminal library itself failed to load: only a full page reload helps
  showLoadError("the terminal library could not be loaded from the CDN.", "", true);
} else if (window.__xtermCssFailed) {
  showLoadError("the terminal styles could not be loaded from the CDN.", "", true);
} else {
  createTerminal();
  showLoading("Loading…");
  startWorker();
  // a stylesheet that fails late must not leave a silently broken terminal
  if (xtermCss) xtermCss.addEventListener("error", () => {
    if (worker) worker.terminate();
    worker = null;
    showLoadError("the terminal styles could not be loaded from the CDN.", "", true);
  });
}
