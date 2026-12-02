#!/usr/bin/env python3
"""H006 round 2 — does a scene BPM replace the project tempo? (kb/cycles/006.md, `## Worker (round 2)`).

Route under test (critic, cycle 006): SectionSequencer (sys+0x594) handlers
  0x18f1e0  IScenePatternSwitchListener slot 3 (thunk 0x18f1d8, SS+0x84)  -- run by ScenePatternSwitcher 0x18bbb8 on a scene change
  0x18eea0  ISequencerTransport::Listener slot 3 (thunk 0x18ee98, SS+0x80) -- run by Sequencer transport slot 3 / slot 5
  -> notifier 0x18fe7c(SS+0x8c, member ptr (8,1) = slot 2, f32 bpm) -> ClockManager+0x88 slot 2 0x1a618c -> 0x1a6194 -> CM slot 5
  -> pending CM+0xe0 -> CM processBlock -> prj::ProjectData+0x50.

Target: target/EP085_Main_R_fw160 (1.60, SHA-256 3d1392a6...5464), read-only. Our own code; firmware bytes are read at run time and
never written to the outputs (outputs hold addresses, values and instruction text only).

Sections
  S   static: instruction assertions on the handlers' gates, the SectionSequencer ctor's registrations (transport vt+0x20 with SS+0x80;
      CM via __dynamic_cast into SS+0x8c), HTAS's append of SS+0x84 to ScenePatternSwitcher+0x24, the switcher's notify loop, the
      Sequencer transport notify loop, Sequencer ISequencerTransport vt+0x28 = 0x196404 (state +0x23c == 1), the four notifier call
      sites' member pointers, ClockManager RTTI (ISectionSequencer::Listener at +0x88), CM slot 2 sync-mode guard; no +0xe0 access
      on the CM slaved paths.
  E   emulation, all real code except the stand-ins listed below:
      real Sequencer + PHM + CM + FCG/SCG + ProjectData owner path (H006 TempoClockRig inside H003 StepRig, H004 build_rig),
      real SectionSequencer ctor 0x18e54c (registers itself with the real Sequencer transport, and CM+0x88 into SS+0x8c),
      real handlers 0x18eea0 / 0x18f1e0 and everything they call, real ScenePatternSwitcher (ctor 0x18b8bc, processBlock helper
      0x18c058 -> slot 10 0x18bd20 -> 0x18bbb8 notify), real transport slot 3 (start / pause / resume) and slot 5 (stop),
      real CM slot 2 (sync mode), real accessor 0x359d04 (PM+0x3d4 = &PD+0x45).
      Stand-ins: IScenePatternManager (SS+0x9c; has / get answer from the case table, current scene = the real switcher's cell,
      vt+0x18 returns the real switcher as 0x188ac0 does; every call logged),
      [SS+0xa4] / [SS+0xa8] objects (calls logged), the ctor's r1 object (+0x20 = 16), the arrangement list SS+0xac (one arrangement,
      section records {u8 scene, u8 pattern, u8 flag, pad, float bpm} as read by 0x18e9e0), the bPlayArrangement byte PD+0x45 (written directly), __dynamic_cast (returns CM+0x88 for CM,
      per RTTI), the append of SS+0x84 to the switcher's listener array (same data HTAS writes @0x1bd50c-0x1bd580), the switcher's
      pending request (+0x14 / +0x18 written directly), the switcher's scene-list object (+8 scenes, +0x10 patterns).
      Each case is compared with our own predicate (model below), written from the code reading before running.
Run: .venv/bin/python -B harness/H006_scene_bpm.py --out harness/out/H006/scene
"""
import argparse, hashlib, json, os, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.dirname(HERE))                  # published layout: models in tools/seq/
import H006_tempo as h6                                         # noqa: E402  (also installs TempoClockRig into H003)
import emu                                                      # noqa: E402
from emu import d2u, f2u, u2f                                   # noqa: E402
import sp16img, rtti                                            # noqa: E402
from standins import fake_obj, rd_d, wr_d, ret_d, dargs         # noqa: E402
import seq_clock                                                # noqa: E402
h3 = h6.h3

