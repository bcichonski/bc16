// BC64 web console: module Web Worker (#279).
//
// Hosts Pyodide, loads the site assets (manifest.json, bc64py.zip, the ROM and
// every disc) into the Pyodide FS, and drives bc64_web.WebMachine in adaptive
// time slices. The machine only runs in state "running"; in "wait", "paused",
// "halted" and "error" the worker runs no timer and no loop and does nothing
// until a message from the page arrives (idle tab = no CPU).
//
// Protocol (plan #279 §2.4). Every message is a plain object with a `type`.
//   page -> worker:
//     {type: "keys", data: Uint8Array}        typed or pasted bytes (UTF-8)
//     {type: "pause"} / {type: "resume"}
//     {type: "reset"}
//     {type: "snapshot", view: "cpu"}        inspect between slices (other views ignored)
//     {type: "step"}                         one instruction while paused or waiting
//     {type: "run_to", address}              0..65535 while paused or waiting, null cancels anytime
//     {type: "swap", drive: "A"|"B", disc: name}  or  {type: "swap", drive, blank: true}
//     {type: "eject", drive: "A"|"B"}
//     {type: "download", drive: "A"|"B"}
//     {type: "upload", drive: "A"|"B", name, data: Uint8Array}  insert an uploaded disc image
//         (exactly 262144 bytes; the worker sanitises and uniquifies the name; it joins as "work")
//     {type: "retry"}                         repeat loading after a load error
//   worker -> page:
//     {type: "progress", text}
//     {type: "ready", discs: [names], rom: version, commit, buildDate}
//     {type: "out", data: Uint8Array}         printer bytes of one slice
//     {type: "snapshot", view: "cpu", data}  answer with registers, flags and instruction
//     {type: "state", status, prompt, run_to, drives: {A, B}, discs: [names], changed: [names],
//             groups: {name: "system"|"source"|"work"}}
//         status: "running" | "wait" | "paused" | "halted" | "error"
//         prompt: "shell" | "monitor" | null (only set in "wait")
//         run_to: armed address or null
//         drives.A / drives.B: disc name or "" (empty drive)
//     {type: "stats", ips}                    instructions per second (running only)
//     {type: "halted", pc}
//     {type: "error", phase: "load"|"run", message, detail}
//     {type: "file", name, data: Uint8Array}  answer to "download"
//     {type: "notice", text}

const PYODIDE_VERSION = "314.0.8";
const PYODIDE_URL = "https://cdn.jsdelivr.net/npm/pyodide@" + PYODIDE_VERSION + "/";
const PYODIDE_MODULE = PYODIDE_URL + "pyodide.mjs";

const MANIFEST_PATH = "manifest.json";   // fixed site-root paths (make_web layout)
const CODE_ZIP_PATH = "bc64py.zip";

const CODE_DIR = "/home/pyodide/bc64py";
const ROM_DIR = "/rom";
const DISC_DIR = "/discs";
const POWER_ON_A = "os.bdd";
const POWER_ON_B = "utils.bdd";

const SLICE_MS = 30;               // target wall time of one slice
const SLICE_INITIAL = 5000;        // instructions
const SLICE_MIN = 1000;
const SLICE_MAX = 200000;
const SLICE_FACTOR_MIN = 0.5;      // per-adjustment factor bounds
const SLICE_FACTOR_MAX = 2;
const TYPEAHEAD_CAP = 16384;       // bytes queued in WebEnvironment.keys
const BLANK_SIZE = 262144;         // zeroed disc image
const STATS_EVERY_MS = 500;        // post instr/s at most about twice a second
const STATS_SMOOTH_MS = 1000;      // smoothing window of instr/s
const CHANGE_CHECK_MS = 1000;      // re-check inserted discs while running

const NAME_MAX = 64;               // cap of a sanitised upload name (with ".bdd")
const GROUP_DEFAULT = "system";    // manifest disc without a group
const GROUP_WORK = "work";         // blanks and uploads

const DISC_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

