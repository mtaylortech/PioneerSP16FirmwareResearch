# Subsystems: open questions (firmware 1.60)

Open questions from the 2026-12-16 subsystems session ([findings-ledger.md](findings-ledger.md),
[docs/subsystems/](../../docs/subsystems/README.md)). Each row says what is known, the label of that evidence, and
the test that would settle it. **Unit** tests below need someone at the unit; most are reads or a recording, and none
writes to flash.

| ID | Question | What is known | Next test |
|---|---|---|---|
| SS-H01 | What scale, shift and error-feedback setting does the master DAC converter use? | The writer's per-channel record and both modes are known (SS-F06, S). The values are set at run time. | Static: find the writer of device+`0x28` records (the JUCE `ALSADevice` constructor path from `open` `0x590320`). Or, on a unit, a read-only memory read of the records. |
| SS-H02 | Which rear jack does each AK4458 slot pair (0/1 … 6/7) reach? | Master pair → slots 6/7 (SS-F04, S). | Unit: play a tone on one output assignment at a time and listen or record on each jack. |
| SS-H03 | Does a class-compliant USB MIDI keyboard on the USB-A host port play the SP-16? | The kernel has `snd-usb-audio` (SS-F25, HW), and the app enables every MIDI input it finds and classes any non-DIN output as USB (SS-F26, S). | Unit: plug a keyboard, read `/proc/asound/cards` and the MIDI input, play a pad note. |
| SS-H04 | When does `MidiManager` rescan devices? | The scan itself is known (SS-F26, S). | Static: find who calls vtable `0x847270` slot 10, and whether a USB notification reaches it. |
| SS-H05 | How long is AUTO STANDBY, and what does standby turn off? | The 400 ms activity watch and 60 s window (SS-F28, S). | Static: follow the standby timer `0x69bf5c` and the setting's enum. Unit: time it. |
| SS-H06 | How often does the UI redraw, and what limits it? | JUCE X11 peer with a repaint manager (SS-F20, S). | Unit: read the `Xfbdev` and message-thread CPU and context-switch rates while a page animates (read-only `/proc`). |
| SS-H07 | What does `AutoBpmDetector` drive? | It sits in the MTU on inputs 0/1 (SS-F09, S). | Static: decompile its `processBlock` and find who reads its result. |
| SS-H08 | Does the input `PhaseInverter` invert unconditionally? | **Answered statically:** its process routine multiplies both channels by −1.0 with no condition, and the constructor always creates it (SS-F08, S). | To upgrade to E: emulate `0x1ad590` with DC on each channel (effects H095's test). |
| SS-H09 | Which sample-rate converter does import use for files that are not 44.1 kHz? | Two SRC families are linked (SS-F19, S). | Shared with the sample-player A-H014. |
| SS-H10 | How much memory may live sampling and import use? | Both have a "memory is full" refusal; import also refuses samples over 64 s (SS-F15, SS-F19, S). | Static: find the code that raises those entries of the warning-message table built at `0x6b838`. |
| SS-H11 | What is `kMinLengthSamples`? | It is read from the `SliceGridHolder` at +`0x14` (SS-F16, S). | Static: find the holder's constructor. Unit: a read-only memory read. |
| SS-H12 | Is `juce::UndoManager` used anywhere? | `prj::UndoManager` is one pattern-step snapshot (SS-F30, S). | Static: cross-reference `juce::UndoManager`'s vtable. |
| SS-H13 | What are the AudioWorker RC3/RC4 threads doing in renderer mode? | Named for the renderer mode (SS-F10, S); not running in the survey (HW). | Unit: list threads during a RENDER AUDIO job (read-only `/proc`). |
| SS-H14 | How does the DJS-1000 firmware differ in code? | Public feature differences only (SS-F31, P). | Needs a DJS-1000 firmware image; none is held. |
