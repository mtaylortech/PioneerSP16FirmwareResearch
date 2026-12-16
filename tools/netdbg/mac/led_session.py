#!/usr/bin/env python3
"""Send our own LED frames to the SP-16 panel for a short, timed session, then hand the panel back to the stock app.

Run on the computer, with the netdbg stick running on the unit and someone watching (ideally filming) the panel:

    python3 led_session.py [--dry-run] [--out DIR]

How the application is "stopped": it is FROZEN with SIGSTOP and continued with SIGCONT. It is not killed and not
restarted, so nothing it holds in RAM (the open project, unsaved edits, settings) is lost, it runs no exit code, and it
writes nothing. Its panel set-up stays in the driver, so led_unit.py only passes frames and reads records.
Audio, screen, pads and MIDI stop while it is frozen and come back on SIGCONT (seen on this unit on 2026-12-15 after an
accidental 1.5-minute stop).

Safety net, in this order:
  1. before SIGSTOP, a detached `sleep N; kill -CONT <pid>` is started on the unit, so the app resumes by itself even if
     this script, the computer or the cable dies (N = AUTO_RESUME_S);
  2. this script sends SIGCONT in a `finally`;
  3. byte 0 of every frame is 2 (checked here, and again on the unit): a byte 0 of 0xF0 or more would latch PANELCOM2
     into update mode until power-off;
  4. if all else fails: a power cycle restores the unit (nothing here touches flash or settings).
Each step lights one STEP key in white as a step counter (STEP n = step n), so whoever watches can say what they saw.
"""
import argparse, datetime, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "panel"))
import panel_frames as pf   # noqa: E402

HOST = os.environ.get("SP16_HOST", "10.16.16.2")
KEY = os.environ.get("SP16_KEY") or next(
    (k for k in (os.path.expanduser("~/.ssh/sp16_netdbg"),
                 os.path.expanduser("~/Code_Projects/SP16NetDebug/keys/sp16_netdbg")) if os.path.exists(k)), None)
AUTO_RESUME_S = 300
UNIT_PY = open(os.path.join(HERE, "led_unit.py"), "rb").read()
SSH = ["ssh", "-i", KEY or "", "-o", "IdentitiesOnly=yes", "-o", "KexAlgorithms=+diffie-hellman-group1-sha1",
       "-o", "HostKeyAlgorithms=+ssh-rsa", "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa", "-o", "StrictHostKeyChecking=no",
       "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes",
       "root@" + HOST]


def unit(cmd, stdin=None, timeout=180):
    r = subprocess.run(SSH + ["export PATH=/sbin:/usr/sbin:/bin:/usr/bin; " + cmd], input=stdin,
                       capture_output=True, timeout=timeout)
    return r.returncode, r.stdout.decode(errors="replace"), r.stderr.decode(errors="replace")


WHITE = (40, 40, 40)
ALL_SINGLE = list(pf.SINGLE_LEDS)
WITH_SECOND = [k for k, v in pf.SINGLE_LEDS.items() if v[1]]


def frame(step, pads=None, steps_rgb=None, on=(), flag=(), b66=0, b67=0, b68=0, b6e=4):
    rgb = {}
    for k in range(16, 32):
        if pads: rgb[k] = pads
    for k in range(16):
        if steps_rgb: rgb[k] = steps_rgb
    rgb[step - 1] = WHITE                       # step counter: STEP n lit white during step n
    f = pf.build_output(rgb=rgb, on=on, flag=flag, b66=b66, b67=b67, b68=b68, b6e=b6e)
    assert f[0] == 2 and len(f) == 128 and pf.crc_ok(f)
    return bytes(f)


