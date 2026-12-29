// BC64 web console: main thread (#279).
//
// Creates the module worker (worker.js hosts Pyodide and the emulator), shows loading progress,
// hands over to an 80 x 25 xterm terminal, forwards keys and paste as UTF-8 bytes (no local
// echo: bcOS echoes), writes the printer bytes unchanged, and drives the toolbar and status line.
// There are no timers or polling loops on this thread: everything is driven by worker messages
// and DOM events (one-shot timeouts only clear a notice).

"use strict";

const COLS = 80;
const MIN_ROWS = 8;
const SCROLLBACK = 1000;
const FONT_FAMILY = '"IBM Plex Mono", "Cascadia Mono", "DejaVu Sans Mono", Menlo, Consolas, "Liberation Mono", monospace';
const FONT_MIN = 8.5;   // 80 columns fit the 432 px minimum page width
const FONT_MAX = 28;
const NOTICE_MS = 6000;
const FONT_FACE = '"IBM Plex Mono"';
const SMOOTH_MAX_LINES = 2; // more line feeds than this in one frame is bulk output: the paper jumps
const SCROLL_MS = 80;       // paper-scroll ease

const $ = (id) => document.getElementById(id);
const els = {
  version: $("version"),
  reset: $("reset"),
  pause: $("pause"),
  status: $("status"),
  ips: $("ips"),
  notice: $("notice"),
  frame: $("terminal-frame"),
  chips: $("chips-slot"),
  terminal: $("terminal"),
  overlay: $("overlay"),
  overlayText: $("overlay-text"),
  overlayDetail: $("overlay-detail"),
  overlayActions: $("overlay-actions"),
  retry: $("retry"),
  screen: document.querySelector(".screen"),
  helpButton: $("help-button"),
  helpPanel: $("help-panel"),
  upload: $("upload-input"),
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
let fontSettling = false;  // a font change was made and not measured yet
let fitAvailable = 0;     // frame content width the font was last fitted to
let fontTooBig = Infinity; // smallest font size that overflowed that width
let scrollPending = false;  // rows below the cursor are being scrolled up before a shrink
let scrollbackCapacity = 0; // rows + scrollback never decreases: no printed line is trimmed on a resize
let haltedPc = null;      // PC reported by the last "halted" message

// ---------------------------------------------------------------- tool windows

const toolButtons = [];
const openTools = new Map();

function registerTool(view, tool) {
  const button = $(view + "-button");
  const panel = $(button.getAttribute("aria-controls"));
  toolButtons.push(button);
  button.addEventListener("click", () => {
    const state = lastState || { status: "loading" };
    if (panel.hidden) {
      panel.hidden = false;
      openTools.set(view, tool);
      tool.open(state);
    } else {
      openTools.delete(view);
      tool.close(state);
      panel.hidden = true;
    }
    button.setAttribute("aria-expanded", String(!panel.hidden));
  });
}

registerTool("cpu", createCpuWindow());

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
  // output is written at once; the print head and paper scroll only follow it (never hold it back)
  out: (m) => { if (term) term.write(m.data); },
  state: onState,
  snapshot: (m) => openTools.get(m.view)?.snapshot(m.data),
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
  for (const button of toolButtons) button.disabled = true;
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
  for (const button of toolButtons) button.disabled = false;
  els.overlay.hidden = true;
  els.frame.classList.remove("overlaid");
  const commit = message.commit ? message.commit.slice(0, 7) : "";
  els.version.textContent = ["ROM " + message.rom, commit].filter(Boolean).join(" · ");
  if (message.buildDate) els.version.title = "built " + message.buildDate;
  term.focus();
  updateButtons();
  scheduleMotion();
}

