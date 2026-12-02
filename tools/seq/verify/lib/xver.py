"""Cross-version (1.50 vs 1.60) masked code comparison helpers.
Copied from the effects harness tools/fx/verify/H006_fx2_routing.py (Img class, classify, skel), unchanged except imports
and the path constants below. Read-only use of both ELFs (the 1.50 baseline is your own 1.50 application ELF, SHA-256 checked)."""
import bisect, collections, difflib, hashlib, os, re, struct
import capstone, lief

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
T160 = os.environ.get("SP16_APP") or os.path.join(ROOT, "target", "EP085_Main_R_fw160")
SHA160 = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"
T150 = os.environ.get("SP16_APP150_ELF") or os.path.join(ROOT, "target", "app-1.50.elf")   # your own 1.50 app ELF (SHA-256 checked)
SHA150 = "075cff7a874e6eb319faa1c8cb74c7dd7d1534220550b589bbe652c37ba65ce2"


class Img:
    def __init__(self, path, sha, tag):
        self.tag = tag
        self.data = open(path, "rb").read()
        assert hashlib.sha256(self.data).hexdigest() == sha, "%s hash mismatch" % tag
        e = lief.parse(path)
        self.segs = [(p.virtual_address, p.physical_size, p.file_offset) for p in e.segments
                     if p.type == lief.ELF.Segment.TYPE.LOAD]
        self.sec = {s.name: (s.virtual_address, s.virtual_address + s.size) for s in e.sections if s.name}
        self.lo = min(v for v, _, _ in self.segs)
        self.hi = max(v + s for v, s, _ in self.segs) + 0x500000   # include .bss-ish region for pointers
        self.md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
        lo, hi = self.sec[".ARM.exidx"]; s = set()
        for x in range(lo, hi, 8):
            o = self.u32(x) & 0x7fffffff; o = o - 0x80000000 if o & 0x40000000 else o
            s.add((x + o) & 0xffffffff)
        t0, t1 = self.sec[".text"]
        self.exidx_starts = sorted(a for a in s if t0 <= a < t1)
        self.starts = self.exidx_starts + [t1]

    def refine(self, extra):
        """Add extra function starts (unconditional bl targets, vtable entries) for finer extents."""
        t0, t1 = self.sec[".text"]
        n = (t1 - t0) // 4
        W = struct.unpack_from("<%dI" % n, self.data, self.off(t0))
        s = set(self.exidx_starts)
        for i, w in enumerate(W):
            if (w >> 24) == 0xeb:
                imm = w & 0xffffff; imm = imm - 0x1000000 if imm & 0x800000 else imm
                tg = (t0 + 4 * i + 8 + imm * 4) & 0xffffffff
                if t0 <= tg < t1: s.add(tg)
        s |= set(a for a in extra if t0 <= a < t1 and a % 4 == 0)
        self.starts = sorted(s) + [t1]

    def off(self, va):
        for v, sz, o in self.segs:
            if v <= va < v + sz: return o + va - v
        return None

    def u32(self, va):
        o = self.off(va); return None if o is None else struct.unpack_from("<I", self.data, o)[0]

    def cstr(self, va, n=120):
        o = self.off(va)
        if o is None: return None
        e = self.data.find(b"\0", o, o + n)
        if e < 0: return None
        s = self.data[o:e]
        return s.decode("latin1") if len(s) >= 2 and all(32 <= c < 127 for c in s) else None

    def func_of(self, va):
        i = bisect.bisect_right(self.starts, va) - 1
        return (self.starts[i], self.starts[i + 1]) if 0 <= i < len(self.starts) - 1 else (None, None)

    def ptrlike(self, v):
        return self.lo <= v < self.hi

    # -------------------------------------------------------------------------------------------------
    def norm(self, s, e):
        """Masked token list for function [s,e) plus ordered call edges and literal (pointer) list."""
        c = self.__dict__.setdefault("_nc", {})
        if (s, e) not in c: c[(s, e)] = self._norm(s, e)
        return c[(s, e)]

    def _norm(self, s, e):
        words = struct.unpack_from("<%dI" % ((e - s) // 4), self.data, self.off(s))
        lits = set()
        for k, w in enumerate(words):   # pc-relative single loads: ldr/ldrb/ldrh/vldr families (imm12 / imm8)
            va = s + 4 * k
            if (w & 0x0e5f0000) == 0x041f0000 and (w >> 28) != 0xf:       # ldr{b} rX,[pc,#±imm12]
                imm = w & 0xfff; a = va + 8 + (imm if w & (1 << 23) else -imm)
                if s <= a < e: lits.add(a)
            elif (w & 0x0f3f0e00) == 0x0d1f0a00:                           # vldr sX/dX,[pc,#±imm8*4]
                imm = (w & 0xff) * 4; a = va + 8 + (imm if w & (1 << 23) else -imm)
                if s <= a < e: lits.add(a); lits.add(a + 4) if (w & 0x100) else None
        toks, calls, ptrs = [], [], []
        for k, w in enumerate(words):
            va = s + 4 * k
            if va in lits:
                if self.ptrlike(w):
                    st = self.cstr(w); toks.append(("P", st)); ptrs.append(w)
                else:
                    toks.append(("L", w))
                continue
            if s <= w < e and (w & 3) == 0:                                 # jump-table entry (absolute, in-function)
                toks.append(("J", w - s)); continue
            cond = w >> 28; op = (w >> 25) & 7
            if op == 5:                                                     # b/bl/blx imm
                imm = w & 0xffffff; imm = imm - 0x1000000 if imm & 0x800000 else imm
                tgt = (va + 8 + imm * 4 + (((w >> 23) & 2) if cond == 0xf else 0)) & 0xffffffff
                inside = s <= tgt < e
                toks.append(("B", w & 0xff000000, (tgt - s) if inside else None))
                if not inside: calls.append(tgt)
                continue
            if (w & 0x000f0000) == 0x000f0000 and op in (2, 0) and cond != 0xf and ((w >> 26) & 3) == 1:
                toks.append(("R", w & 0xfffff000)); continue                # ldr/str with Rn = pc (imm12 masked)
            if (w & 0x0fef0000) == 0x028f0000 and cond != 0xf:              # add/sub rX, pc, #imm
                toks.append(("R", w & 0xfffff000)); continue
            if (w & 0x0f3f0e00) == 0x0d1f0a00:                              # vldr pc-relative
                toks.append(("R", w & 0xffffff00)); continue
            if (w & 0x0ff00000) in (0x03000000, 0x03400000) and cond != 0xf:   # movw/movt: imm16 masked
                toks.append(("W", w & 0xfff0f000)); continue
            toks.append(("I", w))
        return toks, calls, ptrs

    def mhash(self, s, e):
        toks, _, _ = self.norm(s, e)
        return hashlib.sha1(repr([t if t[0] != "P" else ("P",) for t in toks]).encode()).hexdigest()

    def listing(self, s, e):
        return list(self.md.disasm(self.data[self.off(s):self.off(e)], s))



def classify(A, B, x, y):
    """'same' (masked identical) / 'imm' (only immediates differ: offsets, stack slots, constants) / 'struct'."""
    ex, ey = A.func_of(x)[1], B.func_of(y)[1]
    if A.mhash(x, ex) == B.mhash(y, ey):
        return "same", 1.0
    ta, tb = A.norm(x, ex)[0], B.norm(y, ey)[0]
    if len(ta) == len(tb) and all(p[0] == q[0] and (p[0] != "I" or (p[1] & 0xfffff000) == (q[1] & 0xfffff000))
                                  and (p[0] not in "BJ" or True) for p, q in zip(ta, tb)) and \
            all(p == q for p, q in zip(ta, tb) if p[0] in "LJ"):
        return "imm", 1.0
    la = [skel("%s %s" % (i.mnemonic, i.op_str)) for i in A.listing(x, ex)]
    lb = [skel("%s %s" % (i.mnemonic, i.op_str)) for i in B.listing(y, ey)]
    if la == lb: return "imm", 1.0
    return "struct", difflib.SequenceMatcher(None, la, lb, autojunk=False).ratio()


def skel(t):
    """Instruction text with every immediate replaced (structure only: offsets / stack slots / targets ignored)."""
    return re.sub(r"#[-+]?(0x[0-9a-f]+|\d+)", "#N", t)


def load():
    return Img(T150, SHA150, "1.50"), Img(T160, SHA160, "1.60")
