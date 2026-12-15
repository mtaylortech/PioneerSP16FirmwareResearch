# Control-panel field maps (firmware 1.60)

These two tables are plain tab-separated files: one header row, then one row per field. GitHub
shows each one as a table with a **Search this file** box, so you can filter by offset, name, id
or finding number. Both open directly in a spreadsheet or in `csv`/`pandas` with a tab delimiter.

## [input-map.tsv](input-map.tsv): input record (panel to app)

- Input record (type 1), EP085_Main_R 1.60 + PANELCOM2 1.60. Wire order: u16/s16 big-endian, CRC little-endian.
- label: confirmed static (layout P-F06/P-F11, names P-F08/P-F09); emulated rows listed in docs/control-panel/input-record.md.

Explained in [../input-record.md](../input-record.md).

## [output-map.tsv](output-map.tsv): output frame (app to panel)

- Output frame (type 2) payload map, EP085_Main_R 1.60. One row per store in the producer 0x55f888.
- kind: rgb = 3 bytes per RGB LED k (c0,c1,c2); single = on bit or second bit (on&flag) of single LED k; fixed = other bytes.
- provider = class that registers for that k (0x562a24 single / 0x562a5c RGB): likely. Layout: confirmed static (P-F27).
- Fixed bytes 0x00=2, 0x77=0xAA and the CRC at 0x7C are written by the sender 0x56d040, not listed here. See docs/control-panel/output-frame.md.

Explained in [../output-frame.md](../output-frame.md).
