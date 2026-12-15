# Control-panel hypothesis ledger (firmware 1.60) — scrubbed research notes

> **Editor's note.** The research loop's hypothesis ledger at its end (P-H00–P-H17), with each hypothesis's
> success criteria, the deliberately failing case it had to catch, and the result of every cycle that worked
> on it, including the inconclusive ones. Edits as in [`findings-ledger.md`](findings-ledger.md), logged in
> [`EDIT-LOG.md`](EDIT-LOG.md). "README step A–G" refers to the research project's own plan (not published):
> A transport, B input map, C output and MCU side, D PANELCOM1, E emulated checks, F MCU emulation,
> G a physical unit (never done in the loop; partly done on 2026-12-15, see below). "Owner" is the project owner, who approved each emulator run and every
> change of direction. Statuses: confirmed / done (inventory) / deferred.

Status: open / in-progress / confirmed / refuted / deferred / blocked (owner).
Kind: `claim` = result goes to FINDINGS_LEDGER, critic required. `inventory` = map or list, output to [symbols/panel-functions-1.60.csv](../../symbols/panel-functions-1.60.csv)
or docs/ as likely/guess, critic skipped. README steps refer to the project README (not published) section 3.
Another session worked README steps A–E in the earlier static notes (not published) on 2026-12-12; P-H00 imports that before anything is redone.

### P-H00 — Import the other session's results [done (inventory)]
Kind: inventory · Depends on: — · README: all
Read the project README (not published) and every file in the earlier static notes (not published) (read-only). For each of P-H01–P-H11 write, in
the import notes (not published): what is already established, its evidence path, and whether it was independently
checked. Then set each hypothesis to: unchanged; `open` with a note "criteria met by import, critic only" (the next
cycle runs the critic on the imported evidence instead of redoing the work); or narrowed.
Success: every P-H01–P-H11 has a line; every "met by import" line cites a file in the earlier static notes (not published) that contains the
evidence itself (not only a summary of it). Failing case: a claim with no evidence file is marked "not met".
Result 2026-12-12: imported to the import notes (not published); no P-H01–P-H11 fully met by import; 12 claims rejected/downgraded; the earlier static notes (not published) data addresses may be file offsets (+0x8000 to VA). Evidence: cycle `H00-import-findings-160-20261212`.

### P-H01 — The app sends panel output with SUBUCOM_IOC_MESSAGE on /dev/subucom_spi0.1 [confirmed]
Kind: claim · Depends on: P-H00 · README: step A, unknown 3
Criteria: (1) every `ioctl@PLT` (0x11680) and `write@PLT` call whose fd comes from `[PanelMicon+4]` listed with
its recovered request number, computed values included; (2) either a site with `_IOW('p',0,n*16)` (n=1 →
0x40107000) and the buffer it passes, or a demonstrated absence; (3) alternative explanations tested: (b) output
via `/dev/cdc_spi2.0` or `gpiodrv`, (c) no app output (LEDs driven by the MCU from input alone).
Failing case: the search finds a planted computed request number in a scratch copy, or a known
0x40017001 site, so a "no hits" result means something.
Import note (P-H00): narrowed. Send site 0x3851b4 (`0x40107000`, struct 0/0/1) imported and REA spot-checked (likely). Still to do: all ioctl/write sites on `[PanelMicon+4]` incl. ctor setup 0x384c00–0x384d50, alternatives (b)/(c), failing case. See the import notes (not published).
Result 2026-12-12: CONFIRMED (critic, static-source) — sole output site ioctl 0x40107000 at 0x3851e0 on [PanelMicon+4]=spi0.1 fd; 23 ioctl/0 write sites on that fd; buffer = 128-byte UIThread frame; alternatives (b)(c)(d) ruled out → P-F01–P-F05. Evidence: cycle `H01-app-output-transport-160-20261212`.

