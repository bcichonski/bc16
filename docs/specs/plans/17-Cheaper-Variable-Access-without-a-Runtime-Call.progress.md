# Progress — 17 Cheaper Variable Access without a Runtime Call

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Static census and size projection per code model | — | Medium | Done | sonnet, started 14:25, finished 14:32; codemodel.py; T0 matches code_size.csv; R1 −11..−12 %, inline +103..+140 %. Wave 1 test-guard PASS, unit PASS |
| T3 | ABI impact inventory for a reserved `dsdi` frame base (I2) | — | Low | Done | haiku, started 2026-12-03 14:17, finished 14:23; codemodel-abi.md: G16 unchanged with caller reload, G4 B-code exception, BOF unaffected |
| T4 | Write-up in doc 07, recommendation, roadmap note | T1, T3, T5 | Medium | Done | reset by A1 (was marked In progress but never dispatched); sonnet, started 15:00, finished 15:05; doc 07 'Code model (#17)' + doc 08 notes; recommendation (a) not done, #214 size lever; test-guard PASS, unit PASS; rework r1 (sonnet, 15:58): #17 levers bullet ambiguity; doc 08 48b 'only lever that shrinks' — fixed 16:01, round 2 REVIEW PASS |
| T5 | Dynamic access counts and instructions per model | — | Medium | Done | added by A1; sonnet, started 14:45, finished 14:57; codemodel_dyn.py ~55 s; access = 58–61 % of executed instructions; inline −38..−44 %, R1 +1.5 %. test-guard PASS (vs base ref; wave snapshot object vanished), unit PASS |