def plan(app_frame):
    blue, white = (0, 0, 60), (60, 60, 60)
    s = []
    s.append(("baseline: the app's own last frame, re-sent (nothing should change)", app_frame, 6))
    s.append(("hello: all pads blue, every single LED on, no second bits, 0x6E=4",
              frame(2, pads=blue, on=ALL_SINGLE), 8))
    s.append(("second bits: as step 2 plus every second bit set (which LEDs dim or blink?)",
              frame(3, pads=blue, on=ALL_SINGLE, flag=WITH_SECOND), 8))
    for i, lvl in enumerate((4, 3, 2, 1, 0)):
        s.append(("0x6E=%d: pads white, every single LED on (brightness?)" % lvl,
                  frame(4 + i, pads=white, on=ALL_SINGLE, b6e=lvl), 6))
    s.append(("0x66 b0=1 (P7.5; input 0x3E b0 should echo 1)", frame(9, pads=blue, on=ALL_SINGLE, b66=1), 8))
    s.append(("0x66 b0=0 again (echo should drop to 0)", frame(10, pads=blue, on=ALL_SINGLE, b66=0), 6))
    # 0x67/0x68 are left out on purpose: in PANELCOM1 they drive its standby state machine (0x2093/0x12F8, the path
    # the app takes when it logs "transition Standby!"), whose effect on the panel is not traced. See own-frames.md.
    s.append(("all dark except the step counter", frame(11), 6))
    s.append(("touch strip: slide a finger up and down the strip now (strip LEDs on)",
              frame(12, on=list(range(15, 23))), 0))   # STRIP step: read cdc_spi2.0 instead of panel records
    return s


def with_byte(f, off, val):
    b = bytearray(f); b[off] = val
    assert b[0] == 2
    return bytes(pf.seal(b))


def plan_echo(app_frame):
    """Unattended check that our frame reaches PANELCOM1: the app's own frame with only 0x66 b0 changed.
    PANELCOM1 echoes 0x66 b0 back as input 0x3E b0 (P-F21), so the input records prove the path."""
    return [("echo baseline: the app's own frame (0x66=%d)" % (app_frame[0x66] & 1), app_frame, 6),
            ("echo: 0x66 b0=1, expect input 0x3E b0=1", with_byte(app_frame, 0x66, 1), 6),
            ("echo: 0x66 b0=0, expect input 0x3E b0=0", with_byte(app_frame, 0x66, 0), 6)]


def plan_followup(app_frame):
    """Second attended run: split k4/k24 (WAKE UP LED), 0x6E levels with second bits set, touch strip."""
    s = [("k4 only (0x63 b7)", frame(1, on=[4]), 6),
         ("k24 only (0x65 b2)", frame(2, on=[24]), 6)]
    for i, lvl in enumerate((4, 3, 2, 1)):
        s.append(("0x6E=%d, every single LED on with its second bit (dimmed)" % lvl,
                  frame(3 + i, on=ALL_SINGLE, flag=WITH_SECOND, b6e=lvl), 6))
    s.append(("touch strip: slide a finger up and down the strip now (strip LEDs on)",
              frame(7, on=list(range(15, 23))), 0))
    return s