// Python side of the worker: a thin, proxy-free layer over WebMachine. Every
// function takes and returns only str/int/None, which Pyodide converts
// implicitly, so no PyProxy is created per slice. Bytes cross the boundary as
// latin-1 strings (one code unit per byte).
const PY_GLUE = `
import json
import sys
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)
from bc64 import bc64_web

_machine = None
_out = ""


def power_on(rom, readstr_loop, promptbuf, page0_readstr_loop, disk_a, disk_b):
    global _machine, _out
    _machine = bc64_web.WebMachine(rom, readstr_loop, promptbuf,
                                   disk_a=disk_a or None, disk_b=disk_b or None,
                                   page0_readstr_loop=page0_readstr_loop)
    _out = ""


def power_off():
    """Close the disc handles of the current machine (Reset)."""
    global _machine
    if _machine is not None:
        drive = _machine.computer.floppydrive
        for name in ("A", "B"):
            try:
                drive.insert(name, None)
            except Exception:
                pass
    _machine = None


def snapshot(view):
    if view == "cpu":
        return json.dumps(_machine.inspect_cpu())
    return None


def step(n, stop_at=None):
    """Run one slice; returns the status, keeps the drained output for take_out()."""
    global _out
    try:
        status, out = _machine.step(int(n), stop_at)
    finally:
        # output of a failing slice is still shown
        _out = _machine.drain().decode("latin-1")
    if out:
        _out = out.decode("latin-1") + _out
    return status


def take_out():
    global _out
    out = _out
    _out = ""
    return out


def type_keys(data, cap):
    """Queue host keys (latin-1 str); returns the number of mapped bytes dropped by the cap.

    The whole input is mapped once into a scratch buffer (so an escape sequence is
    never split), then only the mapped keys that fit are appended: the queue never
    holds more than cap keys.
    """
    env = _machine.env
    keys = env.keys
    env.keys = bytearray()
    try:
        _machine.type_keys(data.encode("latin-1"))
        mapped = env.keys
    finally:
        env.keys = keys
    room = max(cap - len(keys), 0)
    keys.extend(mapped[:room])
    return max(len(mapped) - room, 0)


def clear_keys():
    _machine.env.keys.clear()


def at_prompt():
    return _machine.at_prompt()


def insert_disc(drive, path):
    """'' when done, else the MediaNotAllowed message (nothing changed)."""
    try:
        _machine.insert_disc(drive, path or None)
    except bc64_web.MediaNotAllowed as error:
        return str(error)
    return ""


def pc():
    return _machine.computer.cpu.pc.get()


def drive_paths():
    """'<path A>\\n<path B>' of the discs in the drives ('' = empty drive).

    The guest can empty a drive itself (the floppy EJECT command), so the
    worker reads the drives back instead of trusting its own record.
    """
    if _machine is None:
        return "\\n"
    drive = _machine.computer.floppydrive
    return "\\n".join(name or "" for name in (drive.fileA_name, drive.fileB_name))


def sync():
    """Flush the open disc handles so the FS holds the current bytes."""
    if _machine is None:
        return
    drive = _machine.computer.floppydrive
    for handle in (drive.fileA_handle, drive.fileB_handle):
        if handle is not None:
            try:
                handle.flush()
            except Exception:
                pass
`;

// ---------------------------------------------------------------- state

let pyodide = null;          // loaded once; kept across Retry
let glue = null;             // { name: python callable } (PyProxy, kept for the session)
let manifest = null;
let romPath = "";
let loadState = "idle";      // idle | loading | done | failed

let status = "loading";      // running | wait | halted | error (paused is a flag)
let paused = false;
let stopAddress = null;      // kept across keyboard waits
let prompt = null;
let generation = 0;          // bumped by power-on; a slice loop exits when it changes
let loopGeneration = -1;     // generation of the active slice loop (-1 = none)
let pendingKeys = [];        // keys typed before the machine exists
let pendingBytes = 0;        // their total size, capped at TYPEAHEAD_CAP

const drives = { A: "", B: "" };
const sessionDiscs = [];     // names, manifest order, then blanks
const originals = new Map(); // name -> Uint8Array the disc had when it joined the session
const groups = new Map();    // name -> "system" | "source" | "work"
const changed = new Set();
const touched = new Set();   // discs that may have changed since the last check
let blankCount = 0;

let slice = SLICE_INITIAL;
let statInstr = 0;
let statMs = 0;
let statRate = 0;
let lastStatsPost = 0;
let lastChangeCheck = 0;