SS_CTOR, SS_SIZE = 0x18e54c, 0x108
H_TRANSPORT, H_TRANSPORT_THUNK, H_SCENE, H_SCENE_THUNK = 0x18eea0, 0x18ee98, 0x18f1e0, 0x18f1d8
NOTIFY = 0x18fe7c
CM_SECTION = 0x1a6194
ACC_ARR = 0x359d04
SW_CTOR, SW_POLL, SW_SIZE = 0x18b8bc, 0x18c058, 0x34
LOG, FAILS = [], []


def P(s=""):
    print(s, flush=True); LOG.append(s)


def check(ok, msg):
    P(("  PASS " if ok else "  FAIL ") + msg)
    if not ok: FAILS.append(msg)


# ============================================================================================================== S static
def assert_ins(im, exp, label):
    bad = [(hex(a), t, h6.ins_at(im, a)) for a, t in sorted(exp.items()) if h6.ins_at(im, a) != t]
    check(not bad, "%s: %d instruction assertions%s" % (label, len(exp), (" BAD %s" % bad) if bad else ""))


def s_static(im, R, RT):
    P("== S static")
    exp = {
        # scene-switch handler 0x18f1e0: r3 = new scene; PD+0x45 byte; section float bpm > 0 -> skip; has; transport vt+0x28; get; f32
        0x18f1d8: "sub r0, r0, #0x84", 0x18f20c: "ldr r3, [r0, #0xc4]", 0x18f214: "ldrb r3, [r3]",
        0x18f250: "vldr s15, [r3, #4]", 0x18f25c: "bgt #0x18f23c", 0x18f22c: "ldr r3, [r3, #0x14]",
        0x18f26c: "ldr r3, [r3, #0x28]", 0x18f278: "beq #0x18f23c", 0x18f288: "ldr r3, [r3, #0xc]",
        0x18f2a0: "vcvt.f32.f64 s15, d16", 0x18f2b8: "bl #0x18fe7c",
        # transport handler 0x18eea0: r2 = new play state; 1 / 2 / other; scene route 0x18ef0c (current scene vt+0x28 -> has vt+0x14 ->
        # get vt+0xc -> f32 -> notify), section route 0x18f188 (section bpm > 0, r5 = 1 -> no scene route)
        0x18ee98: "sub r0, r0, #0x80", 0x18eed0: "cmp r2, #1", 0x18eed8: "cmp r2, #2",
        0x18ef18: "ldr r3, [r2, #0x28]", 0x18ef1c: "ldr r5, [r2, #0x14]", 0x18ef48: "ldr r5, [r2, #0xc]",
        0x18ef6c: "vcvt.f32.f64 s15, d16", 0x18ef84: "bl #0x18fe7c", 0x18ef98: "ldr r3, [r3, #0x2c]",
        0x18f074: "bgt #0x18f188", 0x18f198: "mov r5, #1", 0x18f1ac: "bl #0x18fe7c", 0x18f0b8: "bne #0x18ef88",
        # SS ctor: SS+0x9c = r2 (IScenePatternManager), +0xa0 = [sp+0x30] (transport), +0xc4 = [sp+0x3c] (PM+0x3d4),
        # transport vt+0x20(SS+0x80), __dynamic_cast(CM) appended to SS+0x8c
        0x18e5c4: "str lr, [r4, #0x9c]", 0x18e5dc: "str lr, [r4, #0xa0]", 0x18e608: "str ip, [r4, #0xc4]",
        0x18e618: "add r1, r4, #0x80", 0x18e620: "ldr r3, [r3, #0x20]", 0x18e640: "bl #0x110ec", 0x18e6ac: "strne r5, [ip]",
        # HTAS: SS ctor call + SS+0x84 appended to [SPM+0x9c]+0x24 (count +0x2c)
        0x1bd238: "bl #0x18e54c", 0x1bd24c: "str r4, [r7, #0x594]", 0x1bd510: "ldr r6, [r5, #0x9c]",
        0x1bd520: "add r4, r4, #0x84", 0x1bd57c: "str r8, [r6, #0x2c]", 0x1bd580: "strne r4, [ip]",
        # SPM ctor: +0x9c = new ScenePatternSwitcher (ctor 0x18b8bc); SPM processBlock -> 0x18c058([+0x9c]) -> vt+0x28 (slot 10)
        0x18a274: "bl #0x18b8bc", 0x18a288: "str r5, [r4, #0x9c]", 0x189394: "ldr r0, [r0, #0x9c]",
        0x1893a8: "bl #0x18c058", 0x18c114: "ldr ip, [ip, #0x28]",
        # switcher 0x18bbb8: scene changed -> listeners +0x24 vt+0xc (old scene, old pattern, new scene, [new pattern, x]);
        # pattern only -> vt+0x14
        0x18bc4c: "beq #0x18bcbc", 0x18bc88: "ldr r0, [r5, #0x24]", 0x18bc98: "ldr ip, [ip, #0xc]",
        0x18bd00: "ldr ip, [ip, #0x14]", 0x18bd7c: "bl #0x18bbb8", 0x18bf84: "bl #0x18bbb8",
        # Sequencer transport: slot 8 (vt+0x20) 0x1968d8 adds to Sequencer+0x90; slot 3 notify loop (old, new = +0x23c, x)
        0x196908: "ldr r7, [r5, #0xc]", 0x19690c: "ldr r0, [r5, #4]", 0x198258: "ldr r2, [r8]", 0x198264: "ldr ip, [ip, #0xc]",
        0x198690: "ldr ip, [ip, #0xc]",
        # Sequencer ISequencerTransport vt+0x28 = 0x196404: +0x23c == 1
        0x196404: "sub r0, r0, #0x8c", 0x19640c: "ldr r0, [r0, #0x23c]", 0x196410: "sub r3, r0, #1",
        0x196414: "rsbs r0, r3, #0", 0x196418: "adc r0, r0, r3",
        # CM ISectionSequencer::Listener slot 2: sync mode 1..3 -> ignored, else f32 -> f64 -> CM slot 5
        0x1a618c: "sub r0, r0, #0x88", 0x1a61a4: "cmp r2, #2", 0x1a61ac: "bls #0x1a61cc", 0x1a61c0: "ldr r1, [r1, #0x14]",
        # PM+0x3d4 accessor
        0x359d04: "add r1, r1, #0x45",
    }
    assert_ins(im, exp, "scene route instruction assertions")
    # vtable words
    words = {0x85d780: H_TRANSPORT_THUNK, 0x85d7a0: H_SCENE_THUNK, 0x85e804 + 0x20: 0x1968d8, 0x85e804 + 0x28: 0x196404,
             0x85e804 + 0x0c: 0x198184, 0x85e804 + 0x14: 0x198550, 0x85cabc + 0x28: 0x18bd20, 0x85cabc + 0x24: 0x18bd94,
             0x85cabc + 0x0c: 0x18abd0}
    bad = [(hex(a), hex(v), hex(im.u32(a))) for a, v in words.items() if im.u32(a) != v]
    check(not bad, "vtable words: SS+0x80 slot 3 = 0x18ee98, SS+0x84 slot 3 = 0x18f1d8, Sequencer transport slots 3/5/8/10 = "
          "0x198184 / 0x198550 / 0x1968d8 / 0x196404, ScenePatternSwitcher slots 3/9/10 = 0x18abd0 / 0x18bd94 / 0x18bd20%s"
          % ((" BAD %s" % bad) if bad else ""))
    # notifier call sites and their member pointer (8, 1) = virtual slot 2
    sites = {}
    for site in (0x18eb34, 0x18ef84, 0x18f1ac, 0x18f2b8):
        for a in range(site - 0x30, site, 4):
            t = h6.ins_at(im, a)
            if t and t.startswith("ldr r1, [pc, #"):
                lit = a + 8 + int(t.split("#")[1].rstrip("]"), 16); mp = im.u32(lit)
                sites[hex(site)] = (hex(mp), im.u32(mp), im.u32(mp + 4))
    calls = sorted(hex(s) for s, t, k in im.direct_calls() if t == NOTIFY and k == "bl")
    check(calls == ["0x18eb34", "0x18ef84", "0x18f1ac", "0x18f2b8"] and all(v[1:] == (8, 1) for v in sites.values()),
          "notifier 0x18fe7c has exactly 4 direct callers %s, all with member pointer 0x85d834 = (8, 1) = virtual slot 2" % calls)
    # who calls the switcher notify helper and the SPM poll
    c_sw = sorted(hex(s) for s, t, k in im.direct_calls() if t == 0x18bbb8)
    c_poll = sorted(hex(s) for s, t, k in im.direct_calls() if t == SW_POLL)
    check(c_sw == ["0x18bd7c", "0x18bf84"] and c_poll == ["0x1893a8"],
          "0x18bbb8 called only from switcher slot 10 (0x18bd7c) and slot 9 (0x18bf84); 0x18c058 only from SPM processBlock 0x1893a8")
    # RTTI: ClockManager's ISectionSequencer::Listener sub-object at +0x88; SectionSequencer sub-objects
    cmb = ssb = None
    for g in RT.groups:
        if g[2] == 0 and RT.name(g[1]) == "ClockManager":
            cmb = [(RT.name(b), (o or 0) >> 8) for b, o in RT.ti[g[1]]["bases"]]
        if g[2] == 0 and RT.name(g[1]) == "SectionSequencer":
            ssb = [(RT.name(b), (o or 0) >> 8) for b, o in RT.ti[g[1]]["bases"]]
    check(("N17ISectionSequencer8ListenerE", 0x88) in (cmb or []) and
          ssb == [("IAudioProcessor", 0), ("N19ISequencerTransport8ListenerE", 0x80), ("IScenePatternSwitchListener", 0x84),
                  ("ISectionSequencer", 0x88)],
          "RTTI: ClockManager has ISectionSequencer::Listener at +0x88; SectionSequencer = IAudioProcessor / ISequencerTransport::"
          "Listener +0x80 / IScenePatternSwitchListener +0x84 / ISectionSequencer +0x88")
    # SS holds no ClockManager pointer: r3 (CM) of the ctor is used only for __dynamic_cast
    ctor = [(a, mn, op) for a, mn, op in h6.text_ins(im, SS_CTOR, 0x18e6b8)]
    sb_uses = [hex(a) for a, mn, op in ctor if "sb" in op and mn not in ("push", "pop")]
    check(sb_uses == ["0x18e56c", "0x18e628", "0x18e630"],
          "SS ctor: the CM argument (r3 -> sb) is only tested and passed to __dynamic_cast (%s); SS stores no CM pointer, so it "
          "can only set (never read) the tempo" % sb_uses)
    # CM slaved paths never touch +0xe0 (critic's nuance)
    sl = [(hex(a), mn, op) for a, mn, op in h6.text_ins(im, 0x1a6034, 0x1a618c) if "#0xe0]" in op]
    check(not sl, "CM processBlock slaved paths 0x1a6034-0x1a6188 (modes 3 / 1-2 with a master) have no +0xe0 access")
    R["S"] = {"notifier_sites": sites, "cm_bases": cmb, "ss_bases": ssb}