function onState(message) {
  lastState = message;
  for (const tool of openTools.values()) tool.state(message);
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

const GROUPS = [["system", "System"], ["source", "Source"], ["work", "Work"]];
const DISC_SIZE = 262144;   // a disc image is exactly this many bytes

function pickerButton(label, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = label;
  b.addEventListener("click", onClick);
  return b;
}

function buildPicker(drive) {
  const d = driveEls[drive];
  const other = (lastState.drives || {})[drive === "A" ? "B" : "A"] || "";
  const groups = lastState.groups || {};
  d.picker.textContent = "";
  for (const [group, label] of GROUPS) {
    const names = (lastState.discs || []).filter((name) => name !== other
      && (GROUPS.some(([g]) => g === groups[name]) ? groups[name] : "system") === group);
    if (!names.length) continue;
    const heading = document.createElement("div");
    heading.className = "picker-group";
    heading.textContent = label;
    d.picker.append(heading);
    for (const name of names) {
      d.picker.append(pickerButton(name, () => {
        d.picker.hidden = true;
        send({ type: "swap", drive, disc: name });
      }));
    }
  }
  d.picker.append(pickerButton("Blank (new, needs format)", () => {
    d.picker.hidden = true;
    send({ type: "swap", drive, blank: true });
  }));
  d.picker.append(pickerButton("Upload…", () => {
    d.picker.hidden = true;
    els.upload.dataset.drive = drive;
    els.upload.value = "";
    els.upload.click();
  }));
}

// The size is checked before the file is read; a wrong size leaves the drive's disc alone.
els.upload.addEventListener("change", async () => {
  const file = els.upload.files && els.upload.files[0];
  const drive = els.upload.dataset.drive;
  els.upload.value = "";   // choosing the same file again must fire "change" again
  if (!file || !drive) return;
  if (!mediaAllowed()) {
    showNotice(NOT_AT_PROMPT);
    return;
  }
  if (file.size !== DISC_SIZE) {
    showNotice("Upload refused: a disc image must be exactly " + DISC_SIZE + " bytes ("
      + file.name + " has " + file.size + "); drive " + drive + " keeps its disc");
    return;
  }
  let data;
  try {
    data = new Uint8Array(await file.arrayBuffer());
  } catch (error) {
    showNotice("Upload failed: the file could not be read");
    return;
  }
  send({ type: "upload", drive, name: file.name, data }, [data.buffer]);
});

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
    rows: MIN_ROWS,
    scrollback: SCROLLBACK,
    cursorBlink: false,
    cursorStyle: "block",
    convertEol: false,
    fontFamily: FONT_FAMILY,
    fontSize,
    minimumContrastRatio: 4.5,   // WCAG AA for any ANSI colour a program picks, on paper
    theme: {
      background: "#fbf8ef",
      foreground: "#1f1d1a",
      cursor: "#1f1d1a",
      cursorAccent: "#fbf8ef",
      selectionBackground: "#c9dcf0",
      selectionForeground: "#1f1d1a",
      black: "#1f1d1a", red: "#b3261e", green: "#1e6b34", yellow: "#7a5200",
      blue: "#1f4e8c", magenta: "#8a2a7a", cyan: "#0b6670", white: "#5a554c",
      brightBlack: "#4a463f", brightRed: "#a3180f", brightGreen: "#17602b", brightYellow: "#6e4a00",
      brightBlue: "#1a4480", brightMagenta: "#7c1f6c", brightCyan: "#075a63", brightWhite: "#3b3833",
    },
  });
  scrollbackCapacity = MIN_ROWS + SCROLLBACK;
  term.open(els.terminal);
  // onData gives typed keys and a paste as one string; the key map lives in WebMachine.type_keys.
  term.onData(sendKeys);
  els.frame.addEventListener("click", () => term.focus());
  // frame width changes and window height changes (the row count follows the viewport, never the
  // frame's own height, so resizing the terminal cannot feed back into itself)
  // the toolbar (a wrapped notice) and the chips row move the paper without resizing it
  const observer = new ResizeObserver(layoutTerminal);
  for (const el of [els.frame, els.terminal.querySelector(".xterm-screen"), els.chips, els.notice.parentElement, els.version.parentElement]) {
    if (el) observer.observe(el);
  }
  window.addEventListener("resize", layoutTerminal);
  initMotion();
  layoutTerminal();
}

// Fit 80 columns to the frame width, then pick the row count that fills the viewport.
function layoutTerminal() {
  if (fontSettling) return;   // xterm has not re-measured after the last font change yet
  cancelNudge();
  fitFont();
  fitRows();
  measureMotion();
}

// Scale the font so 80 columns fill the frame width; the grid never reflows.
function fitFont() {
  if (!term) return;
  const cs = getComputedStyle(els.frame);
  const available = els.frame.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  if (available <= 0) return;
  // Cell widths are whole pixels, so the width is not proportional to the size. One step per call,
  // toward the largest size that fits and never back to one that overflowed; xterm re-measures
  // after the size change and the screen's ResizeObserver calls this again until nothing changes.
  if (available !== fitAvailable) {
    fitAvailable = available;
    fontTooBig = Infinity;
  }
  const screen = els.terminal.querySelector(".xterm-screen");
  const width = screen ? screen.getBoundingClientRect().width : 0;
  if (!width) return;
  let next = fontSize;
  if (width > available + 0.5) {
    fontTooBig = Math.min(fontTooBig, fontSize);
    next = Math.min(fontSize - 0.5, Math.floor(fontSize * available / width * 2) / 2);
  } else {
    // Grow toward the estimate or at least one half-pixel step (cell widths are whole pixels, so the
    // estimate can fall short), but never to or past a size that overflowed. A step that overflows
    // is recorded and undone, so this converges on the largest half-pixel size that fits.
    const grown = Math.min(Math.max(Math.floor(fontSize * available / width * 2) / 2, fontSize + 0.5), fontTooBig - 0.5);
    if (grown > fontSize) next = grown;
  }
  next = Math.min(FONT_MAX, Math.max(FONT_MIN, next));
  if (next === fontSize) return;
  fontSize = next;
  term.options.fontSize = fontSize;
  // xterm updates the screen size on a later frame: measure again only after that
  fontSettling = true;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    fontSettling = false;
    layoutTerminal();
  }));
}