// ---------------------------------------------------------------- helpers

function post(message, transfer) {
  self.postMessage(message, transfer || []);
}

function notice(text) {
  post({ type: "notice", text });
}

function progress(text) {
  post({ type: "progress", text });
}

function discPath(name) {
  return DISC_DIR + "/" + name;
}

function statusForPage() {
  if (status === "error" || status === "halted" || status === "loading") return status;
  return paused ? "paused" : status;
}

function postState() {
  post({
    type: "state",
    status: statusForPage(),
    run_to: stopAddress,
    prompt: !paused && status === "wait" ? prompt : null,
    drives: { A: drives.A, B: drives.B },
    discs: sessionDiscs.slice(),
    changed: sessionDiscs.filter((name) => changed.has(name)),
    groups: Object.fromEntries(sessionDiscs.map((name) => [name, groups.get(name) || GROUP_WORK])),
  });
}

function bytesToLatin1(bytes) {
  let text = "";
  for (let i = 0; i < bytes.length; i += 8192) {
    text += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
  }
  return text;
}

function latin1ToBytes(text) {
  const bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i) & 0xff;
  return bytes;
}

function errorText(error) {
  return String((error && error.message) || error);
}

function lastLine(text) {
  const lines = text.trim().split("\n");
  return lines[lines.length - 1] || text;
}

// Zero-delay yield through a message channel (setTimeout clamps to >= 4 ms).
// Page messages that arrived meanwhile are handled before the next slice.
const yieldChannel = new MessageChannel();
const yieldWaiters = [];
yieldChannel.port1.onmessage = () => {
  const resolve = yieldWaiters.shift();
  if (resolve) resolve();
};

function yieldToEvents() {
  return new Promise((resolve) => {
    yieldWaiters.push(resolve);
    yieldChannel.port2.postMessage(0);
  });
}

// ---------------------------------------------------------------- loading

async function fetchBytes(path, what) {
  let response;
  try {
    response = await fetch(new URL(path, self.location.href));
  } catch (error) {
    throw new Error("cannot fetch " + what + " (" + path + "): " + errorText(error));
  }
  if (!response.ok) {
    throw new Error("cannot fetch " + what + " (" + path + "): HTTP " + response.status);
  }
  return new Uint8Array(await response.arrayBuffer());
}

async function fetchManifest() {
  const bytes = await fetchBytes(MANIFEST_PATH, "the site manifest");
  let data;
  try {
    data = JSON.parse(new TextDecoder().decode(bytes));
  } catch (error) {
    throw new Error("manifest.json is not valid JSON: " + errorText(error));
  }
  if (!data || typeof data !== "object") throw new Error("manifest.json holds no object");
  if (!data.rom || typeof data.rom.path !== "string" || !data.rom.path) {
    throw new Error("manifest.json has no rom.path");
  }
  if (!Number.isInteger(data.readstr_loop) || !Number.isInteger(data.var_promptbuf)) {
    throw new Error("manifest.json has no readstr_loop / var_promptbuf address");
  }
  if (!Number.isInteger(data.page0_readstr_loop)) {
    throw new Error("manifest.json has no page0_readstr_loop address");
  }
  if (!Array.isArray(data.discs)) throw new Error("manifest.json has no disc list");
  const names = new Set();
  for (const disc of data.discs) {
    if (!disc || typeof disc.path !== "string" || !DISC_NAME_RE.test(String(disc.name))) {
      throw new Error("manifest.json has an invalid disc entry: " + JSON.stringify(disc));
    }
    names.add(disc.name);
  }
  for (const name of [POWER_ON_A, POWER_ON_B]) {
    if (!names.has(name)) throw new Error("manifest.json lists no " + name);
  }
  return data;
}

async function loadRuntime() {
  if (pyodide) return pyodide;
  let module;
  try {
    module = await import(PYODIDE_MODULE);
    pyodide = await module.loadPyodide({ indexURL: PYODIDE_URL });
  } catch (error) {
    pyodide = null;
    throw new Error("the Python runtime (Pyodide " + PYODIDE_VERSION
      + ") failed to load from " + PYODIDE_URL + ": " + errorText(error));
  }
  return pyodide;
}

