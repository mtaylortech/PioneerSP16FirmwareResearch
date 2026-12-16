# tools/ramwrite — guarded writes to the running SP-16 application's memory

Two small scripts that run **on the unit** (its Python 2.4, script on stdin) over the [netdbg](../netdbg/README.md)
root shell, and change the running `EP085_Main_R` through `/proc/<pid>/mem`. They never attach to the process and never
touch flash, and what they change lasts only until the application restarts. What they were used for, and the
results on a physical 1.60 unit: [docs/ramwrite.md](../../docs/ramwrite.md).

> **Read [DISCLAIMER.md](../../DISCLAIMER.md) first.** A wrong write can crash the application. Firmware 1.60 only.

| File | What it does | Guards (any failure: exit 2, nothing written) |
|---|---|---|
| [`tempo_write.py`](tempo_write.py) | Sets the project tempo through the ClockManager pending-tempo cell, which is the same path as the BPM encoder. `find` only reads. `at=<addr>` reuses an address an earlier run printed (under 1 s instead of a ~15 s heap scan) | exactly one object with the ClockManager vtable (1.60: `0x860ebc`, or `vt=`) and clamp bounds 60/220; pending cell empty; 60 ≤ BPM ≤ 220 |
| [`code_patch.py`](code_patch.py) | Replaces one aligned 4-byte word of the app's code. `check` only reads; swap the two byte arguments to revert | 4-aligned; inside the `r-x` mapping of `…/EP085_Main_R`; current bytes equal the expected original |
| [`bar_switch.py`](bar_switch.py) | Python 2.4 only. Watches the app's output frame and writes a tempo each time the pattern wraps to bar 1 (alternating A/B, the last write = restore). Needs the UIThread object (from `../netdbg/mac/out_findobj.py`) and the ClockManager address (from `tempo_write.py find`) | the same guards as `tempo_write.py` before **every** write; values 60–220; stops and restores on a failed check, an unconsumed write (1 s) or a time limit |
| [`test_ramwrite.py`](test_ramwrite.py) | Firmware-free tests: both tools run against a fake `/proc` tree (`SP16_PROC`) | `python3 -m unittest test_ramwrite` |

```
export SP16_KEY=~/.ssh/sp16_netdbg                 # your netdbg key
S=../netdbg/mac/sp16ssh
$S 'python - $(pidof EP085_Main_R) find' < tempo_write.py
$S 'python - $(pidof EP085_Main_R) 100 at=<address printed above>' < tempo_write.py
$S 'python - $(pidof EP085_Main_R) 1e2430 0520a0e1 0020a0e3 check' < code_patch.py   # the magenta-playhead site, read-only
```

Check every change independently: record the output frames with
[`../netdbg/mac/out_capture.sh`](../netdbg/mac/out_capture.sh), and look at the unit.
