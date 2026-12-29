# Progress: 271-Web-Console-Tool-Window-Cpu

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Run with a stop address in the CPU and `WebMachine` | — | Medium | Done | codex first, started 12:44Z, finished 12:46Z, awaiting wave gate, build PASS |
| T2 | One-instruction decoder from the ISA table | — | Medium | Done | codex first, started 12:44Z, finished 12:47Z, test-guard PASS, build PASS |
| T3 | `WebMachine.inspect_cpu` and its tests on the real system | T1, T2 | Medium | Done | codex first, started 12:48Z, finished 12:49Z, test-guard PASS, build PASS |
| T4 | Worker: `snapshot`, `step`, `run_to` | T3 | Medium | Done | codex first, started 12:50Z, finished 12:52Z, test-guard checked, build PASS |
| T5 | The CPU window in the page | T4 | Medium | Done | codex first, started 12:53Z, finished 12:54Z, test-guard checked, build PASS |
| T6 | Chrome smoke, speed measurement, docs | T5 | Medium | Done | sonnet first (smoke needs network: codex not usable), started 12:55Z, finished 13:18Z, test-guard checked, gate = Step 3b full run (docs only) |