function makeDir(path) {
  pyodide.FS.mkdirTree(path);
}

async function load() {
  if (loadState === "loading" || loadState === "done") return;
  loadState = "loading";
  status = "loading";
  try {
    progress("Loading Python runtime…");
    await loadRuntime();

    progress("Loading BC64 ROM and discs…");
    manifest = await fetchManifest();
    const zip = await fetchBytes(CODE_ZIP_PATH, "the emulator code");
    const rom = await fetchBytes(manifest.rom.path, "the ROM");
    const discs = [];
    for (const disc of manifest.discs) {
      discs.push([disc.name, await fetchBytes(disc.path, "the disc " + disc.name),
        ["system", "source", "work"].includes(disc.group) ? disc.group : GROUP_DEFAULT]);
    }

    progress("Powering on…");
    if (!glue) {
      pyodide.unpackArchive(zip, "zip", { extractDir: CODE_DIR });
      const namespace = pyodide.toPy({ CODE_DIR });
      try {
        pyodide.runPython(PY_GLUE, { globals: namespace });
        glue = {};
        for (const name of ["power_on", "power_off", "snapshot", "step", "take_out", "type_keys",
          "clear_keys", "at_prompt", "insert_disc", "pc", "sync", "drive_paths"]) {
          glue[name] = namespace.get(name);
        }
      } finally {
        namespace.destroy();
      }
    }
    makeDir(ROM_DIR);
    romPath = ROM_DIR + "/" + (manifest.rom.path.split("/").pop() || "rom.b81");
    pyodide.FS.writeFile(romPath, rom);
    makeDir(DISC_DIR);
    sessionDiscs.length = 0;
    originals.clear();
    groups.clear();
    changed.clear();
    touched.clear();
    for (const [name, bytes, group] of discs) {
      pyodide.FS.writeFile(discPath(name), bytes);
      originals.set(name, bytes);
      groups.set(name, group);
      sessionDiscs.push(name);
    }
    drives.A = POWER_ON_A;
    drives.B = POWER_ON_B;
    powerOn();
    loadState = "done";
    post({
      type: "ready",
      discs: sessionDiscs.slice(),
      rom: String(manifest.rom.version || ""),
      commit: String(manifest.commit || ""),
      buildDate: String(manifest.build_date || ""),
    });
    if (pendingKeys.length) {
      for (const data of pendingKeys) typeKeys(data);
      pendingKeys = [];
      pendingBytes = 0;
    }
    status = "running";
    postState();
    startLoop();
  } catch (error) {
    loadState = "failed";
    status = "error";
    const message = errorText(error);
    post({ type: "error", phase: "load", message: lastLine(message), detail: message });
  }
}

// ---------------------------------------------------------------- machine

function powerOn() {
  glue.power_on(romPath, manifest.readstr_loop, manifest.var_promptbuf, manifest.page0_readstr_loop,
    drives.A ? discPath(drives.A) : "", drives.B ? discPath(drives.B) : "");
  generation += 1;
  slice = SLICE_INITIAL;
  prompt = null;
  resetStats();
}

function resetStats() {
  statInstr = 0;
  statMs = 0;
  statRate = 0;
  lastStatsPost = 0;
}

function startLoop() {
  if (loopGeneration === generation) return;
  loopGeneration = generation;
  runLoop(generation);
}

async function runLoop(myGeneration) {
  try {
    while (myGeneration === generation && status === "running" && !paused) {
      const t0 = performance.now();
      const result = executeSlice(slice);
      if (result === null) return;
      const dt = performance.now() - t0;
      const drivesChanged = syncDrives();
      if (result === "running") {
        recordStats(slice, dt);
        adaptSlice(dt);
        let discsChanged = false;
        if (drivesChanged || t0 - lastChangeCheck >= CHANGE_CHECK_MS) {
          lastChangeCheck = t0;
          discsChanged = checkChanged(!drivesChanged);
        }
        if (drivesChanged || discsChanged) postState();
        await yieldToEvents();
        continue;
      }
      finishSlice(result);
      return;
    }
    if (myGeneration === generation && paused && status === "running") {
      // stopped at a slice boundary by Pause
      resetStats();
      checkChanged(false);
      postState();
    }
  } finally {
    if (loopGeneration === myGeneration) loopGeneration = -1;
  }
}

