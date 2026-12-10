// Spike (#263): the measured session, shared by worker.js (browser) and bench_node.mjs (Node).
// ES module (Pyodide 314 needs a module worker). Throwaway code.
//
// io = { fetchBytes(path) -> Promise<Uint8Array>, now() -> ms, log(msg) }
const CODE_DIR = '/home/pyodide/bc64py';
const MEDIA = '/media';
const FIXED_SLICE = 5000;
const ADAPTIVE_TARGET_MS = 30;
const RUNNING = 0, WAIT = 1, HALTED = 2;

function bytesOf(proxy) {
  const data = proxy.toJs();
  proxy.destroy();
  return data;
}

function concat(chunks) {
  let n = 0;
  for (const c of chunks) n += c.length;
  const all = new Uint8Array(n);
  let o = 0;
  for (const c of chunks) { all.set(c, o); o += c.length; }
  return all;
}

function compare(actual, expected) {
  const n = Math.min(actual.length, expected.length);
  let first = -1;
  for (let i = 0; i < n; i++) if (actual[i] !== expected[i]) { first = i; break; }
  if (first < 0 && actual.length !== expected.length) first = n;
  const res = { pass: first < 0, actual_len: actual.length, expected_len: expected.length,
                first_difference: first < 0 ? null : first };
  if (first >= 0) {
    const ctx = (a) => Array.from(a.slice(Math.max(0, first - 16), first + 16));
    res.actual_context = ctx(actual);
    res.expected_context = ctx(expected);
  }
  return res;
}

function median(xs) {
  const s = xs.slice().sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)];
}

