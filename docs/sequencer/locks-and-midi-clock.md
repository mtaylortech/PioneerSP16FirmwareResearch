# Parameter locks and MIDI clock / transport (stock 1.60, physical unit)

What the stock SP-16 1.60 firmware does, from the code and from tests on a physical unit (2026-12-16). Findings **S-F052–S-F056**
in the [sequencer findings ledger](../../research-notes/S-sequencer/findings-ledger.md). This answers S-H012 (locks) and S-H016 (MIDI clock and
transport; Pro DJ Link is in [prodjlink.md](../prodjlink.md)). S-F080 (2026-12-17) adds incoming transport under INTERNAL sync. Related: [stepdata-and-locks.md](stepdata-and-locks.md),
[voice-triggering.md](voice-triggering.md), [tempo.md](tempo.md), [clock-and-transport.md](clock-and-transport.md), [trigger-types.md](trigger-types.md).

**Evidence tags:**
- **HW:** observed on the unit.
- **C:** read directly in the code.
- **E:** from an emulation of the receiver code that has not been reviewed.
- **L:** inferred.

## 1. Parameter locks (S-F052, S-F053)

### When a lock reverts

**A lock lasts until the next programmed step on the same track. It never reverts at a plain step boundary.**

- **HW, L1 run A** (sample track, volume locked to 25 on step 1, step 9 programmed with no lock, pattern 1 bar): steps 1–8 play at 25, step 9 at
  the track volume (100), and this repeats every loop.
- **HW, L1 run B** (step 9 deleted, so the locked step is the only programmed step): it stays at 25 for the whole bar, every loop.
- **C:** empty steps never dispatch.
  - The step collector `0x19386c` calls `StepData_isProgrammed` `0x351128` for each candidate (`0x193a78`, `0x193b00`, `0x193b88`) and skips
    steps that aren't programmed.
  - The dispatcher `0x199ae0` has a single caller, `processStep` `0x194198`.
  - Nothing on a 16th-note boundary reaches the receivers.
- **C:** "programmed" ignores the trigger type, so a lock-only PARAM step (type 8) dispatches, and that ends the previous lock.
- **C:** a lock can't be placed on an empty step. Every lock setter checks `isStepProgrammed` (`0x19c560`) first.
- **C/L:** retrigger (roll) repeats copy the whole step record, locks included (`0x19151c`–`0x19156c`, copy constructor `0x350960`), so every repeat
  applies the locks again.

### By receiver

| Receiver | What ends the lock | Evidence |
|---|---|---|
| Sample player (slots 0–7) | Pitch, volume and envelope locks are taken at the voice start and last for that note, until the next voice start (FULL 15 / type 12). Start, loop and length locks on a step with no voice wait for the next voice start, even across stop → start. A RELEASE drops them. Apply `0x15f5cc` | E, L |
| Track volume / pan / send (TrackUnit 13–15) | The next dispatch of any type on the track (s2 `0x1c7a68`), from that block's start. Also a fader move (`0x1c87bc`, `0x1c8988`, `0x1c8b54`) | HW (volume), E |
| LFO 8, 9 | The first unlocked dispatch after the lock has taken effect, at that dispatch's offset. A scene change while it is pending drops it | E, L |
| Insert FX 23–34 | At the next manager update after a later dispatch, unlocked parameters return to the effect's own values | E, L |
| MIDI-track formatter | The flags persist until the next FULL step uses them | E, L |

### Step types (settled earlier: S-F041–S-F043, [trigger-types.md](trigger-types.md))

`checkValidity` keeps 0, 8, 9, 10, 11, 12 and 15. Any other value becomes 15.

| Type | Meaning |
|---|---|
| 15 | FULL |
| 11 | HALF |
| 8 | PARAM (locks only) |
| 0 | RELEASE / note-off |
| 12 | Like 15, but with no LFO trigger, no FX trigger and no MIDI note |
| 9 | Like 11 at the player, like 8 everywhere else |
| 10 | The same as 8 at every playback consumer |

The 1.60 code itself writes only 15, 8 and 0. Types 9–12 come only from stored project data.

## 2. MIDI clock and transport

### Settings