# ============================================================================================================== E emulation
class SceneRig:
    def __init__(self):
        self.rig = rig = h6.build_rig(120.0, 16, h3.make_pattern(16), 0)
        self.cr = cr = rig.cr
        self.e = e = rig.e
        self.calls = []
        cm = cr.cm
        emu.STUBS["__dynamic_cast"] = (lambda e_: e_.setr(0, (cm + 0x88) if e_.r(0) == cm else 0),
                                       "H006 r2: returns CM+0x88 (RTTI ISectionSequencer::Listener) for the ClockManager, else 0")
        e.served["__dynamic_cast"] = emu.STUBS["__dynamic_cast"][1]
        # stand-in IScenePatternManager
        self.has, self.bpm, self.cur = {}, {}, 0
        def has(e_): s = e_.r(1); self.calls.append(("has", s)); e_.setr(0, 1 if self.has.get(s) else 0)
        def get(e_): s = e_.r(1); self.calls.append(("get", s)); ret_d(e_, self.bpm.get(s, 0.0))
        def cur(e_): self.calls.append(("cur",)); e_.setr(0, e_.u32(self.cs))          # current scene = the real switcher's cell
        def switcher(e_): self.calls.append(("switcher",)); e_.setr(0, self.sw)         # vt+0x18 -> SPM+0x9c (0x188ac0)
        self.spm = fake_obj(e, "SPMIF", {3: get, 5: has, 6: switcher, 10: cur}, size=0x40, nslots=40)
        self.a4 = fake_obj(e, "SS_A4", {2: lambda e_: self.calls.append(("a4.vt+8", e_.r(1), e_.r(2)))}, size=0x40, nslots=40)
        self.a8 = fake_obj(e, "SS_A8", {}, size=0x40, nslots=40)
        r1 = e.malloc(0x40); e.wr(r1, b"\0" * 0x40); e.w32(r1 + 0x20, 16)
        # arrangement list {ptr, ?, count}; arrangement +0x24 section records (8 bytes: int, float bpm), +0x2c count
        self.secs = e.malloc(8 * 4); e.wr(self.secs, b"\0" * 32)
        self.arrg = e.malloc(0x40); e.wr(self.arrg, b"\0" * 0x40); e.w32(self.arrg + 0x24, self.secs); e.w32(self.arrg + 0x2c, 1)
        arrv = e.malloc(4); e.w32(arrv, self.arrg)
        self.arrl = e.malloc(0x10); e.wr(self.arrl, b"\0" * 0x10); e.w32(self.arrl, arrv); e.w32(self.arrl + 8, 1)
        e.call(ACC_ARR, cr.pm + 0x3d4, cr.pd)                            # real accessor: PM+0x3d4 = &PD+0x45
        self.ss = e.malloc(SS_SIZE + 0x40); e.wr(self.ss, b"\0" * (SS_SIZE + 0x40))
        e.call(SS_CTOR, self.ss, r1, self.spm, cm,
               stack_args=(rig.this + 0x8c, self.a4, self.a8, cr.pm + 0x3d4, self.arrl))
        # real ScenePatternSwitcher; its listener array gets SS+0x84 (as HTAS 0x1bd50c-0x1bd580)
        lst = e.malloc(0x20); e.wr(lst, b"\0" * 0x20); e.w32(lst + 8, 8); e.w32(lst + 0x10, 16)   # 8 scenes, 16 patterns
        self.cs, self.cp = e.malloc(4), e.malloc(4); e.w32(self.cs, 0); e.w32(self.cp, 0)
        self.sw = e.malloc(SW_SIZE + 0x40); e.wr(self.sw, b"\0" * (SW_SIZE + 0x40))
        e.call(SW_CTOR, self.sw, lst, self.cs, self.cp)
        arr = e.malloc(0x10); e.w32(arr, self.ss + 0x84)
        e.w32(self.sw + 0x24, arr); e.w32(self.sw + 0x28, 4); e.w32(self.sw + 0x2c, 1)
        # who calls the two handlers (LR at entry)
        self.hits = []
        e.add_watch(H_TRANSPORT, lambda e_: self.hits.append(("transport", e_.uc.reg_read(h6.A.UC_ARM_REG_LR), e_.r(1), e_.r(2))))
        e.add_watch(H_SCENE, lambda e_: self.hits.append(("scene", e_.uc.reg_read(h6.A.UC_ARM_REG_LR), e_.r(3))))
        e.add_watch(NOTIFY, lambda e_: self.hits.append(("notify", u2f(e_.u32(e_.uc.reg_read(h6.A.UC_ARM_REG_SP))))))
        e.add_watch(CM_SECTION, lambda e_: self.hits.append(("cm_section",)))

    # --- inputs
    def set_arr(self, on): self.e.wr(self.cr.pd + 0x45, bytes([1 if on else 0]))
    def set_section_bpm(self, v): self.e.w32(self.secs + 4, f2u(v))
    def set_sync(self, m): self.e.vcall(self.cr.cm, 2, m)
    def state(self): return self.e.u32(self.rig.this + 0x23c)
    def start(self): self.e.vcall(self.rig.this + 0x8c, 3, 0)          # real transport slot 3 (0->1, 1->2, 2->1)
    def stop(self): self.e.vcall(self.rig.this + 0x8c, 5, 0)           # real transport slot 5 (-> 0)
    def switch(self, scene, pattern=0):                                 # real switcher poll (SPM processBlock 0x1893a8 does this)
        e = self.e; e.w32(self.sw + 0x14, scene); e.w32(self.sw + 0x18, pattern)
        fl = e.malloc(4); e.wr(fl, b"\0" * 4)
        e.call(SW_POLL, self.sw, fl, fl + 1)
        return e.rd(fl, 2)

    def reset_tempo(self, t=120.0):
        """real CM slot 5 + one real block in sync mode 4 -> PD+0x50 = t, pending 0"""
        self.set_sync(4); self.cr.set_tempo_d(t); self.rig.block()

    def after(self):
        """pending right after the trigger, then one real block of the chain -> PD+0x50 / +0xd0"""
        pend = self.cr.cm_d(0xe0)
        self.rig.block()
        return pend, self.cr.pd_tempo(), self.cr.cm_d(0xd0)


