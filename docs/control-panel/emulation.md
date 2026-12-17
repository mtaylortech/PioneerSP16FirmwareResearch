# How the emulated checks were made, and their limits

Part of [Control panel protocol in firmware 1.60](README.md). Labels and finding IDs are
explained there. The scripts are published as reference code in
[`tools/panel/verify/`](../../tools/panel/verify/README.md).

## What ran

The unchanged 1.60 `EP085_Main_R` ran as a user-mode ARM process under **Qiling 1.4.6 on
Unicorn 2.1.4**:

- **Base harness.** It started from the application-emulation harness in
  [`emulation/app/`](../../emulation/app/README.md), with that harness's baseline options
  (`--library-aliases --high-loader --null-audio --local-ipc --epoll-fixture --fast
  --correct-arm-tls`).
- **Guest files.** The application's own libraries came from a guest root filesystem copied from
  the decoded 1.60 update. The copy script checks the SHA-256 of the application.
- **No display.** There was no X display in these runs, so screens were not observed. Milestones
  are at thread and function level (P-F31).
- **What was added for the panel:**

| Addition | What it does |
|---|---|
| Simulated panel on `/dev/subucom_spi0.1` (`queued_panel.py`, plus the ioctl handler in each run script) | Holds one 128-byte wire record at a time. It is readable through a pipe token, so `epoll` wakes the application, and `read()` must ask for exactly 128 bytes. The run script feeds records at a set spacing and answers the setup and timer ioctls with 0. It captures every `ioctl(0x40107000)`: the descriptor is decoded, and the 128 bytes at `tx_buf` are logged as a full frame or as a diff against the previous frame |
| Stub on `/dev/cdc_spi2.0` | Opens and accepts its ioctls, but is never readable. Without it `UIThread::run` exits at `epoll_ctl`, and nothing is ever sent (P-F31, P-F34) |
| Hooks | Logged without changing anything: the converter, the walker, the control update functions (`UIButton::update`, `UIPad::update`, `UIVolume::update`, the encoder functions) with their observer lists, and the output producer. The producer hooks log each LED provider's answer (k, on, flag, colour) and the interceptor list |
| Scope guards | Guest network calls denied. Guest file writes allowed only inside the scratch root filesystem. Host writes only to the experiment's scratch folder |

The application opened the panel as fd 5; all nine setup and timer ioctls returned 0; `UIThread`
stayed in its `epoll` loop; and project and worker threads started about 60–63 s in, with no
guest memory faults in 70–90 s runs (P-F31). Input observers registered only **84–87 s** into a
run (load-dependent), so stimuli were sent after that (P-F37).

## How a check was judged

Each emulated hypothesis followed the same pattern:

1. **C0: static prediction first.** The rows used were re-derived from the code, and the
   predictions were written to a file before the run. For the TRACK and PLAY checks the file was
   hashed before the first run, so those are **blind** predictions (P-F44, P-F47).
2. **Run with stimuli.** Each trigger is a burst of identical type-1 records ("hold"), followed by
   neutral records ("gap").
3. **Matched control run.** The same timeline, with every stimulus record replaced by a neutral one.
4. **Reconciler.** A host-side script compares each stimulus window with the predictions. The
   strict version (P-F46) also flags any unpredicted change in output bytes `0x01`–`0x76` (EXTRA).
   The only exemption is the idle pad blink, and only when the control run shows it in the same
   phase.
5. **Failing cases.** These must be caught:
   - twins shifted by one field;
   - bad-CRC twins;
   - predictions deliberately planted wrong (by the worker and, separately, by the reviewer).
6. **Independent re-run.** A reviewer re-ran the check in its own scratch area, often with its own
   extra stimuli, before anything became a finding.

Blind spots that are documented:

- the strict reconciler does not check `0x00` or `0x77`–`0x7B`, which the raw diff covers;
- two results were explained only after they were seen (the k30 bar LED and the STEP 1 colour),
  and they are labelled that way (P-F48, P-F49).

## The dispatch stubs

PLAY and STEP 1 changed no output in the plain harness. The reason is that the sequencer hands
its work to `infra::AsyncTaskBox` objects:

- **PLAY.** `Sequencer::playPauseSequence` returns early when the box's thread-id word
  `[[Sequencer+0x1888]+0x18]` is 0. Otherwise it runs the change inline only if the caller is
  that thread.
- **STEP.** `setStepSequenceData` does the same with the box at `Sequencer+0x1850`, thread id at
  `+0x1868`. Otherwise it posts a task.

In the harness both words read 0, and no posted task ever ran (P-F47, P-F50).

The P-H17 stubs write the **caller's own thread id** into the box's thread-id word:

- only while the trigger's own call is in progress (entry `0x197fd0` / `0x19bb74`);
- restored at the handler's return (`0x1d191c`, `0x1d1a90`, `0x1e2d60`);
- no output state is touched;
- every write and restore is logged.

With the stubs armed, PLAY and STEP 1 hit exactly their predicted bits in two worker runs and
in the reviewer's independent run (P-F49). The checks that keep this honest (P-F50):

| Check | Result |
|---|---|
| Stubs off | PLAY returns early twice; STEP posts a task that never runs; no output change |
| Stubs armed, neutral records | the stubs fire 0 times; no change. This check is weak by construction, because the stubs are tied to the trigger's call sites |
| Stub written to the neighbouring word (`+0x1c`) | no change |
| Planted wrong bits or colours | MISMATCH |
| Planted extra bytes | EXTRA |

These results therefore say: *given* that the sequencer's work runs on the calling thread, the
application drives these output bits. What sets the thread-id words on a real unit was traced
later (P-F93, static): one bind routine (`0x504b58`) stores the **calling thread's** id, and the
audio thread calls it on the blocks it processes in the normal running states, in
`HexaTrackAudioSystem::processBlock` for the PLAY box and at the end of `Sequencer::processBlock`
for the STEP box, then runs the queued tasks. So on a unit PLAY and STEP from UIThread are
*likely* posted and run by the audio thread at a later block; the stubs
ran the same calls inline on UIThread instead. A stub-free emulated check needs the audio
callback (or at least those two processBlock calls) to run in the harness. Pads and button 15 were not pursued
([output-frame.md](output-frame.md#output-gates-for-the-silent-controls)).

## What the emulated results do not show

- **Anything about hardware.** No panel, no SPI timing, no XREADY. The send rate follows the
  host clock.
- **The panel MCUs.** They were not emulated. Their behaviour comes from static reading only.
- **Audio, project data and calibration.** There was no audio engine (a null ALSA device), no
  project file and no pad-calibration file. Controls that depend on those stayed silent or took
  a fallback path.
- **Screens.** There was no display, so screen changes were not observed in these runs.

## Practical notes for re-running

- The scripts need your own copy of the 1.60 application and its decoded root filesystem. Neither
  is included.
- They were written for macOS with a Python 3.10 virtual environment holding Qiling 1.4.6,
  Unicorn 2.1.4 and gevent.
- **Unicorn's JIT dies with SIGILL inside a macOS sandbox profile.** If you run under a sandboxed
  agent, run the interpreter outside the sandbox. With Claude Code's `excludedCommands`, note
  that a command with a file redirect (`> file`) stays sandboxed, so let the script write its own
  logs.
- Allow at least 150 s per run, because observers register at about 85 s.