- **SYNC SOURCE SELECT** (machine settings): INTERNAL, PRO DJ LINK, DIN MIDI or USB MIDI. It picks where incoming clock comes from.
- **Project MIDI IN / MIDI OUT:** separate enables for CLOCK, START/STOP/CONTINUE, NOTE/CC and SONG POSITION.
  - Internal IDs: 0x110000xx for IN and 0x110001xx for OUT; xx = 00 clock, 01 start/stop, 02 note/CC, 03 song position.
  - **C:** an incoming SPP needs both 0x11000003 and 0x11000103.

### Following incoming clock (S-F054; SYNC SOURCE SELECT = DIN MIDI)

**Position:**

| Message | Behaviour | Evidence |
|---|---|---|
| **F8 clock** | The steps follow the ticks directly. After a jump from 120 to 200 BPM, the very next steps were 75 ms apart | HW (M1), C `0x142900` |
| **FA Start** | Arms. Play begins on the first F8 that follows, about 1–4 ms later. It starts at step 1, **or at the SPP received while stopped, if there was one** | HW (M1, M3a), C `0x142c80` |
| **FB Continue** | Resumes from the position where it paused, or from an SPP received while stopped | HW (M2, M3c), C `0x142d04` |
| **FC Stop** | Acts as a **pause**: the position is kept for a later Continue | HW (M2), C `0x142d80` |
| **F2 SPP** | **Stored only while stopped and ignored while playing.** It is applied on the next FA or FB, as SPP mod the pattern length | HW (M3), C `0x1428ac` |
| **Clock dropout** | **No timeout.** The transport stays in play and the position freezes. When ticks return it carries on from there (3 s gap tested) | HW (M4), C |
| **PLAY on the panel with no clock coming in** | Plays the first beat, then halts until ticks arrive | HW (owner) |

**Tempo value** (S-F055; the BPM on screen and the tempo used by tempo-synced effects; ClockManager +0xd0/+0xd8):
- **C:** it is measured once per beat (24 ticks) as 60000 / Δms, clamped to 60–220 BPM. The first measurement after FA or FB is taken after only
  6 ticks.
- **C:** the per-beat values go into a smoothing ring of up to 32 entries. A value within ±1 BPM of the average is replaced by the average. One
  outlier is rejected; a second outlier in a row resets the ring.
- **C:** each tick is timestamped when the audio thread processes it, not at its exact arrival time. That causes small errors.
- **HW (M1):** after a jump it is right on the 2nd beat (120 → 200: 124.95, then 199.74; 200 → 120: 198.93, then 120.19). It then varies by about
  ±0.2 BPM and settles to within ±0.05 over about 6 beats. The owner saw this on screen.
- **HW, a fault:** the first measurement after a MIDI Start or Continue is sometimes wrong, even with a steady 120 coming in.
  - Values seen: 134.3, 159.6 and 220.0. It lasts one beat, then corrects. The owner saw "159 and change" on screen, then 120.
  - Once, in a run that also had SPPs around the Continue, it stayed at 220 for about 27 s, until a clock dropout.
  - The step timing is unaffected throughout, because it follows the ticks.
  - The cause is not proven (L): the first window is only 6 ticks long, so one tick handled in a later audio block than the Start makes the
    window look short.

### Sending clock (S-F056; SYNC SOURCE SELECT = INTERNAL, MIDI OUT CLOCK and START/STOP/CONTINUE on)