### P-H02 — Timer-mode setup owners [done (inventory)]
Kind: inventory · Depends on: P-H00 · README: step A
List the six timer-status ioctl sites at 0x37c7a0–0x37d128 and the nearby interval / rx-bytes setters: owning
class (RTTI/vtable), device path opened, values set. Output: [symbols/panel-functions-1.60.csv](../../symbols/panel-functions-1.60.csv) rows (likely).
Import note (P-H00): unchanged (findings give prose only).
Result 2026-12-12: INVENTORY — range is file offsets (VA 0x3847a0–0x385128); 12 timer-status sites in 6 functions: PanelMicon start/stop 0x385030/0x3850dc + dtors 0x384a90/0x384b4c (vtable 0x8b5e88, RTTI), Cdc (/dev/cdc_spi2.0) start/stop 0x384784/0x384830; UIThread starts/stops both together; 6 uncalled setters guess. [symbols/panel-functions-1.60.csv](../../symbols/panel-functions-1.60.csv) rows (likely/guess). Evidence: cycle `H02-timer-setup-owners-160-20261212`.

### P-H03 — Type-1 record consumer map [done (inventory)]
Kind: inventory · Depends on: P-H00 · README: step B, unknown 1
From the type-1 converter, each normalised field → listener → UI action name. Output: [docs/control-panel/input-record.md](../../docs/control-panel/input-record.md), one
row per field (offset, width, transform such as `1023 − v`, consumer, action, confidence). Fields with no consumer
are listed as such.
Import note (P-H00): narrowed. Field→handler map imported (../findings app file l.56–83, converter 0x56d1b8). Still to do: re-verify handler addresses, listener → UI action names, byte 0x01 bits 0–1.
Result 2026-12-12: INVENTORY — [docs/control-panel/input-record.md](../../docs/control-panel/input-record.md) (0x00–0x7F, likely/guess). Path UIThread 0x56d8dc read → converter 0x56d1b8 (BE→LE, 1023−v on 0x26/0x2A, CRC 0x00–0x7B vs LE @0x7C, type 1) → UIInputManager slot2 0x55603c → walker 0x55767c → 37 UIButton/3 UIVolume/16 UIPad/UITouchPanel/7 UIRotaryEncoder/UIHardMuteStatus (RTTI). Import corrected: 0x3F–0x5E is pad second value (0x55b730), 0x01 b1 = encoder push, objects +0xcf4/+0xfcc; unread: 0x01 b0, 0x05 b7, 0x3E b1–7, 0x5F–0x7B, 0x7E–0x7F. Per-index physical names open (next: addButtonObserver 0x556154, 193 callers). Evidence: cycle `H03-type1-consumer-map-160-20261212`.

### P-H04 — Input-field meanings for the button, pad and encoder blocks [confirmed]
Kind: claim · Depends on: P-H03 · README: step B, unknown 1
Criteria: flags 0x01–0x05 are button bitfields, halfwords 0x06–0x25 are pad values, 0x30–0x3B encoders (or the
refuting layout), each tied to a named action by a traced code path. Alternative tested: the block is a
calibration or status area rather than live input. Failing case: a mis-assigned offset in the map is caught by the
trace.
Import note (P-H00): unchanged, but both findings put seven encoders at 0x30–0x3D (0x3C push encoder), not 0x30–0x3B; the criterion should test 0x30–0x3D.
Result 2026-12-12: CONFIRMED (critic, static-source) P-F06–P-F10 — layout 0x01–0x05 buttons / 0x06–0x25 + 0x3F–0x5E pads / 0x26–0x2A volumes / 0x30–0x3D encoders; live per-frame input (calibration alternative refuted); 36/37 buttons, 16 pads, 7 encoders, 3 volumes named from TestModeController labels + observer registrations; k14 (0x05 b4) unnamed. Evidence: cycle `H04-field-meanings-160-20261212`.