// Rows = whole cell heights between the top of the paper and the bottom of the viewport (less the
// chips row), at least MIN_ROWS. Only the viewport height and the frame's top are used.
function fitRows(afterScroll = false) {
  if (!term) return;
  const screen = els.terminal.querySelector(".xterm-screen");
  const screenHeight = screen ? screen.getBoundingClientRect().height : 0;
  if (!screenHeight || !term.rows) return;
  const cellHeight = screenHeight / term.rows;
  const frameStyle = getComputedStyle(els.frame);
  const mainStyle = getComputedStyle(els.frame.closest(".main") || document.body);
  const chromeY = parseFloat(frameStyle.paddingTop) + parseFloat(frameStyle.paddingBottom)
    + parseFloat(frameStyle.borderTopWidth) + parseFloat(frameStyle.borderBottomWidth);
  const chipsStyle = getComputedStyle(els.chips);
  const chipsY = els.chips.offsetHeight + parseFloat(chipsStyle.marginTop) + parseFloat(chipsStyle.marginBottom);
  const top = els.frame.getBoundingClientRect().top + window.scrollY;
  const room = window.innerHeight - top - chromeY - chipsY - (parseFloat(mainStyle.paddingBottom) || 0);
  const rows = Math.max(MIN_ROWS, Math.floor(room / cellHeight));
  if (rows === term.rows) return;
  // A shrink pops the rows below the cursor. Scroll them up into the scrollback first (line feeds
  // on the bottom row; xterm.js saves the cursor as an absolute buffer line, so restoring it keeps
  // it on its own line) so nothing is lost, then resize.
  const below = rows < term.rows && !afterScroll ? rowsBelowCursor() : 0;
  if (below > rows) {
    if (scrollPending) return;
    const k = below - rows;
    scrollPending = true;
    // the scrollback grows by the lines pushed into it, so a full buffer drops nothing
    scrollbackCapacity += k;
    term.options.scrollback = scrollbackCapacity - term.rows;
    term.write("\x1b7\x1b[" + term.rows + ";1H" + "\n".repeat(k) + "\x1b8", () => {
      scrollPending = false;
      fitRows(true);
    });
    return;
  }
  // keep rows + scrollback from decreasing: lines pushed off a shrinking paper stay in the scrollback
  scrollbackCapacity = Math.max(scrollbackCapacity, rows + term.options.scrollback);
  term.options.scrollback = scrollbackCapacity - rows;
  term.resize(COLS, rows);
}

// Rows the screen must keep so no text below the cursor is popped: 0 when only blank rows follow
// the cursor (lines above it just move into the scrollback).
function rowsBelowCursor() {
  const buf = term.buffer.active;
  for (let y = term.rows - 1; y > buf.cursorY; y--) {
    const line = buf.getLine(buf.baseY + y);
    if (line && line.translateToString(true).length) return y + 1;
  }
  return 0;
}

// ---------------------------------------------------------------- print head and paper scroll
//
// Decorative only, never on the output path. Terminal events just count line feeds and mark a frame
// as pending; one animation frame then does a constant amount of work. Nothing runs while idle.

const motionQuery = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
let printHead = null;
let screenEl = null;
let headOrigin = { x: 0, y: 0 };  // the screen's top-left inside #terminal (measured untransformed)
let frameId = 0;
let pendingScrolls = 0;           // paper scrolls since the last frame, capped at SMOOTH_MAX_LINES + 1
let contentScrolled = false;      // the buffer scrolled at the bottom since the last line feed
let lastViewportY = 0;            // viewport and buffer position at the last scroll event
let lastBaseY = 0;
let nudgeEnd = 0;

function reducedMotion() {
  return !!(motionQuery && motionQuery.matches);
}

function scheduleMotion() {
  if (!frameId) frameId = requestAnimationFrame(updateMotion);
}

function initMotion() {
  screenEl = els.terminal.querySelector(".xterm-screen");
  printHead = document.createElement("div");
  printHead.className = "print-head";
  printHead.setAttribute("aria-hidden", "true");
  printHead.hidden = true;
  els.terminal.append(printHead);
  term.onLineFeed(onLineFeed);
  // a scroll without a line feed (a wrapped line) is never carried over to a later line feed
  term.onWriteParsed(() => { contentScrolled = false; });
  term.onCursorMove(scheduleMotion);
  // user scrolling only shows or hides the head; it never adds a paper scroll
  term.onScroll(onBufferScroll);
  term.onResize(() => {
    cancelNudge();
    resetLineFeeds();
    scheduleMotion();
  });
  if (motionQuery) {
    const onChange = () => { cancelNudge(); scheduleMotion(); };
    if (motionQuery.addEventListener) motionQuery.addEventListener("change", onChange);
    else if (motionQuery.addListener) motionQuery.addListener(onChange);
  }
}

