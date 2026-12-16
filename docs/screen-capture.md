# Screen capture from a running SP-16 (firmware 1.60, read-only)

The SP-16's screen can be copied to a PNG on your computer in about a third of a second, while the instrument runs
normally. It is one read of `/dev/fb0` over the [netdbg](upd-agent-guide/NETDBG.md) root shell: nothing is written on
the unit, no process is stopped. Together with [synthetic input](input-injection.md) and the LED output frame, it lets
an agent see what it is doing on a unit with nobody at it.

**Shown on a physical unit** (one 1.60 unit, 2026-12-15/16): the captures were checked by eye against the unit's
screen (HOME page, the track colours, TRACK 10 selected), and more than 50 grabs were taken during the injection session
of 2026-12-16 with no effect on the application. Tool: [tools/screen/](../tools/screen/README.md).

Labels: **HW** = seen on the unit, **L** = inferred.

## The display

| Fact | Label |
|---|---|
| `fb0`, named "DISP3 BG": **800 × 480, 16 bpp RGB565 little-endian** (red bits 15–11, green 10–5, blue 4–0), stride 1600 bytes, 768,000 bytes, mode `D:800x480p-60`, on the LDB (LVDS) output | HW |
| **Single buffered:** the virtual size equals the visible size (800 × 480) and the pan offset is 0,0. There is no page flipping | HW |
| `fb1`, "DISP3 FG" (overlay plane): 240 × 320 visible, 240 × 960 virtual (3 pages), no mode set, all bytes zero: **unused** | HW |
| The application is an X11 client of `Xfbdev` (about 0.25 % CPU averaged over 6.5 h of uptime), and `Xfbdev` draws straight into `fb0` | HW (process list, mappings) / L |
| No other display exists on the board (only `fb0` and `fb1`). Pad and button LEDs go through the panel MCUs over SPI ([control-panel/](control-panel/README.md)), not a framebuffer | HW / L |
| The touchscreen over the LCD is read through the panel record, fields `0x2C`/`0x2E` ([input-injection.md](input-injection.md#5-the-touchscreen)) | HW |

## How a grab works

[`fbgrab.py`](../tools/screen/fbgrab.py) runs one SSH command on the unit that prints six lines from
`/sys/class/graphics/fb0/` (`virtual_size`, `stride`, `pan`, `bits_per_pixel`, `mode`, `name`) and then
`cat /dev/fb0`. On the computer it crops the visible page at the pan offset, expands RGB565 to 8-bit RGB by bit
replication, and writes a PNG with `zlib` (no imaging library needed). It reads the geometry every time, so a change
of mode or panning would still be cropped correctly.

It keeps an SSH ControlMaster connection open for 60 s, so repeated grabs skip the handshake.

| Timing (HW) | Value |
|---|---|
| Fetch, first grab (with SSH handshake) | about 0.53 s |
| Fetch, on the shared connection | about 0.21 s |
| Conversion to PNG on the computer | about 0.15 s |
| A grab, end to end | about 0.7 s cold, 0.35 s warm |

**Torn frames (L).** There is one buffer and no vsync handshake, so a grab taken while the application redraws can
show part of the old page and part of the new one. A grab 0.16 s after a tap on the MIXER icon showed the page
half drawn (HW). Wait about 0.6 s after an action before grabbing, and grab again if a picture looks torn.
Grabs of the same page are byte-identical while nothing redraws, but after the page has been redrawn (for example
HOME → MIXER → HOME) about 60 anti-aliased text pixels differed by one RGB565 step from the first grab (HW). Compare
screens with a small tolerance.

The SSH control socket is `/tmp/sp16-ssh-%C`: a Unix socket path must stay under about 104 bytes, and the macOS
per-user temporary directory is too long for it (the first published version failed there).

## Using it

```sh
cd tools/screen
export SP16_KEY=~/.ssh/sp16_netdbg            # your netdbg key; SP16_HOST defaults to 10.16.16.2
python3 fbgrab.py                             # -> captures/sp16-fb0-<time>.png
python3 fbgrab.py -o shot.png
python3 fbgrab.py --count 10 --interval 1     # a series
python3 fbgrab.py --fb 1                      # the overlay plane (blank on 1.60)
python3 fbgrab.py --raw dump.raw              # also keep the raw RGB565 bytes
```

From Python (as [`tools/inject/inject.py`](../tools/inject/inject.py) does):

```python
import fbgrab
g = fbgrab.grab(0)                                 # dict: data, w, h, stride, px, py, bpp, mode, name
fbgrab.write_png("x.png", g["w"], g["h"], fbgrab.to_rgb(g))
```

Captures are pictures of your own projects; the ones taken in this research are not published
([CONTRIBUTING.md](../CONTRIBUTING.md)).
