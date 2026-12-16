# The screen: JUCE on X11, skins and fonts (1.60)

How the 1.60 app draws its 800 × 480 touchscreen. Labels and IDs as in the [README](README.md); the evidence is in
the [findings ledger](../../research-notes/SS-subsystems/findings-ledger.md). Static unless marked. No skin assets
are reproduced.

## The stack (SS-F20)

- The kernel frame buffer `fb0` is 800 × 480 RGB565, single-buffered, drawn by `Xfbdev`, a small X server
  (HW, [screen-capture.md](../screen-capture.md)).
- The init script `fslgnome` starts X with `startx &` (S).
- `EP085_Main_R` is an X11 client built on a modified JUCE 3.1.1. Its windows are JUCE components; repainting goes
  through JUCE's `LinuxComponentPeer` repaint manager (S).
- Screens are run by `ViewControllerManager` and `ViewDispatcher`, with about fifty `*ViewController` classes,
  the `ParameterBox*` widgets, an image server and a tiled image cache (S).
- Panel input arrives on the `UIThread` and its timer, both FIFO 99 on core 0 (HW). The JUCE message thread, which
  paints, shares core 0 with them and is preempted about 1,300 times a second (HW,
  [system-survey.md](../system-survey.md#the-application-at-run-time-threads-cores-priorities)). The redraw rate is
  not measured (SS-H06).

## Skins (SS-F21)

The look is data, not code (S, counted in the extracted 1.60 root file system):
- `/root/gui/Resource/skin16/layout/` holds 91 layout files named `LS_L_xxx`. Each is a UTF-16 CSV where a row
  names a screen element and gives its opacity in percent, then X, Y, width and height. The coordinates are in a
  1280 × 800 design space, not screen pixels.
- `picture/` holds 1,907 PNGs. Most text you see on screen seems to be drawn from these images rather than rendered
  from a font (L).
- `LS_ColorList.csv` and `LS_TextList.csv` hold colours and text entries.
- `CsvSkinParser` and `SkinDataServer` read them into the `SkinLoadable*` widgets. If a file is missing the app logs
  `Skin data not found !`.

So a new layout could in principle be made by editing CSV files and PNGs on the `gui` volume, without touching the
binary (L; not tried, and writing to the unit's flash is out of scope here). Where these files sit in flash (which
volume) is not checked here.

## Fonts (SS-F22)

From the extracted 1.60 root file system:

- One TrueType font, `decker.ttf`, registered as `CustomFont` (S).
- 18-pixel bitmap (BDF) fonts per script in `/usr/share/fonts/bdf/`: Latin (ISO 8859), simplified Chinese (GB18030),
  traditional Chinese (BIG5-HKSCS), Korean (KS X 1001) and Japanese (JIS X 0208) (S).
- JUCE's font loader is patched to accept BDF as well as TTF. Liberation fonts are also installed (S).
