# Tempo: storage, setter, inputs and what each consumer sees

Part of [The sequencer in firmware 1.60](README.md). Findings S-F026–S-F031, with S-F008
(clock law) for the surroundings, in the
[findings ledger](../../research-notes/S-sequencer/findings-ledger.md). Effects-side tempo
feed: E-F156 and E-F162 in the
[effects findings ledger](../../research-notes/F-effects/findings-ledger.md) (F156, F162
there) and [effects/fx-processors.md](../effects/fx-processors.md#per-index-parameter-feed-tempo).
Models: [tools/seq/seq_tempo.py](../../tools/seq/seq_tempo.py) and
[tools/seq/seq_clock.py](../../tools/seq/seq_clock.py).

## Summary

The SP-16 1.60 application has **one project tempo**: `projectBpm`, a double at
`prj::ProjectData +0x50`, default **120.0**, stored without clamping or 0.1-BPM rounding
(S-F026). Every tempo control goes through one setter on the `ClockManager` (slot 5 for a
double, slot 10 for a float). The setter clamps the request to **60…220 BPM** and parks it
in a **pending cell**; the next `ClockManager` audio block writes it into `projectBpm`
(S-F027). So a tempo change takes effect in the **very next audio block**, with no lag block
and no jump of the play position (S-F029, bit-exact on 14,239 + 8,657 dispatch events).

The inputs are the BPM/QUANTIZE encoder (coarse whole-BPM steps and fine 0.1 steps), tap
tempo, the audio-input BPM detector, a scene's BPM, an arrangement section's BPM, and a
project load or copy (S-F028, S-F031). The tempo nudge (`Nudger`) does not change
`projectBpm`; it adds or subtracts 5 BPM on the way to the clock (S-F028).

Consumers see different values (S-F030). The clock, and through it the step timing and the
effects, run on the **nudged and clamped** tempo; the Sequencer's own tempo field and the
UI's "project tempo" getter hold the **raw** `projectBpm` (a project loaded at 250 BPM keeps
250 there while the clock plays at 220).

A scene with a BPM writes that BPM into `projectBpm` itself, through the
`SectionSequencer`: on a scene switch while playing, and on every transport start, resume
or stop. Leaving the scene does **not** restore the previous tempo (S-F031).

All results are static reads plus emulation of the real 1.60 code with internal sync
(sync mode 4, the default). External sync (MIDI clock, Pro DJ Link) is known only by
addresses (S-H016; for MIDI clock, now measured on a unit: [locks-and-midi-clock.md](locks-and-midi-clock.md), S-F055). Nothing here was compared with an SP-16, except as follows. **On a physical 1.60 unit** (2026-12-15/16,
[ramwrite.md](../ramwrite.md), P-F74/P-F75), a value written into the pending cell over `/proc/<pid>/mem` became the project tempo
within 50 ms and showed on the screen, and while playing the step time changed mid-pass with no jump and no audible glitch.

## Where it sits

```mermaid
flowchart TD
  ENC["BPM/QUANTIZE encoder<br/>0x1eb998 → step 0x1eb898"] --> S10
  TAP["Tap tempo<br/>TapBPMDetector 0x1a4188"] --> S10
  AIN["Audio-input BPM<br/>(AutoBpmDetector)"] --> S10
  SCN["Scene BPM / section BPM<br/>SectionSequencer → CM 0x1a618c"] --> S5
  S10["ClockManager slot 10<br/>setTempo(float) 0x1a6af4"] --> PEND
  S5["ClockManager slot 5<br/>setTempo(double) 0x1a6a6c"] --> PEND
  PEND["pending cell CM +0xe0<br/>= clamp(v, 60, 220)"] --> PB
  LOAD["project load / copy<br/>(unclamped)"] --> PD
  PB["next ClockManager processBlock 0x1a5e28<br/>if pending > 0: clamp, write, clear"] --> PD
  PD["projectBpm<br/>ProjectData +0x50 (double)"] --> D0
  D0["CM +0xd0 = raw tempo"] --> SEQ["Sequencer +0x278<br/>(stopped-state timing only)"]
  D0 --> U11["CM slot 11 (UI, encoder)"]
  D0 --> NUD["Nudger: clamp(t ± 5, 60, 220)"]
  NUD --> D8["CM +0xd8 / +0xc8"]
  D8 --> CLK["SimpleClockGenerator → play head<br/>→ step timing"]
  D8 --> FX["FX: max(f32, 0.5) via slot 7"]
  D8 --> U12["UI slot 12"]
```

