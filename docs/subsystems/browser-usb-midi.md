# File browser, USB ports and MIDI devices (1.60)

How the 1.60 app finds files, uses its two USB ports and decides which MIDI devices it talks to. Labels and IDs as
in the [README](README.md); the evidence is in the
[findings ledger](../../research-notes/SS-subsystems/findings-ledger.md). Storage layout, USB storage mode and the
hidden-file rule are already in [storage.md](../storage.md) and not repeated.

## File browser (SS-F23, S)

- Top level: `Samples [INTERNAL]`, `Samples [USB]`, projects, packages and scenes.
- Roots: `/mnt/emmc` (internal) and `/media/usb1/sda1` (USB stick). Folders: `Projects`, `Scenes`, `Samples`,
  `RenderedAudio`, `System`, `LiveRec` and `System/.tmp`.
- Lists can be filtered by folder or by text and sorted either way. Sample files are matched with
  `*.wav;*.aif;*.aiff`.
- A folder with more than 1000 entries gets the message `The folder has over 1000 files/folders inside.` (the
  message is built at run time; where the count is checked was not found).
- Samples can be auditioned from the browser through a `sample preview` thread (seen running, HW) with its own
  monitor and volume settings (`PREVIEW MONITOR`, `PREVIEW VOLUME`).
- RENDER AUDIO writes into `Pattern` or `Arrangement` folders, one file per output pair
  (`S%02dP%02d_Out1_2_Master.wav`, `Out3_4`, `Out5_6`, `Out7_8`) and per track (`Track%02d.wav`) (S).

## USB-B: a device port (SS-F24)

The rear USB-B port is a USB *device* (gadget) on an Epson `s1r72v27` controller (HW, boot log). By default the
`g_midi2` gadget is loaded and the unit appears to a computer as `PIONEER DJ TSP-16 MIDI` (HW). In USB storage mode
`usb_gadget.sh` swaps it for `g_mass_storage2`, which exports the whole eMMC; the two modes are exclusive (S;
[storage.md](../storage.md) has the storage side).

## USB-A: a host port (SS-F25)

The running kernel has class-compliant USB audio and MIDI support built in (`CONFIG_SND_USB_AUDIO=y`, and
`snd-usb-audio` registers at boot) (HW). USB stick events reach the app through `UsbStorageManager` and two `/proc`
entries (S). Whether a USB MIDI keyboard on this port can play the SP-16 is not tested (SS-H03).

## Which MIDI devices the app uses (SS-F26, SS-F27)

`MidiManager`'s scan makes two passes (S):
- over the MIDI **inputs**: it notes the one whose name contains `din` (the DIN MIDI IN) and enables **every** input;
- over the MIDI **outputs**: it opens each one and marks it as USB unless its name contains `snd-din-midi`.

So the app listens to any MIDI input the kernel offers, and treats any output that is not the DIN port, the USB-B
gadget or (L) a device on the host port, as a USB MIDI output. The scan is the first method of `MidiManager`'s `IMidiDeviceManager` interface and nothing calls it directly; it is
only reached by a virtual call (SS-F33, S). When it runs, at start-up only or also on hot-plug, is still
SS-H04.

MIDI THRU is done in the kernel: the app writes 0 or 1 to `/proc/midi_through`, provided by the `midi_thru` module;
the DIN port is `/dev/din_midi` (S). The MIDI messages themselves are in
[midi-implementation.md](../midi-implementation.md).
