# Unit loopback captures, 2026-12-16 (firmware 1.60)

List of the reference recordings behind A-F101–A-F107, S-F063 and F226. **The recordings themselves are not
published** (they contain samples from the owner's project); this list says what each one is, so the takes can be
re-made on another unit or asked for.

## Setup

- One SP-16 on 1.60. OUTPUT 1 → audio interface input 1, recorded at 44.1 kHz / 24-bit stereo; **file channel 1 is
  SP-16 output 1** (channel 2 is an unused input).
- The recorder clock runs about −68 ppm against the unit (a 2 s bar at 120 BPM = 88,200 unit samples measures
  88,190–88,195).
- The recorder input is hot: track volume 100 clips (0 dBFS peaks). Most takes use volume 50. Absolute levels
  compare only within this session. Volume 50 → 25 is −12.0 dB (A-F106).
- MIDI from the host computer into the SP-16's DIN MIDI input. Notes on channel 1: note n triggers track n + 1 (velocity 100 unless
  stated). Track CCs go on the track's own channel: 7 volume, 15 loop, 22 loop start, 27/28/29 attack/hold/release;
  CC 32 value v selects pattern v + 1; CC 0 is documented to select the scene but did not here (A-F107). Each take has a host-side log of the MIDI send
  times (not published).
- Every setting changed was set back afterwards; nothing was saved. The settings-file MD5 and the crash-dump
  partition were checked unchanged before and after every run.

Samples:

| ID | Track | What | Length |
|---|---|---|---|
| S1 | 9 | user recording (short synth phrase) | 2.43 s; the track START skips its leading silence |
| S2 | 10 | pulsed synth loop, commercial | 128,812 frames = 2.921 s; 61 % of it below −45 dBFS |
| S3 | 2 | kick, commercial | 10,289 frames = 0.233 s, mono; natural decay to −66 dB |

Track 10 defaults for the S2 takes: volume 50, pan C, pitch 0, TIME STRETCH OFF, LOOP OFF, trigger OneShot,
velocity 127, attack 0, hold INF, release 0, no FX.

## Captures

| Take | Length | Peak / RMS dBFS | Settings | Shows |
|---|---|---|---|---|
| survey | 17 s | 0.0 / −21.8 | tracks 1–4, 9, 10 at the project's settings, one note each every 2.5 s | Which sample sits on which track |
| g1_off | 39.4 s | 0.0 / −12.2 | S1, volume 100, OFF; idle and "voice" windows (note every 0.5 s), 6 pairs × 2 s | Audio check for A-F101 (clips; levels not usable) |
| g1_resmpl | 39.7 s | 0.0 / −12.5 | same, RESMPL | as above |
| g1_mtmp | 39.6 s | 0.0 / −12.3 | same, M.TMP | as above |
| g2_eq_a | 39 s | −4.8 / −22.8 | S2, hit every 3.6 s; track 10 FX1 → 2 BAND EQ at hit 2, NONE at 4, EQ at 6, NONE at 8 | F226: inconclusive (switch fell on near-silence) |
| g2_eq_b | 39 s | −4.8 / −22.8 | same on track 10 FX2 | F226: inconclusive, same reason |
| g2_eq_c | 19 s | −6.3 / −25.4 | S1 volume 50, hit every 1.6 s; track 9 FX1 → EQ at hit 2 (first switch-on), NONE at 4, EQ at 6, NONE at 8 | F226: one-time dip to ≈ 0.44, below 0.9 for ≈ 1.3 ms, at the first switch-on only |
| s0 | 52 s | −4.8 / −20.3 | S2 on step 1 of patterns 15 and 16, 120 BPM, playing, CC 32 alternating 15/16 every 4 s | S-F063: switch wraps 50 samples late with a quiet copy of the sample start before the main one; two switches landed mid-bar |
| t10_ref | 12 s | −4.8 / −22.9 | S2 defaults, 3 hits | Reference hit for every comparison |
| lvl_v25 / v50 / v100 | 5 s each | −16.8 / −35.9; −4.8 / −23.9; 0.0 / −14.2 | S2 at volume 25, 50, 100 (CC 7) | A-F106 (v100 clips; only 25 vs 50 used) |
| loop_full | 10 s | −4.8 / −22.1 | S2, LOOP ON, loop start 0 | A-F102: whole-sample loop, period = sample length |
| loop_ls64406 | 10 s | −4.8 / −25.8 | S2, LOOP ON, LOOP START 64,406 (CC 22 = 64) | A-F102: loop body [64,406, 128,812) |
| reverse | 5.5 s | −4.9 / −24.3 | S2, REVERSE ON | A-F103 (reversed landmarks 50 samples closer than in the source, unexplained) |
| env_a032 / a064 / a096 / a127 | 5.5 s each | −5.1 / −25.9; −5.1 / −32.0; −5.8 / −35.1; −16.8 / −46.1 | S2, attack 32 / 64 / 96 / 127, hold INF, release 0 | A-F104 attack |
| env_h032_r000 / r032 / r064 / r096 | 5.5 s each | −4.8 / −26.1; −25.4; −25.0; −24.8 | S2, attack 0, hold 32, release 0 / 32 / 64 / 96 | A-F104 hold and release |
| env_a032_h064_r064 | 5.5 s | −5.1 / −26.4 | S2, attack 32, hold 64, release 64 | A-F104: release starts ≈ 1.13 s (hold rule not decided) |
| kick_end | 4.5 s | −11.2 / −25.0 | S3 on track 2 as in the project (pitch −24.0, pan L10, GATE, attack 0, hold 12, release 35), volume 50 (CC 7, set back to 71 after); hit 1 held 1.5 s, hit 2 held 0.105 s | A-F105: sample end at quarter speed, smooth; release after note-off |
| scene_x | 5.5 s | −4.8 / −21.7 | S2 defaults; CC 0 = 1 (ch 1) 0.8 s into the hit, CC 0 = 0 at 2.0 s | A-F107: SCENE stayed 01, voice unchanged; scene crossfade **not** captured |

Not captured: the scene crossfade (A-F107), LFO waveforms and rates (A-H012; not reached in this session), loop
with reverse, and attack/release curve settings other than the default.

## Analysis methods

- Hit alignment: onset detection, then a global fractional lag and gain by least squares against the reference
  hit (FFT fractional shift).
- Envelope gains (A-F104): 5 ms moving average of the analytic-signal magnitude, take ÷ reference, aligned in the
  first 0.25 s (hold/release takes with attack 0) or in 0.8–2.0 s (the other takes; for the attack 32 + hold 64 +
  release 64 take that window overlaps the release, and its attack values still match the attack-32 take); points
  where the reference is below −50 dBFS are skipped. S2 is pulsed, so isolated points can fall in gaps; the reported values are medians over ±2 ms.
- Loop / reverse landmarks (A-F102, A-F103): normalised cross-correlation of 4,096-frame chunks of the source (or the
  reversed source) against the take.
- Gain trajectory (F226): least-squares gain of each hit vs the median of the EQ-off hits 1, 5 and 9, in sliding
  16- (and 8-) sample windows, hop 4, only where that reference is above −40 dBFS.
- Step-0 analysis (S-F063): attacks found by template matching with the source's first frames; wrap intervals
  compared between switch and normal bars; the switch − normal residual searched for a copy of the sample start.