The clock law that turns the tempo into block lengths is in
[clock-and-transport.md](clock-and-transport.md) (S-F008). Steps are timed in quarter notes
([step-timing-and-swing.md](step-timing-and-swing.md)), so the tempo only changes how many
quarter notes each audio block covers.

## Storage: `projectBpm` (S-F026)

`projectBpm` is the `prj::ProjectData` property at **`+0x50`, a double** (descriptor
Function_10, vtable `0x8a38f8`):

| Operation | Address | Behaviour |
|---|---|---|
| load | `0x336e4c` | read as a double and stored at `0x336ef8`, **unclamped** |
| save | `0x336798` | — |
| reset | `0x336cb4` | **120.0** = 1200 (from `0x34e988`) × 0.1 (`0x34e990`) |
| copy | `0x3358ec` | unclamped (emulated: 250 / 30 / 0 reach `+0x50` and the ClockManager's `+0xd0` unchanged) |
| debug | `0x335620` | — |

There is no 0.1-BPM quantisation in storage: a float request of 97.3 is stored as
97.30000305175781 (S-F026, S-F027).

**Owner path.** The ProjectManager accessor `0x359cf8` returns ProjectManager `+0x3d0` =
&ProjectData `+0x50`. That pointer is passed to the `ClockManager` constructor as its
`ProjectBpmInfo&` and kept at **CM `+0xc0`** (`HexaTrackAudioSystem` code at `0x1bcee8` /
`0x1bcef8`; emulation checked that the three are the same address) (S-F026).

**Who writes it.** In the `prj::` code range there are exactly five double stores to
`+0x50` (copy, reset ×2, load, constructor). In the `ClockManager` there are four stores
through CM `+0xc0`: the pending apply (two, S-F027), and the external sync paths, which copy
the master's tempo into `projectBpm` and CM `+0xd0` every block: mode 3 (Pro DJ Link
master) at `0x1a6070` and modes 1/2 (MIDI master) at `0x1a611c` (addresses only; the
slave law is S-H016). A store through a computed address outside these ranges is not
excluded (S-F026).

## The setter and the pending cell (S-F027)

```math
\text{pending} = \operatorname{clamp}(v,\ 60.0,\ 220.0)
```

`ClockManager` **slot 5** `setTempo(double)` `0x1a6a6c` and **slot 10** `setTempo(float)`
`0x1a6af4` both store the clamped value into the **pending cell CM `+0xe0`**. The bounds
are fields: CM `+0xa0` = 60.0 and CM `+0xa8` = 220.0, set from constructor arguments
(5.0 / 60.0 / 220.0) in `HexaTrackAudioSystem`. Slot 10 widens its float argument, so a
request of 97.3 becomes 97.30000305175781. Neither slot has a direct caller; they are
reached through the vtable (S-F027).

The next `ClockManager::processBlock` `0x1a5e28`, on the internal path:

1. if pending > 0: clamp again, write `projectBpm` (`0x1a5ffc` / `0x1a6024`), clear pending
   (`0x1a6004` / `0x1a602c`);
2. in the same call: CM `+0xd0` = `projectBpm` (`0x1a5ed0`);
3. the Nudger result goes to CM `+0xd8` and `+0xc8`, and on to the clock generator (S-F008).

