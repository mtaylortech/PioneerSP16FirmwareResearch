# Unit loopback captures, 2026-12-16 (firmware 1.60)

List of the reference recordings behind A-F101–A-F107, S-F063 and F226 (round 3), A-F108–A-F112 and S-F064
(round 4, [below](#round-4-lfo-scene-switch-hold)), A-F113–A-F119, S-F065, S-F066 and F227
([round 5](#round-5-scene-switch-while-playing-lfo-sync-modes-and-destinations)), and A-F120–A-F126 and F228
([round 6](#round-6-pan-on-both-outputs-reverse-retests-trigger-restart-sync-list)). **The recordings themselves are not
published** (they contain samples from the owner's project); this list says what each one is, so the takes can be
re-made on another unit or asked for.

## Setup

- One SP-16 on 1.60. OUTPUT 1 → audio interface input 1, recorded at 44.1 kHz / 24-bit stereo; **file channel 1 is
  SP-16 output 1** (channel 2 is an unused input).
- The recorder clock runs about −68 ppm against the unit (a 2 s bar at 120 BPM = 88,200 unit samples measures
  88,190–88,195).
- The recorder input is hot: track volume 100 clips (0 dBFS peaks). Most takes use volume 50. Absolute levels
  compare only within this session. Volume 50 → 25 is −12.0 dB (A-F106; the mixer fader law,
  A-F086).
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

## Round 4: LFO, scene switch, hold

Same unit, process and recorder as above (the unit was not rebooted in between). S2 on track 10 throughout, at
**volume 32** (CC 7) so that the LFO peaks stay below clipping. Track 10 was set back to its project
values afterwards (volume 100, LOOP OFF, attack 0, hold INF, release 0, muted; checked on screen). MIDI as above, plus CC 60 (LFO SPEED, one to one) and CC 61 (DEPTH = value − 64). The LFO
page was set by injector to DESTINATION MIXER VOLUME and SHAPE as listed. SYNC was off, SETTING showed
"Mode: Trigger", and PHASE OFFSET was 0. Afterwards the page was set back to NONE / SINE / SPEED 21 / DEPTH 63 /
PHASE OFFSET 0.

Each LFO take: LOOP ON, SPEED and DEPTH sent, the note 0.3 s later, LOOP OFF at the end, then a 3 s wait before the
next take.

| Take | Length | Peak / RMS dBFS | Settings | Shows |
|---|---|---|---|---|
| lfo_ref_d0 | 8 s | −15.9 / −32.4 | LOOP ON, DEPTH 0 | Reference for every LFO take (the loop repeats every 128,803.5 recorder samples) |
| lfo_sine_s000 … s064_d12 (9 takes: SPEED 0, 8, 16, 24, 32, 40, 48, 56, 64) | 8 s each | −6.7…−6.5 / −30.1…−26.9 | SINE, DEPTH +12 | A-F108 period table |
| lfo_sine_s080_d12, s096_d12 | 16 s each | −6.5 / −30.6; −27.5 | same | A-F108 |
| lfo_sine_s112_d12, s127_d12 | 30 s each | −6.2 / −27.9; −6.5 / −27.9 | same | A-F108 |
| lfo_{triangle, saw, square, pulse25, pulse12, random}_s032_d12 | 8 s each | −6.9…−6.2 / −33.7…−25.8 | that SHAPE, SPEED 32, DEPTH +12 | A-F110 |
| lfo_old/lfo_sine_s000 … s127 (s000, 016, 032, 048, 064, 080, 096, 112, 127) and s064_dm24 | 8 s each | −1.3…0.0 / −27.7…−19.8 | SINE, DEPTH +24 (dm24: −24), first attempt | A-F109 (peak 6.25 = volume 80, at full scale; silent trough). Not used for periods: the looping voice ran over from one take into the next |
| scene_x2_t10_take1, take2 | 8 s each | −15.9 / −37.5; −37.4 | temporary scene 02 = copy of 01 with track 10 at volume 56; LOOP ON; scene 02 (CC 0 = 1, CC 32 = 0) 1.57 s after the note, scene 01 (CC 0 = 0, CC 32 = 0) 2.0 s later | A-F111: the voice is cut abruptly; take 1's cut 0.44 s early |
| env2_a000_h032_r000_v32 | 5 s | −15.9 / −36.8 | attack 0, hold 32, release 0 | A-F112: ends 0.308 s after onset |
| env2_a032_h032_r000_v32 | 5 s | −18.6 / −39.5 | attack 32, hold 32, release 0 | A-F112: ends 0.300 s after onset, so hold does not start after the attack |

Discarded and not listed: first LFO takes at volume 50 with DEPTH +63 (clipped at 0 dBFS).

Analysis (round 4):

- LFO value: 10 ms RMS of the take ÷ that of the reference (extended with the loop period), skipped where the
  reference is below −40 dBFS. Then s = (32√g − 32)/(2 · DEPTH), see A-F108.
- Period: least-squares sine fit of s(t) on a log grid of periods from 0.03 to 200 s, then refined.
- Shapes: RMS error of s(t) against ideal sine, triangle, saw (both directions), square and pulse shapes with
  the SPEED-32 period. Edge times come from a 2 ms version.
- Scene takes: 2 ms and 1 ms windowed gain against the reference near the switch. The voice's end is the last
  sample above −50 dBFS.
- Hold takes: last sample above −50 dBFS after the onset.


## Round 5: scene switch while playing, LFO sync, modes and destinations

Same unit, app process (not rebooted), recorder and MIDI path as above. S2 on track 10 at volume 32 unless stated;
track 10 was unmuted and selected for the session and set back afterwards (volume 100, LOOP OFF, muted; checked
on screen and by the panel's LED frame, which matched the frame read before the session byte for byte). PLAY and
STOP, step keys and screen taps went through the RAM-only injector. Between LFO takes LOOP was turned off for
3.3 s so that no looped voice ran over into the next take (four first attempts that did run over were re-made and
are not listed). Temporary changes, all undone: scene 02 (SCENE MANAGER copy, track 10 volume 56), step 1 of
patterns 15/16 (track 10, later track 2), track 9 volume 50 and FX2, the LFO page.

| Take | Length | Peak / RMS dBFS | Settings | Shows |
|---|---|---|---|---|
| x1_seq_mid, x1_seq_mid_b | 13 s each | −6.2 / −25.7; −25.8 | S2 on step 1 of pattern 15, 120 BPM, playing; scene 02 (CC 0 = 1, CC 32 = 14) mid-bar 2, scene 01 four seconds later | S-F066 |
| x2_seq_late | 13 s | −6.2 / −25.8 | same, switches 0.15 s before a bar end | S-F066 |
| x3_midi_play_sw, …_b | 10.5 s each | −15.9 / −38.5 | empty pattern 16 playing; LOOP ON; note 9; scene 02 1.58 / 1.59 s later, back 2 s after | A-F113 (playing) |
| x4_midi_play_cc32only | 10.5 s | −15.9 / −33.6 | same, CC 32 = 15 only | A-F113 control |
| x5_midi_play_nosw | 10.5 s | −15.9 / −33.6 | same, no switch | A-F113 control |
| x6_midi_stop_sw_1, _2 | 10 s each | −15.9 / −38.3 | as x3, transport stopped | A-F113 (stopped), A-F111 repeat |
| s0k_kick2 | 46 s | −8.5 / −23.6 | kick (track 2, project settings) on step 1 of patterns 15/16; CC 32 alternating every 2 bars | S-F065 |
| s0k_kick3bar | 42 s | −8.5 / −23.7 | same, every 3 bars | S-F065 |
| lfo3_ref_d0 | 13 s | −15.9 / −32.5 | LOOP ON, DEPTH 0 | reference for the volume, pan and pitch takes |
| lfo3_sync_{1, 2, 4, 16}_d12 | 13 s each | −6.6…−6.5 / −29.4…−28.8 | SYNC on, CC 60 = 16, 24, 48, 80, DEPTH +12, stopped | A-F114 |
| lfo3_syncrun_4_a, _b | 12 s each | −6.2 / −27.7 | SYNC 4, pattern 16 playing, note 0.57 / 0.76 s after PLAY | A-F114 |
| lfo3_ref_retrig | 8.5 s | −15.9 / −32.7 | DEPTH 0, two notes 1.62 s apart | reference for the mode takes |
| lfo3_{trig, free, sh}_retrig | 8.5 s each | −6.6 / −25.7; −6.6 / −32.8; −14.9 / −36.0 | Mode Trigger / Free / Sample & Hold, SPEED 32, DEPTH +12, two notes | A-F115 |
| lfo3_v48_ref, lfo3_v48_d8 | 11 s each | −8.9 / −26.6; −4.2 / −26.4 | volume 48, DEPTH 0 / +8, SPEED 64 | A-F116 |
| lfo3_v16_ref, lfo3_v16_d8 | 11 s each | −27.9 / −45.7; −16.2 / −42.0 | volume 16, DEPTH 0 / +8, SPEED 64 | A-F116 |
| lfo3_pan_{d12, dm12, d63} | 11 s each | −15.9 / −34.0…−35.1 | DESTINATION MIXER PAN, SPEED 64, DEPTH +12 / −12 / +63 | A-F117 |
| lfo3_pitch_{d2, d12, d63} | 11 s each | −16.0…−15.9 / −33.7…−32.5 | DESTINATION PLAYBACK PITCH, SPEED 64, DEPTH +2 / +12 / +63 | A-F118 |
| r9_fwd, r9_rev | 10.5 s each | −9.7 / −31.4; −61.9 / −78.7 | S1 on track 9 (volume 50), three notes 3 s apart, REVERSE off / on | A-F119 |
| peq9fx2_a | 19 s | −9.7 / −28.8 | as g2_eq_c on track 9 FX2 | F227 |

Not listed: checks of the step programming (5 s each, silent or one hit), and a first kick take in which an S2 step
left on track 10 played as well (not used).

Analysis (round 5):

- Scene takes: the end of the voice is the last sample above −50 dBFS; 1 ms least-squares gains against the
  no-switch control after aligning 0.2 s before the cut by cross-correlation. Sequenced takes: attacks by template
  matching; per-hit least-squares gain against the first hit in 20 ms windows.
- LFO on volume: as round 4 (10 ms RMS ratio, s = (V·√g − V)/(2·DEPTH)), with V the track volume; a sine fit over a
  log grid of periods. Mode takes: the take is aligned to the reference separately for each note by
  cross-correlation (0.2 s windows), and a sine with the known period (1.0743 s) is fitted per note.
- Pan: the 10 ms RMS ratio g itself (output 1 only).
- Pitch: each 2,048-frame chunk (every 50 ms) is matched against the source sample resampled at 0.1-semitone steps
  around the last estimate (after a quiet gap: ±RANGE in 0.5 steps, then refined), near the predicted source position.
- Step 0 (kick): as S-F063, with a 256-frame template from the first attack; the residual (switch wrap − median
  normal wrap) is matched against the shifted main attack over lags −120 … 0.
- PEQ: F226's sliding-window gain (16 samples, hop 4) against the median of the EQ-off hits 1, 5 and 9.

## Round 6: pan on both outputs, reverse retests, Trigger restart, SYNC list

The unit was **power-cycled** before this round (new app process; every FX slot fresh). **Both outputs** were
recorded: file channel 1 = output 1 (L), channel 2 = output 2 (R); a hard-pan check put about 60 dB between them.
The interface inputs were switched to line level with a lower gain, so absolute levels do not compare with
rounds 3–5. Same MIDI path. Temporary changes, all undone and checked on screen: track 9 LENGTH (33,486 → 2,138),
HOLD (0 → INF), pan, LOOP, REVERSE, the LFO page (DESTINATION, SPEED, DEPTH, SYNC) and FX1/FX2; track 1 LENGTH,
START, LOOP START, REVERSE, FX1/FX2. Two navigation slips opened track 9's SET SLICE page and zoomed its view; it was
zoomed back (no slice was added) and no value changed.

Samples added: **S4**, track 1, a mono snare (commercial), 16,439 frames. "Loop 9" below is S1 on track 9 cut to a
1,216-frame sustained loop (LENGTH 2,138, LOOP ON, HOLD INF), volume 100; "loop 1" is S4 cut to a 1,634-frame loop.

| Take | Length | Peak / RMS dBFS (out 1) | Settings | Shows |
|---|---|---|---|---|
| chk_out2b, chk_pan | 6 s, 7 s | −6.8 / −29.9; −6.8 / −31.6 | S1 hits; pan C, then hard L and hard R | which output is which |
| loop9_ctl2 | 8 s | −6.3 / −12.3 | loop 9, no switch | control for F228 |
| peq4_t9fx1, peq4_t9fx2 | 23.5 s each | −6.3 / −11.3 | loop 9; FX1 / FX2 → 2 BAND EQ at 4 s, NONE 8 s, EQ 12 s, NONE 16 s | F228 |
| peq4_t1fx1, peq4_t1fx2 | 23.5 s each | −6.0 / −14.6; −5.9 / −14.5 | the same on loop 1 | F228 |
| lfopan_d0 | 11 s | −6.3 / −11.5 | loop 9, LFO MIXER PAN, SPEED 64, DEPTH 0 | reference for the pan and volume takes |
| lfopan_{d12, dm12, d32, d63, dm63} | 11 s each | −6.5…−6.3 / −13.8…−12.0 | DEPTH +12 / −12 / +32 / +63 / −63 | A-F120 |
| panstatic | 14 s | −6.3 / −13.0 | loop 9, CC 10 stepped through 0–127 | A-F120 static law |
| rev1_fwd, rev1_rev | 6 s each | −6.1 / −29.9; −6.0 / −29.9 | S4 untrimmed, three notes, REVERSE off / on | A-F121 |
| rev1_rev_s13619 | 6 s | −6.0 / −29.9 | REVERSE on, START 13,619 | A-F121 |
| r9b_fwd, r9b_rev | 10 s each | −6.8 / −28.4; −60.7 / −81.9 | S1 trimmed as in A-F119, volume 100, HOLD 0, REVERSE off / on | A-F122 |
| r9b_rev_holdinf | 10 s | −6.3 / −24.1 | the same reversed, HOLD INF | A-F122 |
| trig_a, trig_b | 14 s each | −5.8 / −12.9; −5.5 / −12.6 | loop 9, LFO MIXER PAN, SPEED 32, DEPTH +32, Trigger; 9 notes each | A-F123 |
| trigvol_a | 15 s | −2.6 / −9.8 | loop 9, LFO MIXER VOLUME, SPEED 32, DEPTH +12, Trigger; 9 notes | A-F123 |
| lfovol100_d0, lfovol100_d32 | 11 s each | −6.3 / −11.5; −2.5 / −10.0 | loop 9, MIXER VOLUME, SPEED 64, DEPTH 0 / +32 | A-F125 |
| lfovel_d0, lfovel_dm32 | 11 s each | −5.2 / −11.5 | loop 9, AMP ENVELOPE VELOCITY, SPEED 64, DEPTH 0 / −32, 20 notes | A-F126 |
| vel_chk | 6 s | −5.3 / −12.1 | loop 9, notes at velocity 100 and 40 alternating | A-F126 control |

Not listed: two silent checks made before the inputs were set to line level, a rough survey of the tracks, a
retrigger-train attempt at the PEQ test (abandoned: hit-to-hit differences were larger than the dip), a first
loop control, and one forward S1 take made with the SET SCALE page open by mistake (no setting changed). The SYNC
list (A-F124) was read off the screen, not recorded.

Analysis (round 6):

- Levels are RMS over exactly one loop period (1,216 or 1,634 frames), so the loop's waveform cancels.
- PEQ (F228): (a) least-squares gain in 16-sample windows of each loop cycle against the median of the cycles before
  the first switch, each cycle start refined to 0.005 sample; (b) RMS ratio in 32-sample blocks against the take
  shifted by a whole number of loop periods (≥ 4,100 samples).
- Pan (A-F120): left and right levels relative to the DEPTH-0 take; pan position p = 64·(1 − gL) when the left is
  below 1, −64·(1 − gR) when the right is.
- Reverse (A-F121): 1,024-frame chunks of the source (or the reversed source) every 512 frames located per hit by
  normalised cross-correlation with a parabolic sub-sample peak; a line through the positions gives the span and
  the recorder rate.
- Trigger restart (A-F123): sound onsets where the voice's first 1,500 samples reappear (normalised correlation >
  0.97); per note a sine with the known period fitted between onset + 30 ms and the next onset − 30 ms.
- SYNC list (A-F124): the SPEED field cropped from the framebuffer after each CC 60 value; identical crops grouped.

## Round 7: LFO destinations, velocity, note-off

Same setup as round 6: both outputs, line level, and the steady loop on track 9. The recorder ran on the computer,
with MIDI sent in the same process at scheduled times. Levels are in dBFS on output 1.

| Capture | Length | Setup | Used for |
|---|---|---|---|
| noteoff1 | 22 s | loop 9; OneShot, then GATE; `8n`, `9n 00`, overlapping notes 8 and 48, repeated notes | S-F070 |
| velsens1 | 18 s | loop 9; VELOCITY 127, 64, 1, 0, 127; note velocities 120, 30 and 80 | S-F071 |
| lfovel | 27 s (truncated by a recorder overrun) | VELOCITY 64; LFO VELOCITY, SPEED 64, DEPTH +32; one 9 s note and 20 short notes | A-F140 |
| lfolen, lfolen2 | 33 s, 17 s | LFO LENGTH, SPEED 64; DEPTH +16, −16 and 0 (9 s notes); −32 and −8 (4.5 s) | A-F141 |
| lfols | 12 s | LFO LOOP START, SPEED 64, DEPTH −16 and +16 | A-F142 |
| lfost, lfostf | 18 s each | LFO START, DEPTH 0, +16 and −16; 16 notes each; Trigger, then Free | A-F143 |
| lfohold | 27 s | HOLD 32, LFO HOLD, Free, DEPTH 0 then +16; 19 notes | A-F144 |

The CC sweeps for S-F069 and A-F145 were read off the screen, not recorded.

Analysis (round 7):

- **Note levels:** RMS over one loop period starting 0.3 s after each onset.
- **Note ends:** where the 10 ms RMS (the larger of the two outputs) falls below −60 dBFS.
- **Restarts:** where the voice's first 1,500 samples reappear (normalised correlation ≥ 0.97).
- **Loop period:** the autocorrelation peak of a 4,096-sample window, searched over a stated lag range.
- **Start offsets:** each note's first 600 samples matched against the DEPTH-0 note, ±3,000 frames.

## Round 8: LFO envelope, send, FX and MIDI destinations, PHASE OFFSET, Trigger On

Same setup as rounds 6–7: both outputs at line level, the steady loop on track 9 (LENGTH 2,138, LOOP ON), with the
recorder and the MIDI sender in one process on the computer. Unless noted: LFO SQUARE, Trigger, SPEED 127; levels in
dBFS on output 1; each note is ended by CC 123.

| Capture | Length | Setup | Used for |
|---|---|---|---|
| att1 | 35 s | LFO ATTACK; HOLD INF, RELEASE 0; ATTACK 32/64/48 at DEPTH 0, ATTACK 32 at ±8, ±16, +32, ATTACK 0 at +16; 2.4 s notes | A-F147 |
| hold1 | 32 s | LFO HOLD; ATTACK 0, RELEASE 0, OneShot; HOLD 32/64, HOLD 32 at ±8, ±16, +32, HOLD 0 at +16 | A-F148 |
| rel1 | 28 s | LFO RELEASE; GATE, 1.0 s notes; RELEASE 32/64, RELEASE 32 at ±16, +8; two notes with DEPTH changed mid-note; a last RELEASE 96 note ran past the end | A-F149 |
| vel1 | 25 s | LFO VELOCITY; VELOCITY 64 at DEPTH 0, ±8, ±16, ±32; VELOCITY 127; VELOCITY 32 at 0 and +16 | A-F150 |
| send0, send1 | 11 s, 13 s | VELOCITY 32; SEND AMOUNT 0/127/64/32(/96) with send FX NONE, then a flat 2 BAND EQ | A-F151 |
| send2 | 17 s | LFO SEND AMOUNT, SEND 64; DEPTH 0, ±16, +32, ±8; one note changed mid-note | A-F151 |
| comp1 | 23 s | FX1 COMPRESSOR as a pure gain stage; LFO OUTPUT GAIN; DEPTH 0, +4, +8, +16, +24, −16, −4; two notes changed mid-note | F230 |
| phase1 | 19 s | LFO PAN, SINE, SPEED 40, DEPTH 0 then +32; PHASE OFFSET 0, 25, 50, 75 | A-F152 |
| phfree | 10 s | as phase1, Free mode; one note, PHASE OFFSET changed to 25, 50, 0 | A-F152 |

MIDI out captures (unit DIN OUT): track 9 on CC1 P3 (12 s); track 16 on CC1 P3 and P1 (5 s and 3 s, transport
stopped); track 16 on CC1 P3 while playing pattern 01 with Trigger On Full and with Full & Half (6 s each); and a
checks after NONE (three 2 s captures; one starts with a buffered burst, the others are empty). Used for S-F072 and S-F073. The FX CC sweeps for F229 were read off the screen, not recorded.

Analysis (round 8):

- **Attack time:** twice the time from the sound onset to half the steady level (RMS over one 1,216-frame loop period).
- **Note length and release:** where the 10 ms RMS (the larger of the two outputs) last exceeds −60 dBFS.
- **Phase:** the pan in 1/64 steps from the L/R RMS ratio over one loop period, calibrated on a DEPTH-0 note; a sine of
  the known period fitted per note (phase1), or, for phfree, per segment between the PHASE OFFSET changes (a one-off
  fit, not in the per-note script).
- **Round 7's lfohold (A-F146):** the 10–90 % rise time of a 2 ms RMS envelope at each note.
- **FX CC sweeps (F229):** the knob's value field cropped from the framebuffer after each CC value, read by glyph
  templates, and checked against the formula.

## Round 9: LFO LENGTH and START scales, Free mode, Sample & Hold, compressor gain, pitch bend

Same unit and rules. Track 9 (sample track) for audio, track 16 (MIDI track, channel 1) for MIDI out. Every setting
was put back and read on screen afterwards. Recordings are kept on the owner's machine and not published.

| Take | Length | Setup | Used for |
|---|---|---|---|
| len3060, len3982 | 20 s, 16 s | LFO LENGTH, SINE, SPEED 64, LOOP ON, HOLD INF; LENGTH 3,060 / 3,982 (loop bodies 2,138 / 3,060); DEPTH 0, −16, −32 (and +16 in len3060 only) | A-F154 |
| st3982 | 10 s | LFO START, LENGTH 3,982, LOOP OFF; first try, reference too short | not used |
| st33486, st21206, st21206b, st11986 | 10–15 s | LFO START, LENGTH 33,486, LOOP OFF, SINE, PHASE OFFSET 25, SPEED 127; START 30,426 / 21,206 / 11,986; DEPTH 0 and +2 … +40, some negative | A-F155 |
| sq11986 | 17 s | as st11986 with SQUARE, Free mode, PHASE OFFSET re-sent per note | A-F155 check |
| comp2 | 15 s | FX1 COMPRESSOR as a pure gain stage, LFO OUTPUT GAIN, VELOCITY 10, SINE PHASE OFFSET 25, SPEED 127; DEPTH 0, +4, +8, +16, +24, +32, +40, 0 | F231 |

MIDI out captures (unit DIN OUT, track 16):
- CC1 P3 (CC #7) with base 64: Free mode, three takes across PLAY and STOP (8–9 s); Sample & Hold while playing (12 s).
  Used for A-F157.
- P BEND and A TOUCH with ACTIVE off: 14 s and 10 s, stopped and playing, with bases 0 and 1,280 / 10. With ACTIVE
  on: 8 s and 6 s. Used for S-F074.

Analysis (round 9):

- **Loop period:** autocorrelation peak over 4,096 frames every 50 ms (round 7's method); the trough is read.
- **Start shift:** for negative DEPTH, the delay from note-on to the sound relative to the fully shifted notes.
  Otherwise, each note's sound onset (−50 dBFS), then its first 3,000 frames matched as a 128-frame log
  envelope inside a DEPTH-0 note, refined by waveform correlation over ±200 frames.
- **Gain:** RMS 0.05–0.25 s after onset against the mean of the DEPTH-0 notes; also in 50 ms steps.
- **MIDI:** CC #7, pitch bend and aftertouch values with their capture times; the step times are the note-ons the
  track sends.

## Round 10: LENGTH positive half, compressor long notes, Lo-Fi PREAMP, Delay TIME

Same unit and rules, track 9 only. Every setting was put back and read on screen afterwards, including once more
after the recording computer restarted mid-round (the unit itself did not restart). Recordings are kept on the owner's
machine and not published.

| Take | Length | Setup | Used for |
|---|---|---|---|
| lenpos1 | 22 s | LFO LENGTH, SINE from 0, SPEED 64, LOOP ON, HOLD INF, LENGTH 2,138; DEPTH 0, +2, +4, +1 | A-F158 |
| csine | 22 s | FX1 COMPRESSOR pure gain, LFO OUTPUT GAIN, SINE PHASE OFFSET 25, SPEED 127, VELOCITY 10, LENGTH 33,486, LOOP ON; DEPTH 0, +40 (7 s), +24 (7 s), 0 | F233 |
| lofi1 | 16.5 s | FX1 LO-FI, PREAMP base 0, LFO PREAMP, as csine with LENGTH 2,138; DEPTH 0, +1, +2, +3, +4, +6, +8, +16, 0 | F234 |
| delay1 | 19 s | FX1 DELAY, TIME base 10 ms, FEEDBACK 0, LFO TIME, SINE PHASE OFFSET 25, SPEED 127, VELOCITY 40, LOOP OFF; a dry note (MIX 0), then MIX 64 at DEPTH 0, +2, +4, +8, +16, +1, +3 | F234 |

Analysis (round 10):

- **Loop period:** as round 9.
- **Pass gain (csine):** the sound onset after each note-on (after ≥ 0.15 s below −70 dBFS); the RMS of each whole
  loop pass against one whole pass of the DEPTH-0 note (all passes play the same audio); a grid fit of start phase and period.
- **Loop gain (lofi1):** RMS over whole 1,216-frame loop periods, 0.1–0.4 s after onset, against the first DEPTH-0
  note.
- **Echo lag (delay1):** each note aligned to the dry note on its direct sound, the scaled dry note subtracted, and
  the residual correlated against the dry note.

## Round 11: volume and velocity laws, transport in, insert effects

Same unit (fresh boot) and rules: RAM only, nothing saved, every setting put back and read on screen, and the
settings file and app process checked before and after. Track 9 (S1) for the volume work, track 1 (S4, a snare
looped over its whole 16,438-frame length) for the effects. Recordings are kept on the owner's machine and not
published.

| Take | Length | Setup | Used for |
|---|---|---|---|
| tr | 41 s | No audio. FA, FC, FB, FC, SPP 8, FB, FC on DIN under SYNC INTERNAL; ten screen grabs and a MIDI-out capture | S-F080 |
| vtest | 3.5 s | Track 9, one note at VOLUME 100, level check | — |
| volA | 32 s | Track 9, single notes at VOLUME 127, 100, 75, 50, 25, 10, twice | A-F170 |
| velB | 32 s | Track 9, VOLUME 100, single notes at VELOCITY 127, 100, 75, 50, 25, 10, 1, twice | A-F171 |
| volC | 34 s | Track 9, single notes at VOLUME 1, 2, 3, 5, 10 (noise-limited, superseded by volD) | — |
| volD | 30 s | Track 9, one held note (LOOP ON, HOLD INF), VOLUME 100 then 10, 5, 3, 2, 1, 0, 1, 100 every 3 s | A-F170 |
| flt1 | 24.5 s | Track 9, FX1 FILTER CUTOFF steps; too little content above 100 Hz to use | — |
| t1loop | 5 s | Track 1 held loop, level and spectrum check | — |
| flt2, hpf12, hpf24, bpf12, bpf24 | 9–21 s | FX1 FILTER: LPF/HPF/BPF, 12 and 24 dB, CUTOFF, RESONANCE, GAIN, MIX | F240 |
| eqs, eqq, eqp, eqs2, eqs3, eqs4 | 6–11 s | FX1 2 BAND EQ: PEAK, LO/HI-SHELF gains, frequencies and Q, at three input levels | F241, F242 |
| dst, dyn | 14 s, 9 s | FX1 DISTORTION: DRIVE, TONE, LO/HI FREQ; DYNAMICS | F243 |
| cho, cho2 | 18 s, 10 s | FX1 CHORUS: RATE, WIDTH, DELAY, PHASE | F244 |
| fla | 17 s | FX1 FLANGER: RATE, WIDTH, DELAY (FEEDBACK 0) | F245 |
| phs, phm, phs2 | 13–25 s | FX1 PHASER: FREQUENCY, FEEDBACK with WIDTH 0; slow sweeps at RATE CC 1 with WIDTH 127 and 40 | F246 |

Each effects take started with the track's VOLUME, VELOCITY and FX1 knobs set by CC, then one held note, then CC
changes between loop passes, then all-notes-off and the starting values sent back. FX1's TYPE (and the Filter's
TYPE/SLOPE) were chosen on the touch screen before the take; off-grid defaults were restored afterwards with the
encoders (SHIFT for single steps).

Analysis (round 11):

- **Note gain (volA, velB):** each note aligned to the reference note over its whole waveform (±3,000 frames), then
  a least-squares gain. A first-onset alignment left a constant −2.2 dB bias and was dropped.
- **Pass gain (volD):** the held note's passes (32,562 frames) split at the loop period; each pass fitted against a
  VOLUME-100 pass.
- **Effects:** passes split at the loop period; each pass's CC state and whether a change fell inside it are logged,
  and only clean passes are used. Fixed effects: band |H| as in F240's method; time-domain fits against the models
  left a −24 dB residual from a sub-sample latency, so only magnitudes are compared. Chorus/Flanger: delay traces;
  Phaser sweep: per-pass band responses (the F-effects ledger gives the details).

**MIDI interface hangs.** The USB audio/MIDI interface on the recording computer stopped passing MIDI to the unit twice in
this project, and both times a replug fixed it:
- Round 7 (2026-12-16, late): every input recorded exact zeros and MIDI stopped both ways (the unit's DIN receive
  counter froze). What was sent just before it was not logged.
- Round 11, about 04:45 UTC, at the start of the first phs take. Just before it: the take's opening burst of about ten
  CCs on channel 1, 30 ms apart. The first CCs arrived (the Phaser RATE changed), then nothing: the unit's DIN receive
  counter stopped, the take was silent, and the restore CCs did not arrive (track 1 was left with LOOP ON until it was
  put back by hand). After the replug the counter moved again and a test note sounded. Later takes used 80–100 ms
  between CCs and ran clean; phs was then taken again.

## Round 12: saturation point, Distortion DYNAMICS, Flanger FEEDBACK, fast Phaser, LFO pause

Same unit, setup and rules as round 11. Track 1 (S4, looped over 16,438 frames, HOLD INF) for audio, and track 16
(MIDI track) for MIDI out. CCs were sent about 100 ms apart (never less than 99 ms), and the interface did not hang. Every setting was set
back and read on screen, and the final HOME screen grab was byte-identical to the first. Recordings are kept on the
owner's machine and not published.

| Take | Length | Setup | Used for |
|---|---|---|---|
| tr2 | 14 s | No audio. Under SYNC INTERNAL: FA, 1.5 s, F8 at 120 BPM for 8 s, FC; seven screen grabs (plus one before) and the MIDI-out log; DIN counters before and after | S-F081 |
| sat1 | 24 s | FX1 Filter as a gain stage (LPF, CUTOFF 127, RES CC 6, MIX 127), GAIN CC 85 vs 127; VELOCITY (CC 26) stepped 127 … 20 under the held note | A-F172; F247 (its passes at VELOCITY 127 agree with sat2; the level did not change with VELOCITY) |
| sat2 | 22 s | As sat1 at VELOCITY 127; VOLUME (CC 7) 127, 100, 80, 64, 50, 40, 32, with a GAIN 85 / 127 pair at each | F247 |
| dyn2 | 24 s | FX1 Distortion, VELOCITY 40, VOLUME 100; MIX 0, then DRIVE 0 with DYNAMICS 0, 8, 16, 32, 48, 64, 96, 127; DRIVE 32 with DYNAMICS 0, 32, 64, 127 | F248 |
| flfb | 22 s | FX1 Flanger, RATE 63, DELAY 64; MIX 0, then WIDTH 0 with FEEDBACK 0, 32, 64, 100, 127; WIDTH 127 with FEEDBACK 0, 64, 100, 127 | F249 |
| phf | 21 s | FX1 Phaser, WIDTH 127, FREQUENCY 64; MIX 0, then RATE CC 6, 24, 48, 96 (12, 10, 8, 8 passes held; 11, 9, 7, 7 clean; 10, 8, 6, 6 used) | F250 |
| lfopz | 23 s | MIDI out only. Track 16 LFO → CC1 P3 (base 64), SINE, SPEED 21, DEPTH 63, Free; PLAY, PLAY (pause), PLAY (resume), STOP, PLAY, STOP from the panel; three screen grabs | A-F173 |

Restores that needed more than the CC: an FX's knob values stay with the track after the FX is set to NONE. The
Filter's CUTOFF read 1005 after CC 72 and the Phaser's RATE read 1.90 after CC 24. Both were stepped back by the
encoder (SHIFT, fine steps) to 997.8 and 2.00 before FX1 was set to NONE.

## Round 13: swept Flanger FEEDBACK, slowest Phaser RATE

Same unit, setup and rules as round 12 (track 1, loop 16,438 frames, HOLD INF; CCs 98 ms or more apart; RAM only,
nothing saved; guard before and after each take). FX1's TYPE was chosen on the touch screen. Afterwards the CC
restores were read on screen: the Flanger page matched its pre-take grab byte for byte. The Phaser RATE read 1.90
after CC 24, as in round 12, and was stepped back to 2.00 (SHIFT, encoder 1, +10), again matching the earlier grab.
FX1 was then set to NONE (that screen matched round 12's), and the unit was left on HOME with track 1 selected. The
final HOME grab differs from the session's first in 13 bytes of anti-aliasing. It is byte-identical to round 11 and
12 HOME grabs taken on the same path, so it is a rendering variant, not a setting.

| Take | Length | Setup | Used for |
|---|---|---|---|
| flsw | 30 s | FX1 Flanger, VELOCITY 40, RATE CC 63, WIDTH 127, PHASE 0, DELAY 64; MIX 0 (4 clean passes), then MIX 127 with FEEDBACK 0, 32, 64, 100, 127, 0 (11 passes each) | F251 |
| phsl | 21 s | FX1 Phaser, VELOCITY 40, RATE CC 6, WIDTH 127, PHASE 0, FREQUENCY 64, FEEDBACK 0; MIX 0 (4 clean passes), then MIX 127 for 42 passes | F252 |

Not tried, on purpose: COUNT IN and the global sync setting (either might write the settings file), and the MASTER
knob (front panel).

## Round 14: MASTER knob, sync source (owner at the unit)

Fresh boot, owner present for about 20 minutes. Baseline and final guard identical (settings md5, reserve4 erased, app
pid and threads). Track 1, CCs 100 ms or more apart, RAM only, nothing saved. The owner turned MASTER and the
interface gains and changed SYNC SOURCE SELECT; each was put back (MASTER to noon, gains to about 1/8 line,
INTERNAL on screen). The Filter page was restored to its pre-take grab values (CUTOFF stepped back to 997.8 as in
round 12) and FX1 set to NONE. For the count-in take the owner set COUNT IN to 1 BAR and back to OFF (checked on
screen); track 16's LFO (DESTINATION, Mode, CC #7 base) was set in RAM and put back, each field checked on screen. The
final HOME grab is byte-identical to the session's first. Settings md5 back at the baseline after each owner change.

| Take | Length | Setup | Used for |
|---|---|---|---|
| m_ref, m_down, m_9, m_3, m_noon2 | 7.5 s each | F247 probe (FX1 Filter as a gain, VOLUME 127, held loop), GAIN 85 then 127; MASTER noon, fully down, 9 o'clock, 3 o'clock, noon | F253 |
| z_noon, z_3, z_full | 7.5 s each | the same with the interface gain at zero; MASTER noon, 3 o'clock, fully up | F253 |
| trs | 14 s | No audio. SYNC SOURCE SELECT = DIN MIDI: FA, 1.5 s, F8 at 120 BPM for 8 s, FC; seven screen grabs and the MIDI-out log | S-F082 |
| ci1 | 14 s | MIDI out only. COUNT IN 1 BAR; track 16 LFO → CC1 P3 (base 64), SINE, SPEED 21, DEPTH 63, Free; PLAY, STOP from the panel; four screen grabs | A-F174 |