def clamp_f32(v):
    return seq_clock.clamp_tempo(seq_clock.f32(v))


def model_scene(arr, secbpm, has, playing, sync, bpm):
    """our predicate for 0x18f1e0, written from the code reading: returns the value sent to CM slot 5, or None"""
    if arr and secbpm > 0: return None
    if not has or not playing: return None
    if sync in (1, 2, 3): return None
    return clamp_f32(bpm)


def model_transport(new_state, arr, secbpm, has, sync, bpm):
    """our predicate for 0x18eea0 (section count 1): (value sent, source)"""
    if new_state == 1 and arr and secbpm > 0:
        v = clamp_f32(secbpm); src = "section"
    elif has:
        v = clamp_f32(bpm); src = "scene"
    else:
        return None, None
    return (None if sync in (1, 2, 3) else v), src


def e_scene(R):
    P("== E1 scene switch: real ScenePatternSwitcher -> real 0x18f1e0 -> real notifier -> real CM chain")
    sr = SceneRig(); e = sr.e
    check(e.u32(sr.ss + 0x94) == 1 and e.u32(e.u32(sr.ss + 0x8c)) == sr.cr.cm + 0x88,
          "real SS ctor registered CM+0x88 in SS+0x8c (count 1)")
    seq = sr.rig.this
    check(e.u32(seq + 0x98) >= 1 and sr.ss + 0x80 in [e.u32(e.u32(seq + 0x90) + 4 * i) for i in range(e.u32(seq + 0x98))],
          "real SS ctor registered SS+0x80 in the real Sequencer's transport listener list +0x90 (via vt+0x20 0x1968d8)")
    rows, bad = [], []
    scene_next = [1]
    bpms = [97.3, 250.0, 55.0, 133.0, 140.123456789, 60.0, 220.0]
    for arr in (0, 1):
        for secbpm in ((0.0,) if not arr else (0.0, -1.0, 90.0)):
            for has in (0, 1):
                for play in (0, 1, 2):
                    for sync in (4, 1):
                        for bpm in (bpms if (has and play == 1 and sync == 4) else (97.3,)):
                            # set the transport state with the scene route disabled (has = 0 for every scene), then reset tempo
                            sr.has = {}; sr.set_arr(0)
                            while sr.state() != play:
                                if play == 0: sr.stop()
                                elif sr.state() == 0 or sr.state() == 2: sr.start()
                                elif play == 2: sr.start()
                            sr.reset_tempo(120.0)
                            sr.set_arr(arr); sr.set_section_bpm(secbpm); sr.set_sync(sync)
                            s = scene_next[0] % 8 or 1; scene_next[0] += 1
                            if e.u32(sr.cs) == s: s = (s % 7) + 1
                            sr.has = {s: has}; sr.bpm = {s: bpm}
                            sr.calls.clear(); sr.hits.clear()
                            flags = sr.switch(s)
                            pend, pd, d0 = sr.after()
                            exp = model_scene(arr, secbpm, has, play == 1, sync, bpm)
                            ok = (pend == (exp or 0.0)) and (d2u(pd) == d2u(exp if exp is not None else 120.0)) and pd == d0
                            hit = [h for h in sr.hits if h[0] == "scene"]
                            ok = ok and len(hit) == 1 and hit[0][1] == 0x18bca0 and hit[0][2] == s and flags[0] == 1
                            row = dict(arr=arr, secbpm=secbpm, has=has, state=play, sync=sync, bpm=bpm, scene=s,
                                       pending=pend, pd50=pd, d0=d0, model=exp, calls=[c[0] for c in sr.calls],
                                       notify=[h[1] for h in sr.hits if h[0] == "notify"], ok=ok)
                            rows.append(row)
                            if not ok: bad.append(row)
    for r in rows:
        if r["model"] is not None or (r["has"] and r["state"] == 1):
            P("  arr %d sec %5.1f has %d state %d sync %d bpm %-14r -> pending %-20r PD %-20r calls %s"
              % (r["arr"], r["secbpm"], r["has"], r["state"], r["sync"], r["bpm"], r["pending"], r["pd50"], r["calls"]))
    check(not bad, "scene switch: %d gate combinations, emulated pending / PD+0x50 / +0xd0 = our predicate in all; handler entered "
          "once per switch from switcher 0x18bbb8 (LR 0x18bca0) with r3 = new scene%s" % (len(rows), (" BAD %s" % bad[:3]) if bad else ""))
    sent = [r for r in rows if r["model"] is not None]
    check(sorted({r["pd50"] for r in sent}) == sorted({clamp_f32(b) for b in bpms}),
          "values reaching PD+0x50 = clamp[60,220](f32(scene bpm)): %s" % sorted({r["pd50"] for r in sent}))
    # same scene again (pattern-only switch) -> slot 5 path, handler not entered
    sr.has = {e.u32(sr.cs): 1}; sr.bpm = {e.u32(sr.cs): 150.0}; sr.hits.clear()
    sr.switch(e.u32(sr.cs), 3)
    check(not [h for h in sr.hits if h[0] == "scene"], "pattern-only switch (same scene) does not enter 0x18f1e0 (switcher calls vt+0x14)")
    # leaving a BPM scene: scene A (140) -> scene B (no bpm) -> tempo stays 140
    sr.has = {}; sr.set_arr(0)
    while sr.state() != 1: sr.start()
    sr.reset_tempo(120.0)
    a, b = (e.u32(sr.cs) % 7) + 1, 0
    if a == b: a = 2
    sr.has = {a: 1, b: 0}; sr.bpm = {a: 140.0, b: 0.0}
    sr.switch(a); _, pd_a, _ = sr.after()
    sr.switch(b); pend_b, pd_b, _ = sr.after()
    for _ in range(3): sr.rig.block()
    pd_b2 = sr.cr.pd_tempo()
    P("  leave BPM scene: A(140) -> PD %r; B(no bpm) -> pending %r PD %r; +3 blocks PD %r" % (pd_a, pend_b, pd_b, pd_b2))
    check(pd_a == 140.0 and pend_b == 0.0 and pd_b == 140.0 and pd_b2 == 140.0,
          "switching from a BPM scene to a scene without BPM restores nothing: the tempo stays at the last scene BPM")
    R["E1"] = {"rows": rows}


