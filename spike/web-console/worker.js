// Spike (#263): module Web Worker running Pyodide + the measured session. Throwaway code.
// Module worker: Pyodide 314 rejects classic workers ("Classic web workers are not supported").
import { loadPyodide } from './pyodide/pyodide.mjs';
import { runSpikeSession } from './session.mjs';

self.onmessage = async (event) => {
  if (event.data !== 'run') return;
  try {
    const t0 = performance.now();
    const pyodide = await loadPyodide({ indexURL: new URL('pyodide/', self.location.href).href });
    const loadMs = performance.now() - t0;
    self.postMessage({ type: 'status', text: `Pyodide loaded in ${loadMs.toFixed(0)} ms, running session...` });
    const io = {
      fetchBytes: async (p) => {
        const r = await fetch(new URL(p, self.location.href));
        if (!r.ok) throw new Error(`fetch ${p}: ${r.status}`);
        return new Uint8Array(await r.arrayBuffer());
      },
      now: () => performance.now(),
      log: (m) => self.postMessage({ type: 'status', text: m }),
    };
    const result = await runSpikeSession(pyodide, io, { engine: self.navigator.userAgent, loadMs });
    result.machine = { hardwareConcurrency: self.navigator.hardwareConcurrency,
                       userAgent: self.navigator.userAgent,
                       crossOriginIsolated: self.crossOriginIsolated };
    self.postMessage({ type: 'result', result });
  } catch (e) {
    self.postMessage({ type: 'error', text: String(e && e.stack || e) });
  }
};