function executeSlice(n) {
  let result;
  try {
    result = stopAddress === null ? glue.step(n) : glue.step(n, stopAddress);
  } catch (error) {
    flushOutput();
    runError(error);
    return null;
  }
  flushOutput();
  return result;
}

// Drives have been read back. A single Step finishes here even on "running".
function finishSlice(result) {
  resetStats();
  prompt = null;
  status = result === "stopped" ? "running" : result;  // paused is a separate flag
  if (result === "stopped") {
    paused = true;
    notice("Stopped at 0x" + stopAddress.toString(16).padStart(4, "0"));
    stopAddress = null;
  } else if (result === "wait") {
    if (paused) notice("Waiting for input. Type a key and step again.");
    else prompt = glue.at_prompt() || null;
  } else if (result === "halted") {
    stopAddress = null;
    post({ type: "halted", pc: glue.pc() });
  }
  checkChanged(false);
  postState();
}

function flushOutput() {
  const text = glue.take_out();
  if (text) {
    const bytes = latin1ToBytes(text);
    post({ type: "out", data: bytes }, [bytes.buffer]);
  }
}

function adaptSlice(dt) {
  let factor = SLICE_MS / Math.max(dt, 0.1);
  factor = Math.min(SLICE_FACTOR_MAX, Math.max(SLICE_FACTOR_MIN, factor));
  slice = Math.min(SLICE_MAX, Math.max(SLICE_MIN, Math.round(slice * factor)));
}

function recordStats(instructions, ms) {
  statInstr += instructions;
  statMs += ms;
  const now = performance.now();
  if (statMs <= 0 || now - lastStatsPost < STATS_EVERY_MS) return;
  const rate = statInstr / (statMs / 1000);
  const weight = Math.min(1, statMs / STATS_SMOOTH_MS);
  statRate = statRate > 0 ? statRate + (rate - statRate) * weight : rate;
  statInstr = 0;
  statMs = 0;
  lastStatsPost = now;
  post({ type: "stats", ips: Math.round(statRate) });
}

function runError(error) {
  stopAddress = null;
  status = "error";
  prompt = null;
  try {
    syncDrives();
  } catch (syncError) {
    // keep the last known drives
  }
  const detail = errorText(error);
  post({ type: "error", phase: "run", message: lastLine(detail), detail });
  checkChanged(false);
  postState();
}

// ---------------------------------------------------------------- discs

function inserted() {
  return [drives.A, drives.B].filter((name) => name);
}