def e_transport(R):
    P("== E2 transport events: real Sequencer transport slot 3 / 5 -> real 0x18eea0 -> real notifier -> real CM chain")
    sr = SceneRig(); e = sr.e
    rows, bad = [], []
    lrs = set()
    for arr in (0, 1):
        for secbpm in ((0.0,) if not arr else (0.0, 90.0)):
            for has in (0, 1):
                for sync in (4, 1):
                    for ev in ("start", "pause", "resume", "stop"):
                        for bpm in ((97.3, 250.0, 133.0) if (has and sync == 4 and ev == "start") else (97.3,)):
                            sr.has = {}; sr.set_arr(0)
                            want = {"start": 0, "pause": 1, "resume": 2, "stop": 1}[ev]
                            while sr.state() != want:
                                if want == 0: sr.stop()
                                else: sr.start()
                            sr.reset_tempo(120.0)
                            sr.set_arr(arr); sr.set_section_bpm(secbpm); sr.set_sync(sync)
                            sc = 3; e.w32(sr.cs, sc); e.w32(sr.cp, 0); e.wr(sr.secs, bytes([sc, 0, 0, 0]))
                            sr.has = {sc: has}; sr.bpm = {sc: bpm}
                            sr.calls.clear(); sr.hits.clear()
                            if ev == "stop": sr.stop()
                            else: sr.start()
                            new = sr.state()
                            pend, pd, d0 = sr.after()
                            exp, src = model_transport(new, arr, secbpm, has, sync, bpm)
                            hit = [h for h in sr.hits if h[0] == "transport"]
                            for h in hit: lrs.add((ev, hex(h[1])))
                            ok = (pend == (exp or 0.0)) and d2u(pd) == d2u(exp if exp is not None else 120.0) and len(hit) == 1 \
                                and hit[0][3] == new
                            row = dict(arr=arr, secbpm=secbpm, has=has, sync=sync, event=ev, new_state=new, bpm=bpm,
                                       pending=pend, pd50=pd, model=exp, source=src, calls=[c[0] for c in sr.calls],
                                       notify=[h[1] for h in sr.hits if h[0] == "notify"], ok=ok)
                            rows.append(row)
                            if not ok: bad.append(row)
    for r in rows:
        if r["sync"] == 4 and (r["has"] or r["arr"]):
            P("  arr %d sec %4.1f has %d %-6s ->state %d bpm %-6r -> pending %-20r PD %-20r src %s"
              % (r["arr"], r["secbpm"], r["has"], r["event"], r["new_state"], r["bpm"], r["pending"], r["pd50"], r["source"]))
    P("  handler entry LR by event: %s" % sorted(lrs))
    check(not bad, "transport: %d combinations, emulated pending / PD+0x50 = our predicate in all; handler entered once per "
          "event with r2 = new play state%s" % (len(rows), (" BAD %s" % bad[:3]) if bad else ""))
    check({lr for _, lr in lrs} == {"0x19826c", "0x198698"},
          "0x18eea0 is entered from the Sequencer transport notify loops (return addresses 0x19826c = slot 3 blx @0x198268, 0x198698 = slot 5 blx @0x198694) only: %s"
          % sorted({lr for _, lr in lrs}))
    R["E2"] = {"rows": rows, "entry_lr": sorted(lrs)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HERE, "out", "H006", "scene"))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    im = sp16img.Image(); R = {"target_sha256": sp16img.SHA}
    s_static(im, R, rtti.Rtti(im))
    e_scene(R)
    e_transport(R)
    R["fails"] = FAILS + h6.FAILS
    rep = json.dumps(R, indent=1, sort_keys=True, default=str)
    open(os.path.join(a.out, "report.json"), "w").write(rep)
    open(os.path.join(a.out, "log.txt"), "w").write("\n".join(LOG + h6.LOG) + "\n")
    P("elapsed %.0f s" % (time.time() - t0))
    P("report sha256 %s" % hashlib.sha256(rep.encode()).hexdigest())
    P("RESULT: %d failed checks" % len(FAILS + h6.FAILS))
    return 1 if FAILS or h6.FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