### P-H05 — PANELCOM2 normal-mode SPI receive and report-fill routines [done]
Kind: inventory · Depends on: P-H00 · README: step C, unknown 4
Locate in PANELCOM2 app code (0xC0000–0xF0000): the SPI receive ISR's normal-mode dispatch, the routine that
fills the 128-byte transmit report, and the scan loop. Output: [symbols/panel-functions-1.60.csv](../../symbols/panel-functions-1.60.csv) rows (likely), entry points only.
Import note (P-H00): narrowed. Imported candidates 0xc2408 (fill), 0xc2a56 (DMA setup), 0xc1070 (CRC), ~0xc2ec0 (post-exchange): verify them; still to find: receive ISR entry, scan loop, exact post-exchange entry.
Result 2026-12-12: INVENTORY (static-source, likely/guess, critic skipped) — app vector table at INTB 0xC0000: host Rx = DMA1 ISR vec 12 0xc2e56 (byte0 ≥0xF0 → command latch 0x137F; else fill 0xc2408 + CRC 0xc1070 check + copy Rx 0xF54→0x1156, re-arm 0xc2a56); scan in Timer A0 ISR vec 21 0xc3982 (keys 0xc191c, A/D 0xc097e, encoders 0xc12f0/0xc14a0); PANELCOM1 link ISR vec 42 0xc313e; imported ~0xc2ec0 is not an instruction start. 20 [symbols/panel-functions-1.60.csv](../../symbols/panel-functions-1.60.csv) rows. REA cannot load M16C; local Ghidra 12.1.4 headless used. Evidence: cycle `H05-pc2-rx-fill-scan-160-20261212`.

### P-H06 — PANELCOM2 report layout matches the app decoder [confirmed]
Kind: claim · Depends on: P-H03, P-H05 · README: step C, unknowns 1–2
Criteria: every field the app reads (P-H03) is written by PANELCOM2 at the same offset from a named scan source;
record types other than 0/1 that the MCU can emit are listed with their trigger. Alternative: PANELCOM1 fills some
fields and PANELCOM2 relays them. Failing case: a deliberately shifted offset fails the cross-check.
Import note (P-H00): narrowed. Offset→RAM-source table for 0xc2408 imported (MCU file l.22–36). Still to do: name scan sources, other byte-0 values, shifted-offset failing case.
Result 2026-12-12: CONFIRMED (static-source) P-F11–P-F13 — layout join 85 fields 0 mismatches (pads = A/D max-hold 0x06+2i / min-hold 0x3F+2i, all u16 BE, offset 0 = Tx 0x1056); relayed from PANELCOM1 only 0x05 b4/b5 + 0x3E (0x05 b6 both); normal mode sends only type 1. C2 (CRC agreement) INCONCLUSIVE → likely: code-determined parts match X-25, but the M16C CRC unit's polynomial/bit order is not in code (needs the MCU hardware manual). Evidence: cycle `H06-pc2-report-layout-160-20261212`.

### P-H07 — What PANELCOM2 does with incoming frames [confirmed]
Kind: claim · Depends on: P-H01, P-H05 · README: step C, unknowns 3–4
Criteria: the byte-0 dispatch for frames from the app in normal mode, and for each value the effect (LED/port
writes, display, relay to PANELCOM1). Alternative: normal-mode incoming frames are ignored, so LEDs follow input.
Failing case: an unhandled byte-0 value is shown to take the default path.
Import note (P-H00): narrowed. Imported claim: CRC check then copy 128 B to 0x1156, relay to PANELCOM1 via DMA2 src 0x1157 (no code sites). Still to do: byte-0 dispatch or proof of unconditional copy, 0x1156 → port writes, DMA2 relay site.
Result 2026-12-12: CONFIRMED (static-source) P-F14–P-F18 — byte-0 test only "< 0xF0" (0x00–0xEF data; copy gated by CRC + light show over); latch 0x137F sticky; command values F0 01 / F7 01 / byte1=0 / FE–FF listed; PANELCOM2 uses no byte locally, relays all 128 B to PANELCOM1 (CPU byte 0 + DMA2 0x1157→0x25A; link started by state 1 substate 10). C6 partial: CRC framing agrees, app byte-0 producer [UIThread+0x328] unresolved → P-H13. Round 2 settled C5 (search blind to unlisted code until raw scan + ranges added). Evidence: cycle `H07-pc2-rx-dispatch-160-20261212`.

