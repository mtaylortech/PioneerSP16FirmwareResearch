"""Heuristic `this`-field census for ARM member functions of target/EP085_Main_R_fw160 (1.60). Own code (cycle 001, H001).

For a function entered with r0 = this (+ optional adjustment), walk its instructions in address order (fall-through, no CFG
merge) keeping the set of registers that hold `this + k`. Records every ldr/str/ldrb/strb/ldrh/strh/ldrd/strd/vldr/vstr whose
base register holds `this + k` as (site, 'r'|'w', field offset = k + imm, size, text). Calls (bl/blx) clobber r0-r3, ip, lr;
a call with r0 = this + k is reported as a member call (callee closure). Path-insensitive and linear: a register redefined on
one branch is killed for the rest of the walk, so this under-reports; every cited site must be checked by hand (instruction
assertions in the harness)."""
import re

REG = {"sb": "r9", "sl": "r10", "fp": "r11", "ip": "r12"}
MEM = re.compile(r"^(\w+)(?:, (\w+))?, \[(\w+)(?:, #(-?0x[0-9a-f]+|-?\d+))?\](!?)$")
SIZE = {"ldr": 4, "str": 4, "ldrb": 1, "strb": 1, "ldrh": 2, "strh": 2, "ldrd": 8, "strd": 8, "ldrsb": 1, "ldrsh": 2,
        "vldr": None, "vstr": None}
COND = ("eq", "ne", "cs", "hs", "cc", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le")


def rn(r): return REG.get(r, r)


KNOWN = set(SIZE) | {"mov", "mvn", "add", "sub", "bl", "blx", "b", "bx", "movw", "movt", "and", "orr", "rsb", "lsl", "lsr"}


def base_mn(m):
    if len(m) > 2 and m[-2:] in COND and m[:-2] in KNOWN:
        return m[:-2], True
    return m, False


def walk(im, start, end, adj=0, plt=None):
    """Returns (accesses, member_calls). accesses: list of (site, rw, off, size, text); member_calls: list of (site, target, k)."""
    this = {"r0": adj}
    acc, calls = [], []
    for i in im.disasm(start, end):
        m, op = i.mnemonic, i.op_str
        bm, cond = base_mn(m)
        if m.startswith("vldr") or m.startswith("vstr"):
            bm = m[:4]
        mm = MEM.match(op)
        if bm in SIZE and mm:
            rd, rd2, rb, imm, wb = rn(mm.group(1)), mm.group(2), rn(mm.group(3)), mm.group(4), mm.group(5)
            if rb in this:
                off = this[rb] + (int(imm, 0) if imm else 0)
                sz = SIZE[bm] if SIZE[bm] else (8 if mm.group(1).startswith("d") else 4)
                acc.append((i.address, "w" if bm.startswith(("str", "vstr")) else "r", off, sz, "%s %s" % (m, op)))
            if bm.startswith("ldr") and not cond:
                this.pop(rd, None)
                if rd2: this.pop(rn(rd2), None)
            if wb and rb in this: this.pop(rb, None)
            continue
        if bm in ("bl", "blx"):
            if bm == "bl" and op.startswith("#") and "r0" in this:
                calls.append((i.address, int(op[1:], 16), this["r0"]))
            for r in ("r0", "r1", "r2", "r3", "r12", "lr"): this.pop(r, None)
            continue
        ops = [rn(x.strip()) for x in op.split(",")] if op else []
        if bm == "mov" and len(ops) == 2:
            if ops[1] in this: this[ops[0]] = this[ops[1]]
            elif not cond: this.pop(ops[0], None)
            continue
        if bm in ("add", "sub") and len(ops) == 3 and ops[2].startswith("#") and ops[1] in this:
            k = int(ops[2][1:], 0)
            this[ops[0]] = this[ops[1]] + (k if bm == "add" else -k)
            continue
        if bm in ("pop", "ldm", "ldmia"):
            for r in re.findall(r"\b(r\d+|sb|sl|fp|ip|lr)\b", op): this.pop(rn(r), None)
            continue
        # any other instruction writing ops[0] kills it
        if ops and not m.startswith(("cmp", "cmn", "tst", "teq", "push", "stm", "vst", "vpush", "b", "vcmp", "vmrs", "nop")) \
                and re.match(r"^(r\d+|sb|sl|fp|ip)$", ops[0]) and not cond:
            this.pop(ops[0], None)
    return acc, calls