So **the last request before a block wins**, and the block right after the request already
runs at the new tempo (S-F027, S-F029).

Code only, not emulated (S-H016): in sync modes 1/2/3 with a master present, `processBlock`
neither reads nor clears the pending cell, so a request stays pending until the first
internal-path block (S-F027).

## Tempo inputs (S-F028)

All UI tempo writes go through `IAudioSystem` slot 19 `0x32b958`, which returns the
`ClockManager` (system `+0x578`). Of its 41 direct callers, exactly five call slot 10
(`0x1ea588`, `0x1ead58`, `0x1eb6f8`, `0x1ebb30`, `0x1ebec4`); the rest read slots 3, 11
or 12 (S-F028).

### BPM/QUANTIZE encoder

`BpmQuantizePopupWidgetController` slot 18 `0x1eb998` acts **only in sync mode 4**
(internal). It calls the step routine `0x1eb898`, then slot 10 (S-F028). With cur =
float32 of CM `+0xd0` (the raw project tempo) and Δ the encoder delta:

- **coarse** (selector `0x3041fc` returns 0): s = f32(Δ + cur), rounded to 0.1 in float32;
  then **floor** if Δ > 0, **ceil** if Δ ≤ 0. So a coarse step always lands on a whole BPM.
  From a fractional tempo the first step only drops the fraction in the direction of travel:
  97.3 − 1 → 97.0.
- **fine** (selector ≠ 0; that this is SHIFT is *likely*): s = cur + Δ·0.1 (float32,
  product rounded before the sum), rounded to 0.1 in float32.
- The result is clamped to [60, 220] twice (`0x1eb8d0` and `0x1ebb14`) and sent to slot 10.

The 0.1 rounding is r = trunc(f32(s·10) + 0.5) / 10 in float32, matching the model
`encoder_step`.

### Tap tempo

`TapBPMDetector` (constructor `0x1a3ee0`; tap `0x1a4188`, called from `0x1eacd0` and
`0x1eb600`, **only in sync mode 4**; interval routine `0x1a3fbc`; listener `0x1ea544` →
slot 10). Times in milliseconds from `juce::Time::currentTimeMillis` (`0x639188`) (S-F028):

1. d = now − last tap.
2. d > 1500 → reset (no average). d < 60 → ignored, but the tap still becomes "last".
3. First interval: mean = d.
4. Later intervals: dev = |d − mean|. If dev ≥ 256 ms or dev·1000/mean > 167 (16.7 %) →
   **reset**; that tap is lost. Otherwise
   mean = trunc((count·mean + d)/(count + 1)) as an int64, and count grows up to 11.
5. bpm = 60000.0 / mean, sent as float32 clamped to [60, 220].

So the tap average is a running mean of at most 11 intervals, held in whole milliseconds,
and a single tap off by more than 256 ms or 16.7 % starts over.

### Audio-input BPM

`0x1eacd4` / `0x1eb678` read `IAudioSystem` slot 9 (RTTI `15AutoBpmDetector`). The value is
applied only if 60 ≤ x ≤ 220 and the sync mode is 4 (code). What triggers it on the device
is a *guess* (S-F028).

### Nudger (tempo nudge)

The `Nudger` (amount constant **5.0**, built by `HexaTrackAudioSystem` at `0x1bcd88`, system
`+0x600`) has a mode at `+0x20`: slot 3 sets +1 (up), slot 4 sets −1 (down), slot 5 sets 0
(release). Its apply routine `0x1a7140`:

```math
\text{clock tempo} = \operatorname{clamp}(t + 5\cdot\text{mode},\ 60,\ 220)
```

with the same range as the setter. It never writes `projectBpm`. The callers of up and down
were not found (the slots have only vtable references; the UI reaches the Nudger only at
`0x1ec0cc` / `0x1ec104`, both "release"). A momentary ±5 BPM while a nudge button is held is
*likely* (S-H029). The routine `0x1ebe88` (clamp(a, 60 − b, 220 + b) → slot 10) has no
references (dead code: *likely*) (S-F028).