### P-H08 — PANELCOM1 report path and the second receive path at 0xc43d3 [done (inventory)]
Kind: inventory · Depends on: P-H05 · README: step D
Same as P-H05 for PANELCOM1, plus what 0xc43d3 receives and from whom. Output: [symbols/panel-functions-1.60.csv](../../symbols/panel-functions-1.60.csv) rows (likely).
Import note (P-H00): narrowed. Imported PANELCOM1 DMA buffers, rotation 0xc3e5c, unpack 0xc1390. 0xc43d3 not in the earlier static notes (not published) (README via P-H15 only). Still to do: report-fill/scan entries, 0xc43d3, link frame types 1/2/3.
P-H07 note: PANELCOM1 receives the whole 128-B app frame relayed by PANELCOM2 (link Tx 0x25A; light-show frames with byte0 = 2 at start-up; F7 01 hand-off word) — PANELCOM1's receive of that frame (and any LED/display port writes from it) belongs here.
Result (cycle 9, inventory, likely/guess): vectors 12/42/21/14/6; 0xc43d3 = F7 01 branch inside link-Rx ISR 0xc437a (DMA3 0x25E→0x1C4E 128 B, peer PANELCOM2); Rx used locally (0xc51c2 type 2/3 → arrays 0x1F5E–0x1FFE → TA0 port drivers; [0x66] → P7.5 + Tx [2]); link Tx 0x1D50 header 0xc403a ([1] keys 0x1487–9 from 0xc1a34, [2]=0x20BE, [0x7E..0x7F] ROM 0xc0958); rotation 0xc3e5c verified but armed on U0 (0x248), not the link; 0xc1390 is an Rx reader. [symbols/panel-functions-1.60.csv](../../symbols/panel-functions-1.60.csv) rows P-H08; [docs/control-panel/panel-mcus.md](../../docs/control-panel/panel-mcus.md). Encoder/rotation-key writers not found.

### P-H09 — How PANELCOM1 input reaches the app [confirmed]
Kind: claim · Depends on: P-H06, P-H08 · README: step D, unknown 4
Criteria: the path from PANELCOM1 scan to a record the app reads (relay through PANELCOM2, or another channel),
with both ends traced. Alternative: the app never sees PANELCOM1 input (spi0.0 is unused by the app). Failing case:
a field claimed to be relayed is shown in the PANELCOM2 fill routine.
Import note (P-H00): narrowed. Only PANELCOM2 end imported (0x05 b4–6, 0x3E, 0x78–0x79 from PANELCOM1 link buffer 0x1256). Still to do: PANELCOM1 producer end.
P-H08 note: PANELCOM1 producer end located (C0 rows: 0xc403a, 0xc1a34, 0xc4158/0xc41d2, 0xc437a). Link Tx [1] b0/b1/b2 = debounced P1 b5–7 (0x1487/0x1489/0x1488), [2] = 0x20BE (echo of app frame [0x66]), [0x7E..0x7F] = ROM constant 0xc0958 → app record 0x78–0x79 possibly constant. Reconcile PANELCOM2 link buffer: 0x11D8 (P-F12/P-F16) vs imported 0x1256.

Result (cycle 10): CONFIRMED P-F19–P-F24 — P1.7/P1.5/P1.6 → link [1] b0–b2 → PANELCOM2 → report 0x05 b4–b6 (k14, ACTIVE, USB STOP); 0x3E b0 = echo of app frame [0x66]; 0x78–0x79 = constant 66 04; 0x1256 = Rx+0x7E. Open (inventory): app use of 0x78–0x7B; /dev/ttymxc1 use → P-H14.

