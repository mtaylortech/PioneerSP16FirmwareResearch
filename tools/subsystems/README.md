# tools/subsystems: checks for the subsystem pages (firmware 1.60)

Checks behind [docs/subsystems/](../../docs/subsystems/README.md). MIT, like the rest of `tools/`. No firmware bytes:
each script loads **your own** 1.60 `EP085_Main_R` (SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`) and refuses any other file.

| File | What |
|---|---|
| [verify_slice_grid.py](verify_slice_grid.py) | Runs the 1.60 automatic slice-grid routine (`0x32f8a0`) under unicorn and compares it with the Python law `slice_grid(length, n, kmin)` on 307 cases (SS-F17). Expected last line: `PASS: 307 cases, 0 mismatches`. |

```sh
pip install unicorn pyelftools
python3 -I verify_slice_grid.py /path/to/EP085_Main_R
```

The rig stubs `malloc`, `realloc`, `free` and the assertion logger, and builds the holder and slice record by hand
(only the fields the routine reads: `kMinLengthSamples`, the manual-grid count, `nGrids` and the length). It does not
test manual grids, the cached grid, or the real value of `kMinLengthSamples` (SS-H11).

The fixed case set does tell the law apart from the obvious alternatives: with i·length/n instead of a running sum,
29 of the 307 cases would differ; with ties rounded half-up, 44 (including length 6 in 4 slices); with truncation,
269. The 999/1000 cases exercise both sides of the minimum-length check.
