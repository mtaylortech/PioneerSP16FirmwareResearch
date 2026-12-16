# tools/inject — press buttons, turn encoders and tap the touchscreen of a running SP-16 (1.60, RAM only)

A computer drives the control panel of a running stock 1.60 SP-16 over the [netdbg](../netdbg/README.md) root shell:
buttons, encoders, pads, the three knobs in the panel record, and the **touchscreen**. The real panel keeps working.
It works by replacing one instruction of the running application (`0x56dcc4`) with a branch to a 248-byte trampoline,
both written through `/proc/<pid>/mem`; nothing is flashed and no file changes, and an application restart or a power
cycle removes it. Design, bytes, guards, timings and evidence: [docs/input-injection.md](../../docs/input-injection.md).
The step-by-step for an agent: [NETDBG.md → Driving a unit hands-off](../../docs/upd-agent-guide/NETDBG.md#driving-a-unit-hands-off).

> **Read [DISCLAIMER.md](../../DISCLAIMER.md) first.** A synthetic press is a real press: it can save, delete, change
> settings or reach the update functions exactly as a finger can. Plan how to undo every change before you make it.
> Firmware **1.60** only: the agent compares every byte it replaces and refuses anything else.

| File | Runs on | What it does |
|---|---|---|
| [`inject.py`](inject.py) | your computer (Python 3) | `Injector`: copies the agent to the unit's `/tmp`, installs, and gives `press/hold/release(name)`, `pad(n, velocity)`, `encoder(id, detents)`, `knob(name, value)`, `knob_release(name)`, `touch(px, py)`, `grab(path)`, `leds()`, `tx_frame()`, `rx_raw()`, `touch_params()`, `status()`, `state()`. Reverts on exit, Ctrl-C, SIGTERM/SIGHUP. Also a CLI |
| [`do.py`](do.py) | your computer | Runs a sequence of actions in one install/revert cycle and logs it (`tap:`, `wait:`, `grab:`, `press:`, `hold:`, `release:`, `enc:`, `pad:`, `leds:`) |
| [`agent.py`](agent.py) | the unit (its Python 2.4; Python 3 for the tests) | Holds `/proc/<pid>/mem` and takes one-line commands: guarded `INSTALL`, `REVERT`, data-area `W`, `R`, `STATE`, `STATUS`. Reverts by itself when its stdin closes (host died, link dropped); disarms after 60 s idle |
| [`cave.s`](cave.s) | — | The trampoline (ARM mode): calls the real converter (CRC and type check), then applies a byte mask/value to the converted record and one-shot encoder deltas |
| [`patch.json`](patch.json) | — | Every write with its expected original: hook `3bfdffeb` → `cde717eb`, the trampoline bytes, the data area and its layout. The trampoline's original bytes are **not** stored: the agent reads them from the unit's own executable |
| [`build_cave.py`](build_cave.py) | your computer | Re-assembles `cave.s` (`clang -target armv7a-none-eabi`) and writes or `--check`s `patch.json`; with `--app` it checks your own 1.60 `EP085_Main_R` (SHA-256) |
| [`test_inject.py`](test_inject.py) | your computer | Firmware-free tests: the agent against a fake `/proc` (guards, install/revert bytes, write limits, revert on EOF), `patch.json` consistency and re-assembly, names and the touch mapping. `python3 -m unittest test_inject` |

## Quickstart

```sh
export SP16_KEY=~/.ssh/sp16_netdbg                  # your netdbg key; SP16_HOST defaults to 10.16.16.2
cd tools/inject
python3 inject.py state                             # writes nothing to the app: expect "clean orig orig zero"
python3 inject.py press HOME                        # install, press, revert
python3 inject.py touch 600 60                      # tap a screen pixel (800x480, origin top left)
python3 inject.py encoder 3 +1
python3 do.py --out run1 tap:600,60 wait:0.6 grab:mixer press:HOME wait:0.5 grab:home
```

```python
from inject import Injector
with Injector() as sp:                 # guarded install (disarmed until the first action)
    sp.press("HOME")                   # names from docs/control-panel/data/input-map.tsv: test-mode label,
                                       # panel name or kN ("FAVORITE" = "HOME" = "k1")
    sp.hold("SHIFT"); sp.encoder(3, +1); sp.release("SHIFT")     # SHIFT + one detent of encoder 3
    sp.press("SHIFT", "PATTERN")       # two keys together
    sp.pad(1, 600)                     # pad 1-16, raw pressure 60-1023 (the app applies the pad calibration)
    sp.knob("MAIN OUT", 512); sp.knob_release("MAIN OUT")       # override; jumps back to the real knob on release
    sp.touch(600, 60)                  # one tap at a pixel
    sp.grab("x.png"); print(sp.leds()["on"])                    # screen and decoded LED frame
```

## Notes

- **Encoders** are delivered exactly once per call, by adjusting the application's own "previous" counter, so there is
  no reverse step when the injection ends and the real encoders keep working.
- **Touch:** `touch()` converts a pixel to raw values with the calibration read from the live `UITouchPanel` object
  (`touch_params()`); the outermost pixels (about x < 18 or > 782, y < 7 or > 456 on the measured unit) are outside the
  valid raw range and refused.
- **Not covered:** the touch strip (its own device, `/dev/cdc_spi2.0`) and the low-pass knobs (not in the record).
- The agent's guards: the pid is `…/EP085_Main_R`; the hook and the trampoline are in its `r-x` mapping and the data
  area in an `rw` mapping; hook = `3bfdffeb`, trampoline area = the executable's bytes, data area all zero; otherwise
  nothing is written. Data-area writes are refused outside the area and while not installed.
- The version run on the unit differed only in where it got the trampoline's original bytes (a file next to the script
  instead of the executable) and in Python 2-only syntax. The published tools, exactly as here, were then run once on the
  same unit (2026-12-16) following the hands-off steps: install, 335 records/s disarmed with the LED frame unchanged,
  a tap on MIXER and HOME with grabs, revert to `clean orig orig zero`, same pid and 32 threads, LED frame byte-identical
  to the start.

License: MIT ([LICENSE](../../LICENSE)).