### P-H10 — Emulated transport check with Tx capture [confirmed] (approved by owner 2026-12-13, after P-H13)
Kind: claim · Depends on: P-H01 · README: step E · **Needs the owner's go-ahead for a live emulator run.**
Criteria: the queued-panel adapter with Tx capture of SUBUCOM_IOC_MESSAGE, 1.60 app to HOME/MIXER, one checksum-valid
type-0 record accepted, a bad-CRC twin rejected, and any Tx frame the app sends captured and matched to P-H01.
Scope: emulated-runtime only.
Import note (P-H00): unchanged. Other session's function-level Unicorn run (likely, emulated) shows converter 0x56d1b8 accepts only type 1; a CRC-valid type 0 passes CRC but returns 0, so "type-0 record accepted" should read "passes CRC".
Cycle 12 (2026-12-13): STOP at preflight, not tested. Unicorn SIGILL at first reg_read inside the session sandbox (`preflight.txt` in cycle `H10-emulated-transport-160-20261213`); criteria C0–C5 written there for resumption. Owner answered (a), sandbox exclusion.
Cycle 13 (2026-12-13): STOP at preflight again, not tested. The exclusion is not in effect: the interpreter is still sandboxed (sandbox_check=1) and Unicorn hits SIGILL at reg_read; settings has allowUnsandboxedCommands=false (cause = guess). `preflight.txt` in cycle `H10-emulated-transport-r2-160-20261213`. INCONCLUSIVE twice; owner question open.
Result (cycle 14, 2026-12-13): CONFIRMED P-F30–P-F34 (C0 static; C1–C5 emulated-runtime). Tx 128 B frames byte0=2/0xAA@0x77/X-25 captured at the ioctl boundary from [UIThread+0xe0]; Rx CRC check inside converter 0x56d1b8 (covers 0x00–0x7B, LE); setup needs a never-readable /dev/cdc_spi2.0 stub. cycle `H10-emulated-transport-r3-160-20261213`.

### P-H11 — Emulated input mapping [confirmed] (approved by owner 2026-12-13, after P-H13)
Kind: claim · Depends on: P-H04, P-H10 · README: step E
Criteria: chosen type-1 records from P-H04 produce the predicted UI action; a one-field-shifted record does not.
Import note (P-H00): unchanged.
Result (cycle 15, 2026-12-13): CONFIRMED P-F35–P-F39 (C0 static; C1–C5 emulated-runtime). Buttons 6/9/13/15/21, pads 0/3, volumes 0/1 (1023−v on id 0), encoders 1/3 land on the P-F06/P-F09 controls with named observers; shifted twins hit neighbours; bad CRC rejected. Observers register ~84–87 s (narrow, load-dependent window). cycle `H11-emulated-input-map-160-20261213`.

### P-H12 — M16C emulation of the panel MCUs [deferred]
Kind: claim · Depends on: P-H07, P-H09, P-H10 · README: step F
Only if P-H05–P-H09 leave gaps that static analysis can't close. Large; owner decides.

### P-H13 — Who writes byte 0 (and the payload) of the app's panel frame [confirmed]
Kind: claim · Depends on: P-H01, P-H07 · README: step C
Criteria: resolve the object at UIThread+0x328 and its vtable slot 2 (producer called at 0x56d094 in 0x56d040); list
byte-0 values and payload offsets it writes in normal operation. Alternative: byte 0 stays 0 from the memset.
Failing case: a frame path claimed to write ≥0xF0 is shown (would latch PANELCOM2, P-F14). From P-H07 C6 (P-F18 partial).
P-H08 note: PANELCOM1 updates its port-driver arrays only for relayed frames with [0]==2 or 3 (0xc51c2) and drives P7.5 from [0x66] when [0]==2 (0xc54e8) — byte-0 values the app writes decide whether any LED/port path runs.

Result (cycle 11, 2026-12-13): CONFIRMED P-F25–P-F29 — +0x328 = UIOutputManager, producer 0x55f888 writes byte 0 = 2 always (never ≥0xF0, no zero frame sent); payload map matches import with 0x66/0x68/0x6E/0xAA@0x77 corrections; RenderAudioJob only clears LEDs; PANELCOM1 [0]==2 branch + P7.5 from [0x66]. Open: class of element mgr+0x1c (guess hard-mute). Evidence: cycle `H13-app-frame-producer-160-20261213`.

### P-H14 — App-side loose ends of the input record and other channels [confirmed] (owner 2026-12-14)
Kind: claim · Depends on: P-H04, P-H09 · README: step D
Criteria: (a) every load of record offsets 0x78–0x7B in the UIInputInterceptor filters (impl+0x1030 list) and every
reader of impl+0xa0..0xa3 / converter out+0x78..0x7b, reached from 0x56dd00/0x55767c; (b) what the app does with
/dev/ttymxc1 (refs near VA 0x542148–0x542544) and /dev/din_midi. Alternative: 0x78–0x7B are CRC/padding only and
ttymxc1 is a test-mode serial port unrelated to the panel. Failing case: a planted load of record+0x78 is found.
From P-H09 C3/C6 critic (P-F21, P-F24).