## Mid-play tempo change (S-F029)

A change made between blocks k−1 and k is used **by block k**. All 191 effective changes in
the main runs and 14 in the review did this; a one-block-lag model mismatches in every case.

- **No position jump.** Every playing block starts exactly where the previous one ended
  (bitwise), and the clock's quarter-note counter continues as
  ppq_k = n·bps_new + ppq_{k−1} (n = 64 samples, bps = beats per sample). Nothing is rescaled.
- **Steps are in quarter notes**, independent of the tempo, so a tempo change only changes
  how many quarter notes each block covers. That it therefore cannot double-fire or drop a
  step (unlike swing and nudge changes, S-F019 / S-F025) is *likely*; it was not tested
  separately.

## What the Sequencer and the effects see (S-F030)

| Consumer | Value | Field / route | Nudged? | Clamped 60…220? |
|---|---|---|---|---|
| Clock → play head → **step timing** | Nudger result | CM `+0xd8` → clock generator (S-F008) | yes | yes |
| **Sequencer `+0x278`** | raw `projectBpm` | CM slot 11 = CM `+0xd0`, read every block at `0x19135c` | no | no (250 stays 250, 30 stays 30) |
| CM slot 11 (UI readers, encoder start value) | raw `projectBpm` | CM `+0xd0` | no | no |
| UI slot 12 | Nudger result | float32 of CM `+0xc8` | yes | yes |
| **Effects** | max(f32(CM `+0xd8`), 0.5) | `FxProcessorBase_getTempo` `0x112a48` → provider vt `+0x1c` = CM slot 7 `0x1a6aac` | yes | yes |

- **Sequencer `+0x278`** is not on the playing path: while playing, steps are timed from the
  play head's block length, which follows the clock. Its readers are the stopped-state block
  length (`0x1913b0`), processStep's not-playing time (`0x19453c`) and
  `setRealTimeSequenceData` (`0x190954`) (S-F030).