| Event | Sent | Evidence |
|---|---|---|
| PLAY | **FA**, with no SPP. The clock starts with it, and the first note follows about 1 ms after FA | HW (M5) |
| STOP on the panel | **FC** and CC 123 (all notes off) on channels 1–14, then 2 and 1, none on 15 or 16; the FC came first once and inside the run once (S-F058; `likely` one per track on that track's channel). The clock stops. **The position rewinds**, so the next PLAY sends FA again and starts from step 1 | HW (M5) |
| Stopped | **No clock** | HW (M5), C `0x1a76b8` / `0x1a7758` |
| Clock rate at 120 | 48.0 ticks/s. Steps 124.8 ms apart; 18 sixteenths in 2.2493 s = 120.03 BPM | HW (M5) |
| Received FC (under MIDI sync) | Also sends FC, the same CC 123 messages three times with note-offs between, then CC 120 on channels 1–13 (S-F058) | HW (M1) |
| Received SPP | Echoed straight back out on MIDI OUT | HW (M3) |
| SPP | Never sent on a pattern-mode Start or Continue. In arrangement mode it is sent around section jumps and pause (not tested) | C `0x18eea0` |

At most one F8 is sent per audio block, when that block reaches a 1/24-quarter-note boundary (`0x1a77ec`), so the timing of single ticks has
block-level granularity (C). This was not measured on the unit: the capture tool counts ticks per second.

### Incoming transport under INTERNAL sync (S-F080, `likely`; 2026-12-17)

With SYNC SOURCE SELECT = INTERNAL and every MIDI IN enable on, FA, FC, FB, FC, SPP 8, FB and FC were sent over 38 s
with **no clock**. The screen did not change (still stopped at 001:01:01) and nothing came back on MIDI OUT.

- **C:** the realtime dispatcher `0x1463f0` passes FA/FB/FC on only if START/STOP IN (`0x11000001`) is on **and** a
  virtual check at `[vtable + 0x164]` returns 0. FA arms (waits for F8) when CLOCK IN is on, and starts at once
  otherwise.
- Which of the two stopped it is open: the `+0x164` check (a `guess`: "is this port the sync source?"), or FA armed
  and waiting for a clock that never came. Next test: FA then F8 under INTERNAL.
- **Round 12 (S-F081, `likely`):** FA, then F8 at 120 BPM for 8 s, then FC. The DIN receive counter rose by 388
  bytes, nothing went out, and the screen stayed stopped at 001:01:01. So FA followed by clock does not start the
  transport under INTERNAL. Whether FA was refused, or FA armed play and the F8s were ignored under INTERNAL, is still
  open; the `+0x164` check (a `guess`) could explain both.
- **Round 14 (S-F082, `likely`):** the same FA, clock and FC with SYNC SOURCE SELECT = DIN MIDI (set by the owner, then
  set back). The transport started: PLAY lit with a "MIDI" tag, the position ran, the unit echoed FA, passed the clock
  through, sent its MIDI tracks' notes and, after FC, CC 123 on channels 1–14, then 2 and 1 (S-F058). So under INTERNAL it is the sync-source
  setting that blocks FA and clock, which fits the `+0x164` reading (still a `guess`). Changing the setting rewrites
  the settings file; setting INTERNAL again restores it byte for byte.
- Rounds 11–12: only the screen grabs were checked; the owner's own observation did not reach this write-up.

## 3. How the tests were run

**Hardware path:** Mac → the audio interface's port 1 DIN OUT → SP-16 MIDI IN, and SP-16 MIDI OUT → the audio interface's DIN IN.

**Tools (no writes to the unit):**
- [`tools/midi/cmidi.py`](../../tools/midi/README.md): macOS CoreMIDI via ctypes. It sends a sleep-paced 24-ppqn clock, Start/Stop/Continue and SPP, and logs everything
  that comes in.
- [`tools/midi/tempo_watch.py`](../../tools/midi/README.md): runs on the unit and reads ClockManager +0xd0/+0xd8 from /proc/<pid>/mem every 10 ms.

**Test pattern:** 1 bar. The SP-16's own MIDI-out notes identify each step:

| Step | Note(s) |
|---|---|
| 1, 3, 9, 11, 12 | 0x0d |
| 5 | 0x3c + 0x19 |
| 13 | 0x3c |
| 15 | 0x23 |

**The tests:**

| Test | What was sent or done |
|---|---|
| L1 A/B | Volume lock on step 1, with and without a second programmed step |
| M1 | FA, then clock 120 for 8 s → 200 for 8 s → 120 for 5 s, then FC |
| M2 | FB after the M1 stop |
| M3 | SPP = 8 while stopped, then FA; SPP = 4 while playing; SPP = 8 while stopped, then FB |
| M4 | Clock stopped for 3 s without FC |
| Re-runs | FA, 6 s, FC, 2 s, FB, 30 s, with the owner watching the screen |
| M5 | INTERNAL sync; the owner pressed PLAY 4 s, STOP, 2 s, PLAY 4 s, STOP |

**Third session (2026-12-16):**
- The MIDI note tests (S-F057–S-F060) used the same DIN path, plus an audio recording of output 1.
- **The interface's second MIDI port sends SysEx messages of its own.** They come from the interface, not from the SP-16,
  so filter that port out of the logs.
- **The interface's audio clock is not locked to the unit's.** Kick onsets over many bars put it about 63 ppm slow
  against the unit (the recording holds 63 ppm fewer samples than the unit plays), so a timing check over many bars
  has to correct for that.