Result cycle 21 (2026-12-14): CONFIRMED (critic) — P-F51–P-F55. Record 0x78–0x7B has no app reader beyond the raw-buffer CRC
and the converter's 0x78/79→0x7A/7B copy; /dev/ttymxc1 = test-mode DeviceTestPage loopback (00 55 AA FF); /dev/din_midi =
MIDI realtime/SPP ioctl codes only. Neither touches the panel path. Evidence: cycle `H14-app-loose-ends-160-20261214`.

### P-H15 — Emulated output map: a UI action produces the predicted bytes in the Tx frame [confirmed] (owner 2026-12-13)
Kind: claim · Depends on: P-H10, P-H11, P-H13 · Gate P3 · Emulated-runtime only, reusing the P-H10/P-H11 harness (P-F31, P-F35).
Criteria: (C0) re-derive the P-F27 payload-map rows used. (C1) a neutral baseline run: the Tx payload stays constant
across frames once the app is idle. (C2) for at least three distinct triggers injected as type-1 records (e.g. a
button that lights its own LED, a pad hit, a mode/view change), the Tx frame changes in exactly the payload bytes
the P-F27 map predicts for that control, with the predicted values, and returns as predicted on release where
applicable. (C3) alternative ruled out: the change is driven by the timer/animation alone (same run without the
trigger shows no such change in that window). (C4) failing case: a one-field-shifted trigger (P-H11 style) changes the
neighbour's predicted bytes, not the original's. Note: input observers register only ~84–87 s into a run, so
stimuli go after that or the run limit is raised.
Result cycle 16 (2026-12-13): INCONCLUSIVE (1st). C0, C1, C3, C4 confirmed (P-F40, P-F41, P-F43); C2 partial: only two
RibbonController buttons (10 latch, 11 mode cycle) change the Tx frame as predicted (P-F42); PLAY, pad 0, STEP 1, button 15
change no output in emulation (cause open). Still needs a third trigger of another control type; the reconciler must
enforce "no other byte changes". Experiment: cycle `H15-emulated-output-map-160-20261213`.
Result cycle 17 (2026-12-13): CONFIRMED. Third trigger: button 2 (TRACK) → PadController [+0x380] → k0 → Tx 0x6a b4
toggle, blind static prediction, strict EXTRA-checking reconciler, matched control, twins/bad CRC caught (P-F44–P-F46).
With P-F42: 3 triggers on 2 controllers. Experiment: cycle `H15-emulated-output-map-r2-160-20261213`.

