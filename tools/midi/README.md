# tools/midi/

These tools were used for the MIDI clock and transport tests in
[docs/sequencer/locks-and-midi-clock.md](../../docs/sequencer/locks-and-midi-clock.md). Nothing is written to the unit.

| File | Runs on | What |
|---|---|---|
| `cmidi.py` | macOS, Python 3, nothing to install (CoreMIDI via ctypes) | Sends Start/Continue/Stop, SPP, notes and a sleep-paced 24-ppqn clock to one MIDI destination. Logs every MIDI source the whole time |
| `tempo_watch.py` | The unit, Python 2.4, over netdbg SSH | Read-only. Prints ClockManager +0xd0 / +0xd8 (the tempo value) whenever it changes, polling `/proc/<pid>/mem` every 10 ms. No ptrace |

**cmidi.py:**

```
python3 cmidi.py ports                               # list sources and destinations
python3 cmidi.py run 0 "start; clock 120 8; clock 200 8; stop" m1.log
```

- Commands are separated by `;`: `start`, `cont`, `stop`, `spp <16ths>`, `clock <bpm> <secs>`, `wait <secs>`, `note <n> <vel>`.
- Log lines are `OUT <t> <what>`, `IN <t> src<i> <hex>`, and `IN-F8 <second> src<i> <count>`. F8 bytes are only counted per second, so
  the jitter of single ticks is not recorded.
- The clock is paced by `time.sleep` on the Mac, so expect around a millisecond of jitter.

**tempo_watch.py:**

```
sp16ssh 'python - $(pidof EP085_Main_R) <clockmanager_hex> 40' < tempo_watch.py
```

- It refuses to run unless the object's vtable is the 1.60 ClockManager (`0x860ebc`).
- Find the ClockManager address with `../ramwrite/tempo_write.py <pid> find`.
- The unit's wall clock is not set, so use only the differences between the printed times.
