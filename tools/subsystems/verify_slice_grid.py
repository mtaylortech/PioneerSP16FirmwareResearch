#!/usr/bin/env python3
"""Check the automatic slice-grid law against the real 1.60 routine, in emulation.

Runs SliceGridHolder::getSliceGridsInternal (0x32f8a0, name inferred) from YOUR OWN firmware 1.60
EP085_Main_R under unicorn, with malloc/realloc/free stubbed, and compares it with the Python law in
slice_grid(). See docs/subsystems/sampling-and-slicing.md (SS-F17). No firmware bytes are included.

    python3 -I verify_slice_grid.py /path/to/EP085_Main_R

Needs: unicorn (2.x), pyelftools.
"""
import hashlib, random, struct, sys

SHA256 = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"
FUNC = 0x32f8a0
PLT_MALLOC, PLT_REALLOC, PLT_FREE, ASSERT_LOG = 0x10d98, 0x102b8, 0x10870, 0x4f782c


def slice_grid(length, n, kmin):
    """Boundaries for a sample of `length` samples cut into `n` equal slices (no manual grid)."""
    if length < kmin:
        return [0, length]
    out, acc, step = [], 0.0, length / n
    for _ in range(n + 1):
        out.append(round(acc))  # Python's round(): nearest, ties to even, as the 1.5*2**52 trick
        acc += step
    return out


class Rig:
    def __init__(self, path):
        from elftools.elf.elffile import ELFFile
        from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
        from unicorn import arm_const as A
        data = open(path, "rb").read()
        if hashlib.sha256(data).hexdigest() != SHA256:
            sys.exit("not the 1.60 EP085_Main_R (SHA-256 mismatch); refusing")
        self.A = A
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        with open(path, "rb") as f:
            for seg in ELFFile(f).iter_segments():
                if seg["p_type"] != "PT_LOAD":
                    continue
                v, o, fs, ms = seg["p_vaddr"], seg["p_offset"], seg["p_filesz"], seg["p_memsz"]
                base = v & ~0xfff
                try:
                    uc.mem_map(base, ((v + ms + 0xfff) & ~0xfff) - base)
                except UcError:
                    pass
                uc.mem_write(v, data[o:o + fs])
        self.STACK, self.HEAP, self.OBJ, self.RET = 0x70000000, 0x60000000, 0x50000000, 0x40000000
        uc.mem_map(self.STACK, 0x100000)
        uc.mem_map(self.HEAP, 0x1000000)
        uc.mem_map(self.OBJ, 0x10000)
        uc.mem_map(self.RET, 0x1000)
        uc.reg_write(A.UC_ARM_REG_C1_C0_2, uc.reg_read(A.UC_ARM_REG_C1_C0_2) | (0xf << 20))
        uc.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
        self.hp = self.HEAP
        for a in (PLT_MALLOC, PLT_REALLOC, PLT_FREE, ASSERT_LOG):
            uc.hook_add(UC_HOOK_CODE, self._stub, begin=a, end=a)

    def _alloc(self, n):
        a = self.hp
        self.hp += (n + 15) & ~15
        return a

    def _stub(self, uc, addr, size, _):
        A = self.A
        if addr == PLT_MALLOC:
            uc.reg_write(A.UC_ARM_REG_R0, self._alloc(uc.reg_read(A.UC_ARM_REG_R0)))
        elif addr == PLT_REALLOC:
            old, n = uc.reg_read(A.UC_ARM_REG_R0), uc.reg_read(A.UC_ARM_REG_R1)
            new = self._alloc(n)
            if old:
                uc.mem_write(new, bytes(uc.mem_read(old, n)))
            uc.reg_write(A.UC_ARM_REG_R0, new)
        uc.reg_write(A.UC_ARM_REG_PC, uc.reg_read(A.UC_ARM_REG_LR))

    def grid(self, length, n, kmin):
        A, uc = self.A, self.uc
        holder, data, arr = self.OBJ, self.OBJ + 0x100, self.OBJ + 0x200
        uc.mem_write(self.OBJ, b"\0" * 0x400)
        uc.mem_write(holder + 0x14, struct.pack("<i", kmin))   # kMinLengthSamples
        uc.mem_write(data + 0x2c, struct.pack("<i", 0))        # manual grid count: none
        uc.mem_write(data + 0x30, struct.pack("<i", n))        # nGrids
        uc.mem_write(data + 0x38, struct.pack("<i", length))   # sample length
        for r, v in ((A.UC_ARM_REG_R0, holder), (A.UC_ARM_REG_R1, arr), (A.UC_ARM_REG_R2, data),
                     (A.UC_ARM_REG_SP, self.STACK + 0x80000), (A.UC_ARM_REG_LR, self.RET)):
            uc.reg_write(r, v)
        uc.emu_start(FUNC, self.RET, count=200000)
        p, _, cnt = struct.unpack("<iii", uc.mem_read(arr, 12))
        return list(struct.unpack("<%di" % cnt, uc.mem_read(p, 4 * cnt))) if cnt else []


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    rig = Rig(sys.argv[1])
    random.seed(16)
    cases = [(44100, 16, 1000), (44101, 16, 1000), (100000, 3, 1000), (88200, 7, 1000),
             (1000, 8, 1000), (999, 8, 1000), (500, 4, 1000), (10, 4, 1), (6, 4, 1)]
    cases += [(random.randint(1000, 64 * 44100), random.randint(1, 64), 1000) for _ in range(298)]
    bad = 0
    for length, n, kmin in cases:
        got, want = rig.grid(length, n, kmin), slice_grid(length, n, kmin)
        if got != want:
            bad += 1
            print("MISMATCH", length, n, kmin, got[:8], want[:8])
    print("example 44101 samples / 16:", rig.grid(44101, 16, 1000))
    print("ties 6 / 4:", rig.grid(6, 4, 1))
    print(f"{'PASS' if not bad else 'FAIL'}: {len(cases)} cases, {bad} mismatches")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