- **Effects.** The tempo provider of every FX processor is the `ClockManager` (provider
  identity read at `0x1128cc` / `0x112908`). The processors then feed the tempo, clamped to
  1…999, to the tempo-synced effects as parameter index 7 every block (E-F156, effects
  F017/F156; see [effects/fx-processors.md](../effects/fx-processors.md#per-index-parameter-feed-tempo)).
  The SYNC toggle reads the same getter to convert a free value to beats and back (E-F162,
  E-F183; see [effects/parameters.md](../effects/parameters.md)). So effects follow the
  tempo nudge as well as the project tempo.
- **Timing.** All of these change in the block after the call, the same block as the
  clock's new block length (S-F030).
- **Domain.** Sync modes 4 and 3. In modes 1/2, CM `+0xd8` is the MIDI master's tempo with no
  Nudger and no clamp (`0x1a6114`; S-H016).

Example from the emulation with the real Nudger (each value read in the block after the
call): nudge up at 120 → raw 120, clock 125, Sequencer `+0x278` 120, FX 125; nudge up at
218 → clock and FX 220 (clamped); a project copy with tempo 30 → Sequencer `+0x278` 30,
clock and FX 60.

## Scene BPM and section BPM (S-F031)

A scene can carry a BPM: `SceneData bpm`, a double at **SceneData `+0x30`** (Function_1,
vtable `0x859b78`; load `0x1874f0` unclamped, copy `0x186bec`, reset `0x186a34` → 0.0). A
scene "has a BPM" if |bpm| ≥ DBL_EPSILON (`hasSceneBpm` `0x188a44`). The scene encoder
`0x1e6fe8` clamps to [60, 220]; `setSceneBpm` `0x189c94` writes only `+0x30`.

**Route.** The `SectionSequencer` (system `+0x594`, constructor `0x18e54c`) keeps no
`ClockManager` pointer. Its constructor registers the ClockManager's
`ISectionSequencer::Listener` sub-object (CM `+0x88`) in its listener list. Its notifier
`0x18fe7c` (four callers: `0x18eb34`, `0x18ef84`, `0x18f1ac`, `0x18f2b8`) calls the
listener's slot 2 → CM `0x1a618c` → `0x1a6194` → **CM slot 5** → pending cell →
`projectBpm` (S-F027). The value is `clamp[60, 220](f32(bpm))`: 97.3 → 97.30000305175781,
250 → 220, 55 → 60. It is ignored in sync modes 1–3. The scene BPM is written into
`projectBpm` itself; there is no separate "scene tempo" cell. (The ScenePatternManager
`+0xa4` (has, bpm) listener list has no registered member that was found; it is not the
route.)

When a scene BPM is sent:

1. **Scene switch.** The `ScenePatternSwitcher` (`0x18bbb8`) calls `0x18f1e0` only when the
   scene number changes, the switcher is enabled (`+0x1c`) and the scene and pattern
   indices are in range. It sends the new scene's BPM iff (arrangement play is off
   (ProjectData `+0x45` = 0) or the current section's BPM ≤ 0) **and** the new scene has a
   BPM **and** the transport is playing (transport vt `+0x28` `0x196404` → `+0x23c` == 1).
2. **Transport event.** Sequencer transport slot 3 (on a state change) and slot 5 (on every
   call, even when already stopped) call `0x18eea0`, which has **no "is playing" gate**:
   - on start/resume with arrangement on and a section BPM > 0, the section BPM is sent
     (`0x18f1ac`). `selectSection` `0x18e9e0` also sends it (at `0x18eb34`) if
     (int)(bpm·10) ≥ 600 (static range {600, 2200} from `0x34e970`) and playing;
   - otherwise, if the current scene has a BPM, the scene BPM is sent;
   - on stop with arrangement on, section 0 is selected first (`0x18f0c0`), so section 0's
     scene BPM is sent.
3. **No restore.** Switching from a 140-BPM scene to a scene without a BPM leaves the tempo
   at 140: the handlers return when the new scene has no BPM, and the SectionSequencer holds
   no ClockManager pointer. *Confirmed* for these routes; *likely* overall (a ClockManager
   pointer in another object's field was not covered).

*Likely* or *guess*, not confirmed: the UI scene pad queues the switcher request; the play
head never calls the transport listener; the role of switcher slot 9; the `selectSection`
callers `0x18ed28–0x18ee48` / `0x18f45c` are section advance; saving after a BPM scene stores
the scene tempo; and a manual tempo change made while the current scene has a BPM is
overwritten by the next pause, resume or stop (one emulated case) (S-H028). Scene and section
playback are described in [patterns-scenes-arrangement.md](patterns-scenes-arrangement.md).

## Object layout

`ClockManager` tempo fields (S-F026–S-F028, S-F030):

| Offset | Contents |
|---|---|
| `+0x88` | `ISectionSequencer::Listener` sub-object |
| `+0xa0` / `+0xa8` | tempo bounds 60.0 / 220.0 |
| `+0xc0` | → `projectBpm` (ProjectData `+0x50`) |
| `+0xc8` | Nudger result (UI slot 12 reads it as float) |
| `+0xd0` | raw project tempo copy (slot 11; constructor 120.0) |
| `+0xd8` | Nudger result (slot 7, the FX provider value; constructor 120.0) |
| `+0xe0` | pending tempo request (constructor 0.0; > 0 means pending) |

The `Nudger` is a separate object (system `+0x600`): amount 5.0, mode at `+0x20`
(+1 up / −1 down / 0 released).

`TapBPMDetector` (0x30 bytes): `+8` bpm (constructor 120.0), `+0x10` last tap (ms),
`+0x18` mean interval (int64 ms), `+0x20` count, `+0x24`…`+0x2c` listener array.

| Object | Offset | Contents |
|---|---|---|
| `prj::ProjectData` | `+0x45` | arrangement play flag (`bPlayArrangement`) |
| `prj::ProjectData` | `+0x50` | `projectBpm` (double, default 120.0) |
| `prj::SceneData` | `+0x30` | `bpm` (double, reset 0.0 = no BPM) |
| Sequencer | `+0x278` | raw tempo copy (CM slot 11) |
| Sequencer | `+0x23c` | transport state (1 = playing) |

## 1.60 code map

| Address | What it is |
|---|---|
| `0x1a5e28` | `ClockManager::processBlock` (pending apply `0x1a5ffc` / `0x1a6024`, clear `0x1a6004` / `0x1a602c`, copy to `+0xd0` `0x1a5ed0`) |
| `0x1a6a6c` / `0x1a6af4` | ClockManager slot 5 `setTempo(double)` / slot 10 `setTempo(float)` |
| `0x1a6aac` | ClockManager slot 7: returns `+0xd8` (FX tempo provider) |
| `0x1a6070` / `0x1a611c` / `0x1a6114` | external sync stores (mode 3 / modes 1–2) and the mode 1–2 `+0xd8` source |
| `0x1a630c` | twin ClockManager constructor (no caller) |
| `0x1a7140` | `Nudger::apply` |
| `0x1a618c` → `0x1a6194` | ClockManager section-listener entry → slot 5 |
| `0x336e4c` / `0x336798` / `0x336cb4` / `0x3358ec` / `0x335620` | `projectBpm` load / save / reset / copy / debug |
| `0x34e988` / `0x34e990` | default 1200 / scale 0.1 |
| `0x359cf8` | ProjectManager accessor → `+0x3d0` = &`projectBpm` |
| `0x32b958` | `IAudioSystem` slot 19 (→ ClockManager) |
| `0x1eb998` / `0x1eb898` | BPM/QUANTIZE encoder: slot 18 / step routine |
| `0x3041fc` | coarse/fine selector |
| `0x1a3ee0` / `0x1a4188` / `0x1a3fbc` | `TapBPMDetector` constructor / tap / interval |
| `0x1ea544` | tap listener → slot 10 |
| `0x639188` | `juce::Time::currentTimeMillis` |
| `0x1eacd4` / `0x1eb678` | audio-input BPM readers |
| `0x1ebe88` | unreferenced tempo clamp (dead *likely*) |
| `0x112a48` | `FxProcessorBase_getTempo` (max(f32, 0.5)) |
| `0x19135c` / `0x1913b0` / `0x19453c` / `0x190954` | Sequencer `+0x278` read / its three users |
| `0x18e54c` | `SectionSequencer` constructor |
| `0x18fe7c` | SectionSequencer tempo notifier |
| `0x18eea0` | transport listener (start / resume / stop) |
| `0x18e9e0` | `selectSection` |
| `0x18bbb8` / `0x18f1e0` | `ScenePatternSwitcher` notify / scene-switch handler |
| `0x188a44` / `0x189c94` / `0x1e6fe8` | `hasSceneBpm` / `setSceneBpm` / scene BPM encoder |
| `0x1874f0` / `0x186bec` / `0x186a34` | SceneData `bpm` load / copy / reset |
| `0x8a38f8` / `0x859b78` | `projectBpm` / SceneData `bpm` descriptor vtables |

## Known quirks

- **Project load is not clamped.** A project can store any tempo; the clock and the effects
  clamp it to 60…220 through the Nudger, but the Sequencer's own copy and CM slot 11 hold
  the raw value (S-F026, S-F030).
- **Coarse encoder steps snap to whole BPM**, so the first coarse turn from 97.3 goes to 97
  or 98, not 96.3 or 98.3 (S-F028).
- **Tap tempo forgets everything** after a pause over 1.5 s, or after one tap more than
  256 ms or 16.7 % away from the running mean (S-F028).
- **The tempo nudge reaches the effects.** Synced effects follow the nudged tempo, not the
  project tempo (S-F030).
- **A scene BPM overwrites the project tempo** and is not undone when you leave the scene
  (S-F031).
- **Transport stop can change the tempo.** With arrangement play on, stopping selects
  section 0 and sends its scene's BPM (S-F031).
- **Encoder, tap and audio-input BPM do nothing in external sync** (they are gated on sync
  mode 4) (S-F028).

## Validation evidence

- **Storage and owner path** (S-F026): static reads plus emulation of the copy path (250 / 30 /
  0) and of the owner pointer identity; report `8c4efd8e…e256`, re-run identically by the
  review, which read the code itself.
- **Setter and pending cell** (S-F027): 20 requests × 2 slots, plus the mid-play runs below.
- **Encoder** (S-F028): 144 cases through the real step routine, 0 mismatches against
  `seq_tempo.encoder_request`.
- **Tap** (S-F028): 71 taps in 11 sequences through the real detector, 0 mismatches against
  `seq_tempo.TapModel`.
- **Mid-play change** (S-F029): real clock → play head → Sequencer chain, tempo changed only
  through slots 5/10; 5 cases, 78,263 blocks, **14,239 dispatch events**; swing 0 / 23 / 37 /
  50 / 100; 13 / 16 / 64 steps; changes between steps, at the loop end, in the last 16th and
  on a step, plus 176 random requests in 50…235, the limits 60 / 220 and clamped requests
  40 / 250. Review: 3 more cases, 8,657 events. 0 mismatching blocks in every category (block
  ranges, candidate times, offsets, block length, every tempo field, FX tempo, clock counter)
  against `seq_clock.py` / `seq_steps.py`.
- **What consumers see** (S-F030): 3 cases with the real Nudger slots, 1,470 events, bit-exact;
  the review read the reader and provider addresses itself.
- **Scene BPM** (S-F031): the real SectionSequencer constructor, both handlers, the real
  `ScenePatternSwitcher` and the real transport slots, with stand-ins for the scene manager
  and the arrangement list; 126 cases, report `4697ec31…c1c1`, re-run identically by the
  review plus 6 own cases.

## Unknowns

- External sync: the MIDI-clock and Pro DJ Link slave laws, and MIDI clock output (S-H016).
- Who calls the Nudger's up/down slots (the nudge buttons) (S-H029).
- How the scene pad queues a scene switch, switcher slot 9, the section-advance callers, and
  whether a manual tempo is overwritten at the next transport event in general (S-H028).
- What triggers the audio-input BPM on the device.

## Model

- [tools/seq/seq_tempo.py](../../tools/seq/seq_tempo.py): own code, no firmware bytes;
  imports only `struct` and `seq_clock`. `TapModel.tap(now_ms)` (tap detector),
  `tap_to_request(bpm)`, `encoder_step(cur, delta, fine)` / `encoder_request(...)` (the
  float sent to slot 10), and `fx_tempo(clock_bpm)` (the FX getter). Float32 where the code
  uses float32, so results compare bit-exactly.
- [tools/seq/seq_clock.py](../../tools/seq/seq_clock.py): `ClockManagerModel` with
  `set_tempo(v)` (slot 5), `set_tempo_f32(v)` (slot 10), the pending cell and `process()`
  (apply, raw copy, Nudger), plus the clock and play head ([clock-and-transport.md](clock-and-transport.md)).
  `tempo` is `projectBpm` and may be written directly to model a project load.

Validity: internal sync (mode 4), 64-sample blocks, 44,100 Hz. The scene-BPM route has no
standalone model; its predicate lives in the verification script `H006_scene_bpm.py`
(reference only, in [tools/seq/verify/](../../tools/seq/verify/)).
