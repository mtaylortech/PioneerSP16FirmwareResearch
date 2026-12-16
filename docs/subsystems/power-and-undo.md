# Power, standby, backlight and undo (1.60)

Labels and IDs as in the [README](README.md); the evidence is in the
[findings ledger](../../research-notes/SS-subsystems/findings-ledger.md). Everything here is **static**.

## Auto standby (SS-F28)

- `PowerManager` listens to every panel button and the volume controls. A volume control counts as touched only after
  it has moved by 4 steps, so a noisy pot does not keep the unit awake (L).
- Its thread (seen running, HW) waits up to 400 ms at a time and asks 18 sources whether anything happened in the
  last 60 s, plus one further condition. On activity it calls a routine we read as restarting the standby timer
  (L).
- The setting is `AUTO STANDBY`. When the timer runs out, the code that builds the LED frame logs
  `transition Standby! `.
- The standby delay and what standby switches off are not found yet (SS-H05). The kernel has suspend support
  configured (HW); whether standby uses it is not known.

## Backlight and screen saver (SS-F29)

Brightness is set with an `ioctl` on `/dev/backlight`. Levels 1–5 map to 0x13, 0x2c, 0x5b, 0x9e and 0xf8 (19, 44,
91, 158 and 248 out of 255); any other value gives 10, a dim level (L: used by the `SCREEN SAVER` setting).

## Undo (SS-F30)

`prj::UndoManager` keeps **one** snapshot:
- Setting an undo point copies the step data (152 bytes per step) of every track in the current scene and pattern.
- Undo pauses the sequencer, copies the steps back, restores the pattern length and tells the UI.
- An undo is only offered if the snapshot is still for the same place.

So undo is one level deep and covers the steps of one pattern: not sample edits, mixer moves or project-wide changes
(L from what the snapshot holds). Some sequencer operations opt out
(`Sequencer::setToIgnoreStepSequenceForUndo`). JUCE's own `UndoManager` is linked; whether it is used is SS-H12.
Copy, swap and undo arrived in firmware 1.40 ([version-evolution.md](../version-evolution.md)).
