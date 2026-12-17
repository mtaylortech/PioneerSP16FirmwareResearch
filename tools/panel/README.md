# tools/panel — SP-16 control-panel frames (firmware 1.60)

Host-side code for the panel protocol documented in
[docs/control-panel/](../../docs/control-panel/README.md).

| File | What it is |
|---|---|
| [`panel_frames.py`](panel_frames.py) | Encode and decode the 128-byte input record (type 1) and output frame (type 2), with CRC-16/X-25. Python 3, standard library only |
| [`test_panel_frames.py`](test_panel_frames.py) | Unit tests: the CRC check value, the button bit map, pad byte order, volume inversion, encoder deltas, the output layout, and the frames the emulator produced |
| [`verify/`](verify/README.md) | **Reference code**: the emulator scripts behind the emulated findings. Needs your own firmware; will not run as-is |

## Quickstart

```sh
cd tools/panel
python3 panel_frames.py selftest
python3 -m unittest test_panel_frames
```

```python
import panel_frames as pf

rec = pf.build_input(buttons=["PLAY"], volumes=(512, 700, 0))   # what PANELCOM2 would send
pf.parse_input(rec)["button_names"]                             # ['PLAY']
pf.parse_input(rec)["volumes_app"]                              # [511, 700, 1023]: 0x26/0x2A inverted

frame = pf.build_output(rgb={0: (69, 6, 0)}, on=[6], flag=[6])  # STEP 1 colour, k6 on with its second bit
pf.parse_output(frame)["on"]                                    # [6]
```

From the command line, give a frame as hex:

```sh
python3 panel_frames.py decode-input  01 00 08 ...      # 128 bytes
python3 panel_frames.py decode-output 02 00 00 ...
```

## What it is and is not

- The tables in `panel_frames.py` are offsets, bit positions and names: the protocol, not firmware.
  Every value is backed by a finding ID in [docs/control-panel/](../../docs/control-panel/README.md).
- It reproduces what the **1.60 application and PANELCOM2 code** expect. It was checked against the
  emulator's frames, and its decoders against over 100,000 records and the LED frames captured from
  one physical 1.60 unit ([real-unit.md](../../docs/control-panel/real-unit.md)). Output frames it built
  were sent to that unit on 2026-12-16, with the application frozen, by `tools/netdbg/mac/led_session.py`
  (the 12-step and follow-up plans; the echo test re-sealed the application's own frame with `seal`; P-F87–P-F91, [own-frames.md](../../docs/control-panel/own-frames.md)).
- Control names are the application's test-mode labels. Which physical LED each output index lights
  was found on that unit for most indices. k4 and k24 are never set by 1.60 and k25 is the USB/media
  indicator (P-F82, static); none of the three changed in the application's own frames on the unit. With our own
  frames, k24 lit the red WAKE UP LED (P-F90), `0x66` came back as input `0x3E` b0 (P-F88) and `0x6E` had no
  visible effect (P-F91); `0x67` and `0x68` were never set to 1
  ([own-frames.md](../../docs/control-panel/own-frames.md)).
- If you send frames to a real unit: byte 0 must stay below `0xF0`, or PANELCOM2 latches into update
  mode until reset ([panel-mcus.md](../../docs/control-panel/panel-mcus.md#update-mode-latch)).
  `build_output` always writes byte 0 = 2, as the stock application does.

License: MIT ([LICENSE](../../LICENSE)).