// After a resize: start again from the buffer position now.
function resetLineFeeds() {
  pendingScrolls = 0;
  contentScrolled = false;
  const buf = term.buffer.active;
  lastViewportY = buf.viewportY;
  lastBaseY = buf.baseY;
}

// xterm fires the scroll event synchronously inside the line feed that scrolls the buffer (before
// the line feed event), also once the scrollback is full and the buffer position stays put; a user
// scroll fires it only when the viewport moves. So a scroll that starts and ends at the bottom is
// the paper moving up; one that leaves or returns to the bottom is the user's.
function onBufferScroll() {
  const buf = term.buffer.active;
  const atBottom = buf.viewportY === buf.baseY;
  if (atBottom && lastViewportY === lastBaseY) contentScrolled = true;
  lastViewportY = buf.viewportY;
  lastBaseY = buf.baseY;
  if (!atBottom) cancelNudge();   // scrolled back: the paper stops at once (the head hides next frame)
  scheduleMotion();
}

// A line feed counts as a paper scroll only when it actually scrolled the buffer, never by where the
// cursor was at an earlier line feed (cursor moves between line feeds do not scroll).
function onLineFeed() {
  const buf = term.buffer.active;
  const atBottom = buf.viewportY === buf.baseY;
  const scrolled = contentScrolled;
  contentScrolled = false;
  if (scrolled && atBottom && pendingScrolls <= SMOOTH_MAX_LINES) pendingScrolls++;
  scheduleMotion();
}

// After a font or row change: where the screen sits inside #terminal (no nudge is running then).
function measureMotion() {
  if (!screenEl) return;
  const host = els.terminal.getBoundingClientRect();
  const screen = screenEl.getBoundingClientRect();
  headOrigin = { x: screen.left - host.left, y: screen.top - host.top };
  scheduleMotion();
}

// startNudge leaves the inline transform empty while the computed one is still easing back, so a
// running (or finished) nudge is recognised by its transition: dropping it ends the ease at once.
function cancelNudge() {
  nudgeEnd = 0;
  if (!screenEl || !screenEl.style.transition || screenEl.style.transition === "none") return;
  screenEl.style.transition = "none";
  screenEl.style.transform = "";
}

function startNudge(dy) {
  screenEl.style.transition = "none";
  screenEl.style.transform = "translateY(" + dy + "px)";
  void screenEl.offsetHeight;   // commit the start position before easing back
  screenEl.style.transition = "transform " + SCROLL_MS + "ms ease-out";
  screenEl.style.transform = "";
  nudgeEnd = performance.now() + SCROLL_MS;
}

function updateMotion() {
  frameId = 0;
  if (!term || !screenEl) return;
  const n = pendingScrolls;
  pendingScrolls = 0;
  const buf = term.buffer.active;
  const atBottom = buf.viewportY === buf.baseY;
  const reduced = reducedMotion();
  // the current cell size, read from the untransformed layout size of the screen
  const cellW = screenEl.offsetWidth / term.cols;
  const cellH = screenEl.offsetHeight / term.rows;
  if (!atBottom) cancelNudge();
  if (n > 0) {
    const running = performance.now() < nudgeEnd;
    if (reduced || n > SMOOTH_MAX_LINES || running || !atBottom || !cellH) cancelNudge();
    else startNudge(n * cellH);
  }
  const showHead = !reduced && atBottom && cellW > 0 && ready;
  printHead.hidden = !showHead;
  if (showHead) {
    printHead.style.width = cellW + "px";
    printHead.style.height = cellH + "px";
    // xterm keeps the cursor at column 80 (cursorX = cols) while waiting to wrap; it draws it on the last cell
    const col = Math.min(buf.cursorX, term.cols - 1);
    printHead.style.transform = "translate(" + (headOrigin.x + col * cellW) + "px, "
      + (headOrigin.y + buf.cursorY * cellH) + "px)";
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
  // measure the cells only after the bundled font has loaded (or failed: the fallback stack is used)
  const fontReady = document.fonts && document.fonts.load
    ? document.fonts.load("14px " + FONT_FACE).catch(() => {}) : Promise.resolve();
  showLoading("Loading…");
  fontReady.then(() => {
    createTerminal();
    startWorker();
  });
  // a stylesheet that fails late must not leave a silently broken terminal
  if (xtermCss) xtermCss.addEventListener("error", () => {
    if (worker) worker.terminate();
    worker = null;
    showLoadError("the terminal styles could not be loaded from the CDN.", "", true);
  });
}