export async function runSpikeSession(pyodide, io, opts) {
  opts = opts || {};
  const repeats = opts.repeats || 3;
  const result = { engine: opts.engine || 'unknown', pyodide_version: pyodide.version,
                   python_version: null, load_ms: opts.loadMs, fixed_slice: FIXED_SLICE };

  // code + media into the FS
  const zip = await io.fetchBytes('dist/bc64py.zip');
  pyodide.unpackArchive(zip, 'zip', { extractDir: CODE_DIR });
  pyodide.FS.mkdirTree(MEDIA);
  const rom = await io.fetchBytes('dist/media/bcos.b81');
  const osBdd = await io.fetchBytes('dist/media/os.bdd');
  const utilsBdd = await io.fetchBytes('dist/media/utils.bdd');
  const reference = await io.fetchBytes('dist/reference.out');
  pyodide.FS.writeFile(MEDIA + '/bcos.b81', rom);
  let discNo = 0;
  function freshDiscs() {      // every machine gets its own copies of the discs
    discNo += 1;
    const a = `${MEDIA}/A${discNo}.bdd`, b = `${MEDIA}/B${discNo}.bdd`;
    pyodide.FS.writeFile(a, osBdd);
    pyodide.FS.writeFile(b, utilsBdd);
    return [a, b];
  }
  pyodide.runPython(`import sys\nsys.path.insert(0, '${CODE_DIR}')\nimport spike_web\nspike_web.load('${CODE_DIR}')`);
  result.python_version = pyodide.runPython('import sys; sys.version.split()[0]');
  const spike = pyodide.globals.get('spike_web');

  function newMachine() {
    const [a, b] = freshDiscs();
    return spike.WebMachine(MEDIA + '/bcos.b81', a, b);
  }

  // --- time zone (before anything else changes TZ) ---
  const jsNow = new Date();
  const tz = {
    js_intl_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    js_offset_min: -jsNow.getTimezoneOffset(),
    js_local_hour: jsNow.getHours(),
    js_local: jsNow.toString(),
  };
  const tzProxy = spike.tz_facts();
  tz.python_default = tzProxy.toJs({ dict_converter: Object.fromEntries });
  tzProxy.destroy();
  tz.python_matches_js = tz.python_default.utcoffset_min === tz.js_offset_min
    && tz.python_default.clock_hour === tz.js_local_hour;

  // --- session: boot to A>, type ls, run to the next A> ---
  async function session(adaptive) {
    const m = newMachine();
    const chunks = [];
    let n = FIXED_SLICE;
    let slices = 0;
    function runToWait() {
      const i0 = m.instructions;
      const t0 = io.now();
      let state = RUNNING;
      while (state === RUNNING) {
        const s0 = adaptive ? io.now() : 0;
        state = m.step(n);
        chunks.push(bytesOf(m.drain()));
        slices += 1;
        if (adaptive) {
          const dt = Math.max(io.now() - s0, 0.05);
          if (state === RUNNING) n = Math.max(100, Math.min(200000, Math.round(n * ADAPTIVE_TARGET_MS / dt)));
        }
      }
      const ms = io.now() - t0;
      const instr = m.instructions - i0;
      return { state: ['running', 'wait', 'halted'][state], instructions: instr, ms,
               instr_per_s: Math.round(instr / (ms / 1000)) };
    }
    const boot = runToWait();
    const bootSlices = slices;
    m.type_keys('ls\r');   // "ls" + Enter (CR, as ScriptedEnvironment delivers it)
    const ls = runToWait();
    return { m, boot, ls, slices: { boot: bootSlices, ls: slices - bootSlices, last_n: n },
             output: concat(chunks) };
  }

  const fixedRuns = [];
  let keep = null;
  for (let r = 0; r < repeats; r++) {
    const s = await session(false);
    fixedRuns.push(s);
    if (r === 0) keep = s; else s.m.destroy();
  }
  const pick = (key, field) => median(fixedRuns.map((s) => s[key][field]));
  result.boot = { instructions: fixedRuns[0].boot.instructions, ms: pick('boot', 'ms'),
                  state: fixedRuns[0].boot.state };
  result.boot.instr_per_s = Math.round(result.boot.instructions / (result.boot.ms / 1000));
  result.ls = { instructions: fixedRuns[0].ls.instructions, ms: pick('ls', 'ms'),
                state: fixedRuns[0].ls.state };
  result.ls.instr_per_s = Math.round(result.ls.instructions / (result.ls.ms / 1000));
  result.runs = fixedRuns.map((s) => ({ boot_ms: s.boot.ms, ls_ms: s.ls.ms,
                                        boot_instr: s.boot.instructions, ls_instr: s.ls.instructions }));
  result.equality = compare(keep.output, reference);
  result.equality.all_runs_same = fixedRuns.every((s) => compare(s.output, reference).pass);

  const adaptive = await session(true);
  result.adaptive = { boot: adaptive.boot, ls: adaptive.ls, slices: adaptive.slices,
                      target_ms: ADAPTIVE_TARGET_MS,
                      equal: compare(adaptive.output, reference).pass };
  adaptive.m.destroy();

  // --- step() overhead while running (fresh machine, during boot) ---
  pyodide.runPython('def _noop(n):\n    return 0');
  const noop = pyodide.globals.get('_noop');
  let t0 = io.now();
  const NOOP_REPS = 20000;
  for (let i = 0; i < NOOP_REPS; i++) noop(1);
  const noopUs = (io.now() - t0) * 1000 / NOOP_REPS;
  noop.destroy();

  const mm = newMachine();
  while (mm.step(FIXED_SLICE) === RUNNING) bytesOf(mm.drain());   // boot is only ~53k instructions:
  mm.type_keys('ls\r');                                            // measure during ls (~238k)
  const stepCost = {};
  for (const [n, reps] of [[1, 2000], [100, 500], [5000, 30]]) {   // same as bench_native.py
    const i0 = mm.instructions;
    t0 = io.now();
    for (let i = 0; i < reps; i++) {
      if (mm.step(n) !== RUNNING) throw new Error('machine left RUNNING during the step benchmark');
    }
    const ms = io.now() - t0;
    const instr = mm.instructions - i0;
    stepCost['n' + n] = { reps, us_per_call: ms * 1000 / reps, us_per_instr: ms * 1000 / instr };
  }
  // fixed cost of one slice = step(0): no instruction runs, only JS->Python + slice set-up
  const N0_REPS = 20000;
  t0 = io.now();
  for (let i = 0; i < N0_REPS; i++) mm.step(0);
  const c = (io.now() - t0) * 1000 / N0_REPS;
  result.step_overhead = { noop_call_us: noopUs, ...stepCost, n0_us_per_call: c, fixed_cost_us: c,
                           share_at_5000: c / stepCost.n5000.us_per_call };
  mm.destroy();

  // --- NeedInput: keep (waiting at A> after ls, no keys) ---
  const m = keep.m;
  const before = m.instructions;
  const NI_REPS = 10000;
  t0 = io.now();
  for (let i = 0; i < NI_REPS; i++) {
    if (m.step(FIXED_SLICE) !== WAIT) throw new Error('expected WAIT');
  }
  const niJsUs = (io.now() - t0) * 1000 / NI_REPS;
  const niPyUs = spike.need_input_cost(m, NI_REPS) * 1e6;
  const rrUs = spike.raise_rewind_cost(m, 100000) * 1e6;
  const extra = bytesOf(m.drain());
  result.need_input = { reps: NI_REPS, step_from_js_us: niJsUs, step_in_python_us: niPyUs,
                        raise_rewind_only_us: rrUs,
                        state_unchanged: m.instructions === before && extra.length === 0 };
  m.destroy();

  // --- time zone fix attempts ---
  const tryFix = (value) => {
    const p = spike.tz_try_fix(value);
    const f = p.toJs({ dict_converter: Object.fromEntries });
    p.destroy();
    f.matches_js = f.utcoffset_min === tz.js_offset_min && f.clock_hour === new Date().getHours();
    return f;
  };
  tz.fix_iana = Object.assign({ TZ: tz.js_intl_timezone }, tryFix(tz.js_intl_timezone));
  const off = tz.js_offset_min;
  const posix = `<${off >= 0 ? '+' : '-'}${String(Math.floor(Math.abs(off) / 60)).padStart(2, '0')}${String(Math.abs(off) % 60).padStart(2, '0')}>${off > 0 ? '-' : '+'}${Math.floor(Math.abs(off) / 60)}:${String(Math.abs(off) % 60).padStart(2, '0')}`;
  tz.fix_posix_offset = Object.assign({ TZ: posix }, tryFix(posix));
  result.timezone = tz;
  spike.destroy();
  return result;
}

