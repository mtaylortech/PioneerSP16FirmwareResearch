# stubfree_output/ — PLAY and STEP 1 without the dispatch stubs (P-F94)

Reference code, like the rest of [`tools/panel/verify/`](../README.md): it needs your own 1.60
application and decoded root filesystem and will not run as-is. Desk-only run of 2026-12-17, in a
Linux container with the same Python 3.10 / Qiling 1.4.6 / Unicorn 2.1.4 / gevent 24.11.1 as the
loop's macOS environment. Not reviewed by the research loop's critic.

`stubfree_output_map.py` is [`../H17_stubbed_output/h17_output_map.py`](../H17_stubbed_output/h17_output_map.py)
(sha256 `d6be703b…`, unchanged base) with additive changes (two base lines were rewrapped without changing behaviour). It is kept exactly as run (sha256
`1a0ea329…`), so it still carries the diagnostic hooks used to find the blockers. The
P-H17 dispatch stubs stay in the file but were **off** in every run here (no `--stubs`). Additions:

| Addition | Why |
|---|---|
| Audio-side hooks (`P94_DIAG`): `HexaTrackAudioSystem::processBlock` `0x1c12a0`, `Sequencer::processBlock` `0x191218`, box bind `0x504b58` / drain `0x504eec`, the PLAY task run `0x197308`, juce `AudioDeviceManager` callback paths, start-up landmarks | Log only |
| `--early-audio-start` | At `0x57204c` (main thread, the model factory has just returned) call the model's vt slot 50 (`0x1b5b84`: vt slot 2 with argument 1 on each entry of the list at `+0x488`, then the processor set on the player at `+0x268`, then `AudioDeviceManager::addAudioCallback` `0x591cb4`) and resume. The main thread then goes on building the UI, so audio starts before the UI instead of after it. A unit makes the same call at `0x5721a8` in `LiveSamplerApplication::initialise` after building the UI. The emulator never gets there: with no X display it faults in libX11 (NULL `Display`, `+0x4d0`) about 19 min into a run |
| `/etc/fonts/fonts.conf` mapped to `scratch/latin-fonts.conf` | The rootfs `fonts.conf` with `<dir>/usr/share/fonts</dir>` changed to `<dir>/root/font-fixture</dir>`, a folder holding a copy of `Pioneer_ISO8859_18.bdf` only. The full 16 MB of BDF fonts would make the emulated fontconfig scan take an estimated 40 min |
| `futex` wrapper | Qiling 1.4.6 answers `FUTEX_REQUEUE`/`FUTEX_CMP_REQUEUE` with 0 and wakes no one, so `pthread_cond_broadcast` never woke the `AudioWorkerSC3`/`SC4` threads and the audio thread waited forever in its first block (`0x1539c8`, 1 µs sleeps until the done count reaches the job count). The wrapper answers `-EINVAL`, and the guest's glibc then falls back to `FUTEX_WAKE` all |
| `--go-after-hook NAME:N` | Hold the stimuli until hook NAME has fired N times (here 20 audio blocks) |
| read-only `open` logging, `nanosleep` caller logging | Log only |

Run (both stimulus runs used the same flags; the control adds `--control`):

```sh
python -u stubfree_output_map.py --label p94r2 --early-audio-start --stimuli S01,S02,S03 \
    --seconds 420 --spacing 8.0 --baseline 600 --go-after-regs 111 \
    --go-after-hook AUD_HTAS_processBlock:20 --post-reg-neutral 3 --fast-spacing 0.1 2>&1
python3 ../H17_stubbed_output/h17_reconcile.py p94r2 --n 6 --control p94ctl
```

`evidence/` holds the reconciler reports, an extract of the three runs' events (`runs-extract.json`:
options, outcome, hook counts and the dispatch, audio-thread and Tx-diff events), and the
latency-window declaration (written after the first run, before the second run's stimuli), and the three planted-error reports (`p94r2-plant1..3.json`). Run `p94p` used `--seconds 800`.
Paths were replaced by `<work>`.
