#!/usr/bin/env python3
"""Run a sequence of injector actions in ONE install/revert cycle, and log every step.

    do.py [--out DIR] ACTION ...

Actions (run in order):
  tap:X,Y          touch the screen at pixel X,Y (800x480, origin top left)
  wait:S           sleep S seconds (let the screen redraw before a grab: 0.6 s is enough for most pages)
  grab:NAME        save the screen as DIR/NAME.png
  press:A[+B...]   press and release buttons together (names from docs/control-panel/data/input-map.tsv: HOME,
                   BACK, SHIFT, PLAY, STEP 1, k10, ...); press:SHIFT+PATTERN holds both
  hold:A / release:A   hold a button across later actions (for example hold:SHIFT enc:3,+1 release:SHIFT)
  enc:E,N          turn encoder E (1-6, or push) by N detents (clockwise +)
  pad:N,V          hit pad N (1-16) with raw pressure V (60-1023)
  leds:NAME        save the decoded LED output frame as DIR/NAME-leds.json

Example (open the MIXER page, look, go back home):
    do.py tap:600,60 wait:0.6 grab:mixer press:HOME wait:0.5 grab:home
DIR defaults to ./sp16-run; the log is DIR/do.log. Plan the undo of every change before you run it: the injector
restores its own bytes, not the settings your presses change.
"""
import json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inject import Injector  # noqa: E402


def main(argv):
    out = "sp16-run"
    if argv[:1] == ["--out"]:
        out, argv = argv[1], argv[2:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 0
    os.makedirs(out, exist_ok=True)
    logf = open(os.path.join(out, "do.log"), "a")

    def log(*a):
        s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
        print(s, flush=True); logf.write(s + "\n"); logf.flush()

    with Injector(shots=out) as sp:
        tp = sp.touch_params()
        log("BEGIN", " ".join(argv))
        for a in argv:
            k, _, v = a.partition(":")
            if k == "tap":
                x, y = map(int, v.split(",")); log("tap", (x, y), "raw", sp.touch(x, y, p=tp))
            elif k == "wait":
                time.sleep(float(v))
            elif k == "grab":
                log("grab", sp.grab(os.path.join(out, "%s.png" % v)))
            elif k == "press":
                sp.press(*v.split("+")); log("press", v)
            elif k == "hold":
                sp.hold(v); log("hold", v)
            elif k == "release":
                sp.release(v); log("release", v)
            elif k == "enc":
                e, d = v.split(","); sp.encoder(e, int(d)); log("encoder", e, d)
            elif k == "pad":
                n, vel = map(int, v.split(",")); sp.pad(n, vel); log("pad", n, vel)
            elif k == "leds":
                f = sp.tx_frame(); d = sp.leds()
                with open(os.path.join(out, "%s-leds.json" % v), "w") as fh:
                    json.dump({"hex": f.hex(), "parsed": d}, fh, default=str)
                log("leds", v, "on", d["on"], "second", d["second"], "b66-68,6e", d["b66"], d["b67"], d["b68"], d["b6e"])
            else:
                raise SystemExit("unknown action " + a)
        log("END", sp.status())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