def plan_strip(app_frame):
    """Strip only: strip LEDs on, then read the strip device while the owner slides."""
    return [plan_followup(app_frame)[-1]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="build and print the frames, touch nothing")
    ap.add_argument("--plan", choices=("full", "echo", "followup", "strip"), default="full")
    ap.add_argument("--strip-secs", type=float, default=15)
    ap.add_argument("--out", default=os.path.join(os.getcwd(), "panel-runs"))
    a = ap.parse_args()
    if not KEY:
        sys.exit("no ssh key: set SP16_KEY")
    out = os.path.join(a.out, datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ") + "-led-session")
    if a.dry_run:
        for i, (label, f, hold) in enumerate(plan(bytes(pf.build_output())), 1):
            print("%2d %-80s %s" % (i, label, f.hex()))
        return
    os.makedirs(out, exist_ok=True)
    log = open(os.path.join(out, "session.log"), "a")

    def say(msg):
        line = "%s %s" % (datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3], msg)
        print(line); log.write(line + "\n"); log.flush()

    # ---- preflight (read-only) ----
    rc, pid, _ = unit("pidof EP085_Main_R")
    pid = pid.strip()
    if rc or not pid.isdigit():
        sys.exit("application not running or unit unreachable")
    rc, st, _ = unit("grep -h State /proc/%s/task/*/status | sort | uniq -c; cat /proc/%s/io | grep write_bytes" % (pid, pid))
    say("preflight pid %s\n%s" % (pid, st))
    if " D " in st or "(disk sleep)" in st or "(stopped)" in st:
        sys.exit("a thread is in disk sleep or already stopped; not starting")
    obj = None
    cache = os.path.expanduser("~/Code_Projects/SP16NetDebug/panel-trace/output/uithread-obj.txt")
    if os.path.exists(cache):
        for line in open(cache):
            p = line.split()
            if p and p[0] == pid: obj = p[1]
    if not obj:
        sys.exit("UIThread object for pid %s unknown: run out_capture.sh once first" % pid)
    rc, o, e = unit("python - appframe %s %s" % (pid, obj), stdin=UNIT_PY)
    if not o.startswith("O ok "):
        sys.exit("could not read the app's frame: %s %s" % (o, e))
    app_frame = bytes.fromhex(o.split()[2])
    say("app frame before: " + app_frame.hex())
    steps = {"echo": plan_echo, "followup": plan_followup, "strip": plan_strip}.get(a.plan, plan)(app_frame)
    auto = 60 if a.plan == "echo" else AUTO_RESUME_S
    for f in [s[1] for s in steps]:
        assert f[0] == 2

    # ---- freeze, with the unit-side auto-resume armed first ----
    rc, wd, _ = unit("nohup sh -c 'sleep %d; kill -CONT %s' >/dev/null 2>&1 </dev/null & echo $!" % (auto, pid))
    wd = wd.strip()
    say("auto-resume armed on the unit: pid %s, SIGCONT in %d s" % (wd, auto))
    try:
        rc, st, _ = unit("kill -STOP %s; sleep 0.3; grep -h State /proc/%s/task/*/status | sort | uniq -c" % (pid, pid))
        say("SIGSTOP sent\n" + st)
        for i, (label, f, hold) in enumerate(steps, 1):
            say("STEP %d: %s" % (i, label))
            if hold == 0:
                rc, o, e = unit("python - send %s 1 %s" % (pid, f.hex()), stdin=UNIT_PY)
                log.write(o + e)
                rc, o, e = unit("python - strip %s %g" % (pid, a.strip_secs), stdin=UNIT_PY)
            else:
                rc, o, e = unit("python - send %s %g %s" % (pid, hold, f.hex()), stdin=UNIT_PY)
            log.write(o + e); log.flush()
            for line in (o + e).splitlines():
                if line.startswith(("E ", "S ")):
                    say("   " + line[:200])
                elif line.startswith("I "):
                    rec = bytes.fromhex(line.split()[2])
                    p = pf.parse_input(rec)
                    say("   I %s hardmute(0x3E b0)=%d buttons=%s" % (line.split()[1], rec[0x3E] & 1, p["button_names"]))
            if "refused" in o:
                say("unit refused; stopping the session")
                break
    finally:
        rc, st, _ = unit("kill -CONT %s; sleep 0.5; grep -h State /proc/%s/task/*/status | sort | uniq -c" % (pid, pid))
        say("SIGCONT sent\n" + st)
        unit("kill %s 2>/dev/null" % wd)
        say("auto-resume cancelled")
    time.sleep(1)
    rc, o, e = unit("python - appframe %s %s" % (pid, obj), stdin=UNIT_PY)
    say("app frame after: " + o.strip())
    rc, st, _ = unit("grep -h State /proc/%s/task/*/status | sort | uniq -c; cat /proc/%s/io | grep write_bytes" % (pid, pid))
    say("postflight\n" + st)
    print("log:", out)


if __name__ == "__main__":
    main()