function sameBytes(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

// Read the drives back from the machine: the guest can eject a disc itself
// (floppy EJECT). An emptied drive's disc is kept as touched so the next check
// still compares it. Returns true when a drive changed.
function syncDrives() {
  if (!glue) return false;
  const paths = String(glue.drive_paths()).split("\n");
  let any = false;
  ["A", "B"].forEach((drive, index) => {
    const path = paths[index] || "";
    const prefix = DISC_DIR + "/";
    const name = path.startsWith(prefix) ? path.slice(prefix.length) : "";
    const now = originals.has(name) ? name : "";
    if (now === drives[drive]) return;
    if (drives[drive]) touched.add(drives[drive]);
    drives[drive] = now;
    if (now) touched.add(now);
    any = true;
  });
  return any;
}

// Re-evaluate the changed set for the inserted discs and the discs touched
// since the last check. Returns true when the set changed (a disc became
// changed, or was written back to its original bytes).
function checkChanged(insertedOnly) {
  if (!glue) return false;
  try {
    glue.sync();
  } catch (error) {
    // the machine may be broken after a run error; the files are still readable
  }
  const names = new Set(inserted());
  if (!insertedOnly) for (const name of touched) names.add(name);
  let differs = false;
  for (const name of names) {
    const original = originals.get(name);
    if (!original) continue;
    const now = pyodide.FS.readFile(discPath(name));
    const isChanged = !sameBytes(now, original);
    if (isChanged !== changed.has(name)) differs = true;
    if (isChanged) changed.add(name); else changed.delete(name);
  }
  if (!insertedOnly) {
    touched.clear();
    for (const name of inserted()) touched.add(name);
  }
  return differs;
}

function mediaAllowed() {
  if (status !== "wait" || paused || !glue.at_prompt()) {
    notice("Return to the A> or B> shell prompt or the monitor > prompt to change discs");
    return false;
  }
  return true;
}

function validDrive(drive) {
  return drive === "A" || drive === "B";
}

function otherDrive(drive) {
  return drive === "A" ? "B" : "A";
}

function changeDisc(drive, name) {
  const previous = drives[drive];
  const refused = glue.insert_disc(drive, name ? discPath(name) : "");
  if (refused) {
    notice(refused);
    return false;
  }
  if (previous) touched.add(previous);
  drives[drive] = name;
  if (name) touched.add(name);
  return true;
}

function makeBlank() {
  let name;
  do {
    blankCount += 1;
    name = "blank" + blankCount + ".bdd";
  } while (originals.has(name));
  const zeros = new Uint8Array(BLANK_SIZE);
  pyodide.FS.writeFile(discPath(name), zeros);
  originals.set(name, zeros);
  groups.set(name, GROUP_WORK);
  sessionDiscs.push(name);
  return name;
}

// Sanitised, unique ".bdd" name for an uploaded image.
function uploadName(raw) {
  let base = String(raw || "").replace(/[^A-Za-z0-9._-]/g, "_").replace(/^[^A-Za-z0-9]+/, "");
  base = base.replace(/\.bdd$/i, "");
  if (!base) base = "upload";
  base = base.slice(0, NAME_MAX - 4 - 8);   // room for ".bdd" and a "-N" suffix
  let name = base + ".bdd";
  for (let n = 2; originals.has(name); n++) name = base + "-" + n + ".bdd";
  return name;
}

function removeStaged(name) {
  try {
    pyodide.FS.unlink(discPath(name));
  } catch (error) {
    // nothing staged
  }
  originals.delete(name);
  groups.delete(name);
  const index = sessionDiscs.indexOf(name);
  if (index >= 0) sessionDiscs.splice(index, 1);
  changed.delete(name);
  touched.delete(name);
}

function upload(message) {
  const drive = message.drive;
  if (!validDrive(drive)) return;
  if (!mediaAllowed()) return;
  const data = message.data instanceof Uint8Array ? message.data
    : new Uint8Array(message.data || []);
  if (data.length !== BLANK_SIZE) {
    notice("Upload refused: the disc image must be exactly " + BLANK_SIZE + " bytes ("
      + data.length + " received); drive " + drive + " keeps its disc");
    return;
  }
  const name = uploadName(message.name);
  const bytes = data.slice();
  pyodide.FS.writeFile(discPath(name), bytes);
  originals.set(name, bytes);
  groups.set(name, GROUP_WORK);
  sessionDiscs.push(name);
  let done;
  try {
    done = changeDisc(drive, name);
  } catch (error) {
    removeStaged(name);
    notice("Upload failed: " + lastLine(errorText(error)));
    postState();
    return;
  }
  if (!done) {
    removeStaged(name);   // changeDisc already showed the refusal
    postState();
    return;
  }
  checkChanged(false);
  notice(drive + ": " + name + " inserted");
  postState();
}

function swap(message) {
  const drive = message.drive;
  if (!validDrive(drive)) return;
  if (!mediaAllowed()) return;
  let name;
  if (message.blank) {
    name = makeBlank();
  } else {
    name = String(message.disc || "");
    if (!originals.has(name)) {
      notice("unknown disc " + name);
      return;
    }
    if (drives[otherDrive(drive)] === name) {
      notice(name + " is already in drive " + otherDrive(drive));
      return;
    }
  }
  if (changeDisc(drive, name)) {
    checkChanged(false);
    notice(drive + ": " + name + " inserted");
  }
  postState();
}

function eject(message) {
  const drive = message.drive;
  if (!validDrive(drive)) return;
  if (!mediaAllowed()) return;
  const previous = drives[drive];
  if (!previous) {
    notice(drive + ": is already empty");
    return;
  }
  if (changeDisc(drive, "")) {
    checkChanged(false);
    notice(drive + ": " + previous + " ejected");
  }
  postState();
}

function download(message) {
  const drive = message.drive;
  if (!validDrive(drive) || !glue) return;
  const name = drives[drive];
  if (!name) {
    notice(drive + ": is empty");
    return;
  }
  try {
    glue.sync();
  } catch (error) {
    // keep going: the file bytes are what is in the FS
  }
  const data = pyodide.FS.readFile(discPath(name));
  post({ type: "file", name, data }, [data.buffer]);
}

// ---------------------------------------------------------------- control

function typeKeys(data) {
  const text = bytesToLatin1(data);
  const dropped = glue.type_keys(text, TYPEAHEAD_CAP);
  if (dropped > 0) {
    notice("type-ahead buffer full, " + dropped + " characters dropped");
  }
}

function keys(message) {
  const data = message.data instanceof Uint8Array ? message.data
    : new Uint8Array(message.data || []);
  if (!data.length) return;
  if (!glue || loadState !== "done") {
    // one host byte gives at most one key, so the kept bytes always fit the cap
    const room = TYPEAHEAD_CAP - pendingBytes;
    // a copy, so the queue does not keep the whole backing buffer of a long paste
    const kept = data.slice(0, Math.max(room, 0));
    if (kept.length) {
      pendingKeys.push(kept);
      pendingBytes += kept.length;
    }
    if (kept.length < data.length) {
      notice("type-ahead buffer full, " + (data.length - kept.length) + " characters dropped");
    }
    return;
  }
  typeKeys(data);
  if (status === "wait" && !paused) {
    status = "running";
    prompt = null;
    postState();
    startLoop();
  }
}

function snapshot(message) {
  if (message.view !== "cpu") return;
  try {
    const data = JSON.parse(glue.snapshot(message.view));
    post({ type: "snapshot", view: message.view, data });
  } catch (error) {
    // Inspection must never turn a running machine into a run error.
    notice("Snapshot failed: " + lastLine(errorText(error)));
  }
}

function canStep() {
  return loopGeneration === -1 && (status === "wait" || (paused && status === "running"));
}

function step() {
  if (!canStep()) return;
  stopAddress = null;
  paused = true;
  const result = executeSlice(1);
  if (result === null) return;
  syncDrives();
  finishSlice(result);
}

function cancelRunTo() {
  if (stopAddress === null) return;
  stopAddress = null;
  postState();
}

function runTo(message) {
  const address = message.address;
  if (address === null) return cancelRunTo();
  if (!canStep() || !Number.isInteger(address) || address < 0 || address > 0xffff) return;
  stopAddress = address;
  paused = false;
  status = "running";
  prompt = null;
  postState();
  startLoop();
}

function pause() {
  if (paused || loadState !== "done") return;
  stopAddress = null;
  paused = true;
  if (status !== "running") {
    // not slicing (wait / halted / error): nothing to stop
    checkChanged(false);
    postState();
  }
  // running: the slice loop stops at the next boundary and posts the state
}

function resume() {
  if (!paused) return cancelRunTo();
  stopAddress = null;
  paused = false;
  if (status === "wait" || status === "running") {
    // always restart slicing: keys queued while paused run with no extra keypress,
    // a machine with no key queued returns to "wait" on its first slice
    status = "running";
    prompt = null;
    postState();
    startLoop();
  } else {
    postState();
  }
}

function reset() {
  if (loadState !== "done") return;
  stopAddress = null;
  try {
    glue.sync();
  } catch (error) {
    // a broken machine still gets its handles closed below
  }
  glue.power_off();
  paused = false;
  powerOn();
  checkChanged(false);
  status = "running";
  postState();
  startLoop();
}

const handlers = {
  snapshot,
  step,
  run_to: runTo,
  keys,
  pause,
  resume,
  reset,
  swap,
  upload,
  eject,
  download,
  retry: () => {
    if (loadState === "failed") load();
  },
};

self.onmessage = (event) => {
  const message = event.data || {};
  const handler = handlers[message.type];
  if (!handler) return;
  if (message.type !== "keys" && message.type !== "retry" && loadState !== "done") return;
  try {
    handler(message);
  } catch (error) {
    if (status === "running") runError(error);
    else notice(message.type + " failed: " + lastLine(errorText(error)));
  }
};

load();
