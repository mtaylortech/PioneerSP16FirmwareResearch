"""RTTI / vtable-group scanner for target/EP085_Main_R_fw160 (1.60).
Copied from the effects harness tools/fx/verify/H011_effect_interface.py (class Rtti, TI_VPTR, E-F007) on 2026-11-14."""
import re, struct

TI_VPTR = {0xb81800: "class", 0xb81948: "si", 0xb81748: "vmi"}     # F007 (COPY + 8)


class Rtti:
    def __init__(self, im):
        self.im = im
        tlo, thi = im.sec[".text"]; plo, phi = im.sec[".plt"]
        self.is_code = lambda w: (tlo <= w < thi) or (plo <= w < phi)
        self.plt = im.plt()
        words = {}
        for va, sz, off in im.segs:
            n = sz // 4
            for i, w in enumerate(struct.unpack_from("<%dI" % n, im.data, off)):
                words[va + 4 * i] = w
        self.words = words
        self.ti = {}
        for a, w in words.items():
            if w in TI_VPTR:
                kind = TI_VPTR[w]; nm = im.cstr(words.get(a + 4, 0) or 0, 200)
                if not nm or not re.match(r"^[0-9A-Za-z_]+$", nm): continue
                bases = []
                if kind == "si": bases = [(words.get(a + 8), 0)]
                elif kind == "vmi":
                    nb = words.get(a + 12, 0)
                    if nb > 64: continue
                    bases = [(words.get(a + 16 + 8 * k), words.get(a + 20 + 8 * k)) for k in range(nb)]
                self.ti[a] = dict(kind=kind, name=nm, bases=bases)
        basefield = set()
        for a, t in self.ti.items():
            if t["kind"] == "si": basefield.add(a + 8)
            if t["kind"] == "vmi": basefield.update(a + 16 + 8 * k for k in range(len(t["bases"])))
        self.groups = []                       # (ott_addr, typeinfo, ott, address_point)
        rlo, rhi = im.sec[".rodata"]
        for a, w in words.items():
            if w in self.ti and a not in basefield and rlo <= a < rhi:
                ott = words.get(a - 4)
                if ott is None: continue
                otts = ott - (1 << 32) if ott & 0x80000000 else ott
                if -0x10000 <= otts <= 0:
                    self.groups.append((a - 4, w, otts, a + 4))
        self.groups.sort()
        self.group_starts = {g[0] for g in self.groups}
        self.ti_starts = set(self.ti)

    def slots(self, ap):
        out = []; a = ap
        while True:
            w = self.words.get(a)
            if w is None or not self.is_code(w) or a in self.group_starts or a in self.ti_starts:
                break
            out.append(w); a += 4
        return out

    def name(self, ti): return self.ti[ti]["name"].lstrip("0123456789")

    def closure(self, root_ti):
        """typeinfos that have root as a (transitive) base, with the base sub-object offset."""
        res = {root_ti: 0}; changed = True
        while changed:
            changed = False
            for a, t in self.ti.items():
                if a in res: continue
                for b, of in t["bases"]:
                    if b in res:
                        off = 0 if t["kind"] == "si" else ((of or 0) >> 8)
                        res[a] = res[b] + off; changed = True; break
        return res