### P-H16 — What state gates the dead output bits (PLAY, pads, STEP, button 15) [done (inventory)] (owner 2026-12-14)
Kind: inventory · Depends on: P-H13, P-H15 · Static only.
For each control that changed no Tx output under the P-H10/P-H11 harness (PLAY, pads, STEP, button 15; P-F41–P-F45 notes):
the P-F27 payload rows (k/byte/bit) it should drive, the provider function for each row, and the exact state each
provider reads (object + offset, e.g. transport/sequencer/audio-engine flags) and who writes that state. Output:
[docs/control-panel/output-frame.md](../../docs/control-panel/output-frame.md#output-gates-for-the-silent-controls), one row per control, plus the smallest set of state writes that would make each row change.
Rows are likely/guess. Scope cap: stop at the first object that needs the audio engine running; do not design stubs.
Result cycle 18 (2026-12-14): INVENTORY (critic skipped), C6 method check MET. PLAY k6 ← [Sequencer+0x23c], written only
via AsyncTaskBox worker queue (HexaTrackAudioSystem); button 15 k23 ← [DaveSmithManager+0xc8], updated only in
DaveSmithManager::process (audio callback); STEP 1 RGB k0 ← step event count, setStepSequenceData queued (store offsets
open); pad 0 RGB k16 gated by pad-calibration state ([[UIInputManager+8]+0]==2 → all-pad blink = P-F41; harness rootfs
has no padcalibration.xml), post-gate branch open. Map: [docs/control-panel/output-frame.md](../../docs/control-panel/output-frame.md#output-gates-for-the-silent-controls). Experiment: cycle `H16-output-gates-160-20261214`.

### P-H17 — Stubbed playback state drives the predicted output bits [confirmed — PLAY + STEP 1; pad dropped by owner] (owner 2026-12-14)
Kind: claim · Depends on: P-H16 · Emulated-runtime only, P-H10/P-H11/P-H15 harness, scripts in cycle `H17-*`.
Criteria: (C0) re-derive the P-H16 rows used. (C1) with only the minimal state writes P-H16 names (poked memory or a
stubbed callback, disclosed in full), PLAY and at least one pad and STEP each change exactly their predicted Tx bits.
(C2) without the state writes the same triggers change nothing (P-H15 baseline). (C3) alternative ruled out: the stub
alone, with no trigger, does not change those bits. (C4) failing case: a stub written to a neighbouring offset does
not produce the change. Every stub is listed as an emulation artefact; nothing here implies unit behaviour.
**Scope cap (owner 2026-12-14): P-H16 + P-H17 get at most 4 cycles in total. If P-H17 is not CONFIRMED by then, STOP and
report what blocked it; do not open new stub hypotheses without the owner.**
Result cycle 19 (2026-12-14): INCONCLUSIVE (worker only; critic required but not run — session budget). C1 NOT MET:
PLAY with dispatch stub hit every predicted bit (0x6a b5 0→1, 0x6b b4 1→0, step-0 colour [74,74,74]) in 2 runs but an
unpredicted 0x61 b0 (k30 bar LED) changed → EXTRA; STEP 1 ([0,0,0]→[69,6,0]) and pad 0 colours were value=? (not closed
statically); pad hit changed nothing beyond the S-PAD poke. C2/C3/C4 MET for PLAY and STEP (worker). Both task-box thread
ids read 0 in emulation (likely root cause). P-H16 row corrected: setStepSequenceData box at Seq+0x1850, tid +0x1868.
Experiment: cycle `H17-stubbed-output-160-20261214`.
Result cycle 20 (2026-12-14, owner answer (b): PLAY + STEP only): CONFIRMED (critic) — P-F47–P-F50. Dispatch stubs on the
box tid word make STEP 1 (k0 [0,0,0]→[69,6,0]) and PLAY (k6, k7, playhead, k30) hit exactly their predicted Tx bits ×3 runs;
no change without stub / without trigger / at +0x1c. k30 + STEP colour = post-observation static closures. Cycle 3 of 4.
Experiment: cycle `H17-stubbed-output-r2-160-20261214`.

## After the loop: step G on a physical unit (2026-12-15)

Not a loop cycle (no pre-written criteria file, no critic). With a root shell from the netdbg USB stick, the input side
was recorded from one 1.60 unit while the owner used the controls (method in
[findings-ledger.md](findings-ledger.md#physical-unit-findings-2026-12-15)). Results P-F56–P-F65. Outcome per earlier claim:

| Earlier claim | Result on the unit |
|---|---|
| Record rate and the single output ioctl (P-F01–P-F03, P-F33) | Agrees: 333 records/s in, 66 frames/s out (P-F56) |
| Button, pad, encoder and MASTER positions (P-F06, P-F09, P-F35–P-F38) | Agrees for PLAY, STOP, PAD 1–4, encoders 1–6, push encoder, MASTER (P-F59–P-F61) |
| Untouched pad min = 0xFFFF (P-F11, P-F38 harness assumption) | **Corrected**: both small values (P-F58) |
| `0x2C`/`0x2E` touch, 0x03FF = no touch (P-F11, *likely*) | **Corrected**: idle near 0, and not the touch strip (P-F63) |
| /dev/cdc_spi2.0 meaning unknown (P-F05) | **Identified**: the touch strip (P-F62) |
| Output frame → LED mapping (P-H15, P-H17) | Not tested on the unit |
