# tools/screen — copy the SP-16's screen to a PNG (read-only)

[`fbgrab.py`](fbgrab.py) reads `/dev/fb0` of a running SP-16 over the [netdbg](../netdbg/README.md) root shell and
writes a PNG on your computer. It only reads (`cat` of the framebuffer and of six sysfs files); nothing on the unit
changes. A grab takes about 0.35 s on an open connection. Facts about the display, timings and caveats:
[docs/screen-capture.md](../../docs/screen-capture.md).

| File | What it does |
|---|---|
| [`fbgrab.py`](fbgrab.py) | Grab `fb0` (or `--fb 1`, the unused overlay), crop at the pan offset, RGB565 → 8-bit RGB, write PNG with `zlib`. Python 3, standard library only. Also importable: `grab()`, `parse()`, `to_rgb()`, `write_png()` |
| [`test_fbgrab.py`](test_fbgrab.py) | Firmware-free tests: parsing, colour expansion, cropping, PNG output, and that the fetch command only reads: `python3 -m unittest test_fbgrab` |

```sh
export SP16_KEY=~/.ssh/sp16_netdbg       # your netdbg key; SP16_HOST defaults to 10.16.16.2
python3 fbgrab.py                        # -> captures/sp16-fb0-<time>.png
python3 fbgrab.py -o shot.png
python3 fbgrab.py --count 10 --interval 1
```

It keeps one SSH connection open for 60 s (an OpenSSH ControlMaster socket in your temporary directory), so repeated
grabs skip the handshake. The display is single buffered with no vsync handshake: a grab during a redraw can show a
half-drawn page, so wait about 0.6 s after an action and grab again if needed.

Screenshots show your own projects: keep them out of this repository ([CONTRIBUTING.md](../../CONTRIBUTING.md)).

License: MIT ([LICENSE](../../LICENSE)).
