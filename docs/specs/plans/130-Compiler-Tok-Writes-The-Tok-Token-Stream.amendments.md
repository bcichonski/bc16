# Amendment requests — 130

## A1 — 2026-12-06 — requested by T1
contradiction — STR has a one-byte length and §2.4 makes a string over 255 bytes an error, but AC1/D8/T2 require texted.b to tokenize; give long strings an encoding (or another resolution) so texted.b tokenizes — evidence: src/bdos/texted.b line 677, printf help text of 265 bytes; the only string over 255 bytes in src/bdos/*.b and *.h; bc --tok texted.b exits 1 "string is longer than 255 bytes", 16/17 corpus sources pass
