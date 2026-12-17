# tools/panel/verify — emulator scripts behind the emulated panel findings (REFERENCE CODE)

> **This is reference code. It will not run as-is.** These are the scripts that produced the
> emulated control-panel findings (P-F31–P-F50, and P-F94 from a later desk run), published so a successor can see exactly how each
> check was made and adapt it. They need your own copy of the 1.60 application and its decoded root
> filesystem (neither is included), and they were built on macOS. Read
> [../../../DISCLAIMER.md](../../../DISCLAIMER.md) and [docs/control-panel/emulation.md](../../../docs/control-panel/emulation.md).

The scripts are copied unchanged from the research loop's cycle folders, except
`prepare_rootfs.py` (a host path became an environment variable). See the
[EDIT-LOG](../../../research-notes/P-control-panel/EDIT-LOG.md) for hashes. Comments inside them
use the research loop's own IDs and paths: `F06` there is `P-F06` here, `H17` is `P-H17`, and
`experiments/<id>/` is the cycle folder the script came from.

| Folder | Hypothesis | What it does | Findings |
|---|---|---|---|
| [`upstream/`](upstream/) | — | `probe.py` (a copy of the application-emulator probe from [emulation/app/](../../../emulation/app/README.md) at an earlier state), `queued_panel.py` (the simulated panel device), `prepare_rootfs.py` (the original root-filesystem builder) | — |
| [`prepare_rootfs.py`](prepare_rootfs.py) | — | Builds the disposable guest root in `scratch/rootfs` from your decoded 1.60 payloads and checks the application's SHA-256 | — |
| [`H10_transport/`](H10_transport/) | P-H10 | Runs the application with the simulated panel and captures every `SUBUCOM_IOC_MESSAGE` frame; `h10_check_frames.py` checks each frame (type, length, `0xAA`, CRC) | P-F31–P-F34 |
| [`H11_input_map/`](H11_input_map/) | P-H11 | Injects chosen type-1 records and logs which control and observer each one reaches; `h11_reconcile.py` compares with `h11_predictions.tsv` | P-F35–P-F39 |
| [`H15_output_map/`](H15_output_map/) | P-H15 | Adds output-producer hooks and per-frame Tx diffs; stimulus set T (TRACK) and the strict EXTRA-checking reconciler | P-F40–P-F46 |
| [`H17_stubbed_output/`](H17_stubbed_output/) | P-H17 | Adds the disclosed `AsyncTaskBox` dispatch stubs (`--stubs play,step`) and their neighbour-offset control (`--stub-box-off 0x1c`) | P-F47–P-F50 |
| [`stubfree_output/`](stubfree_output/README.md) | (2026-12-17) | P-H17's script with the stubs off, an early audio start, a Qiling futex fix and a Latin-only font scan; reconciled with P-H17's reconciler and expectations. Not from the loop | P-F94 |

Each run script is a superset of the one before it (H17 contains H15, which contains H11, which
contains H10). Their docstrings list the changes.

## Setting up a run (what the research did)

Requirements: Python 3.10 with Qiling 1.4.6, Unicorn 2.1.4 and gevent (the same environment as
[emulation/app/](../../../emulation/app/README.md)). Allow 150 s or more of wall time per run.

1. Make one working folder. Copy into it: `upstream/`, `prepare_rootfs.py`, the run script and its
   reconciler, and the prediction/expect TSVs into `scratch/`.
2. `SP16_PAYLOADS=/path/to/decoded/1.60/payloads python3 -I prepare_rootfs.py`. This copies files
   only and never runs vendor scripts.
3. Create `scratch/fixtures/null-device` (empty) and `scratch/fixtures/full-device` (65,536 zero
   bytes), and `scratch/logs/`.
4. Run with the emulator's Python, **outside** any macOS sandbox profile (Unicorn's JIT dies with
   SIGILL inside one), and without a shell redirect if an agent sandbox decides on the command line:

   ```sh
   # P-H17, as run in cycle 20 (run2 is the same; run3ctl adds --control;
   # run4nostub drops --stubs; run5nbr adds --stub-box-off 0x1c)
   python -u h17_output_map.py --label run1 --stimuli S01,S02,S03 --seconds 150 \
       --spacing 2.0 --baseline 600 --go-after-regs 111 --post-reg-neutral 3 \
       --fast-spacing 0.1 --stubs play,step 2>&1
   python3 h17_reconcile.py run1 --control run3ctl --out run1-r2reconcile-ctl.json

   # P-H15 retry (cycle 17): add --control and label run2ctl for the control run
   python -u h15r2_output_map.py --label run1 --stimuli T --seconds 120 --spacing 2.0 \
       --baseline 600 --go-after-regs 111 --post-reg-neutral 30 --fast-spacing 0.1 2>&1
   python3 h15r2_reconcile.py run1 --control run2ctl

   # P-H10 (cycle 14); controls: --no-panel or --no-cdc-stub with --seconds 30
   python -u h10_tx_capture.py --label run4 --seconds 90 2>&1
   python3 -I h10_check_frames.py run4
   ```

   `--go-after-regs 111` waits until the application has registered its button observers (about
   85–115 s, depending on load) before the stimuli start.
5. Planted-error checks: the reconcilers take `--plant "<window>=<expect>"`, for example
   `--plant "S02_play_a=0x6a.4:0>1"`. A correct reconciler must report MISMATCH.

Outputs go to `scratch/` only: `<label>-events.jsonl` (hooks, Tx frames, stub writes),
`<label>-plan.json` (the stimulus timeline), `<label>-result.json`, and the reconciler reports.

## Scope guards in the scripts

The run scripts run the guest with network calls denied and file writes confined to
`scratch/rootfs`. The host side writes only to `scratch/`. These guards were part of the research
loop's safety rules. Keep them if you adapt the code.

License: MIT ([LICENSE](../../../LICENSE)), for the contributors' own code. Addresses refer to
Pioneer's 1.60 binary, which is not included.
