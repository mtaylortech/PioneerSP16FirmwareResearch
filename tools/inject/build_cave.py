#!/usr/bin/env python3
"""Assemble cave.s and write patch.json: every write the injector makes, with the bytes it expects first.

    python3 build_cave.py --app /path/to/your/EP085_Main_R     # firmware 1.60 only (hash checked)
    python3 build_cave.py --check                              # no app file: re-assemble and compare with patch.json

Needs clang with the ARM target (`clang -target armv7a-none-eabi`; Apple clang has it). The app file is your own copy
of the 1.60 application (from the 1.60 package's application archive); this repository does not include it.

patch.json does **not** store the original bytes of the cave area (they are part of the application file). The unit
agent reads them from the running application's own executable (/proc/<pid>/exe) before it writes anything.
With --app, this script also checks that the hook word and the vtable slot the cave tests are what 1.60 has.
"""
import argparse, hashlib, json, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP_SHA256 = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"   # EP085_Main_R 1.60
HOOK = 0x56dcc4            # bl 0x56d1b8 (record converter) in UIThread::run
HOOK_ORIG = 0xebfffd3b
CONV = 0x56d1b8
CAVE = 0xb67c00            # tail of the r-x mapping: the text segment's file size ends at 0xb67a88, the mapping at 0xb68000
CAVE_MAX = 0x100
DATA = 0xf6ee00            # bss tail: _end 0xf6ec8c, brk starts at 0xf6f000
DATA_LEN = 0x120
TEXT_VADDR, TEXT_END_FILE, TEXT_MAP_END = 0x8000, 0xb67a88, 0xb68000
VT_SLOT2_PTR = 0x931288 + 8   # UIInputManager vtable + 8 must hold 0x55603c (the cave checks the same at run time)
SLOT2 = 0x55603c
LAYOUT = {"armed": 0x0, "cnt_all": 0x4, "cnt_inj": 0x8, "enc_req": 0xc, "enc_done": 0x14, "uithread": 0x1c,
          "mask": 0x20, "val": 0xa0}


def text_of(obj):
    """.text of a 32-bit little-endian ELF relocatable object"""
    b = open(obj, "rb").read()
    shoff, = struct.unpack_from("<I", b, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", b, 0x2e)
    secs = [struct.unpack_from("<IIIIIIIIII", b, shoff + i * shentsize) for i in range(shnum)]
    stroff = secs[shstrndx][4]
    for s in secs:
        name = b[stroff + s[0]:b.index(b"\0", stroff + s[0])]
        if name == b".text":
            return b[s[4]:s[4] + s[5]]
    raise SystemExit("no .text in %s" % obj)


def bl(src, dst):
    """ARM-mode `bl dst` placed at src (always condition)"""
    off = (dst - (src + 8)) >> 2
    assert -(1 << 23) <= off < (1 << 23)
    return 0xeb000000 | (off & 0xffffff)


def assemble():
    if not shutil.which("clang"):
        raise SystemExit("clang not found (needs the armv7a-none-eabi target)")
    with tempfile.TemporaryDirectory() as td:
        o = os.path.join(td, "cave.o")
        subprocess.run(["clang", "-target", "armv7a-none-eabi", "-c", os.path.join(HERE, "cave.s"), "-o", o], check=True)
        code = text_of(o)
    assert len(code) <= CAVE_MAX and CAVE >= TEXT_END_FILE and CAVE + len(code) <= TEXT_MAP_END
    lit = struct.unpack_from("<III", code, len(code) - 12)
    assert lit == (CONV, SLOT2, DATA), "literal pool of cave.s does not match the constants here"
    return code


def patch_dict(code):
    return {
        "app": {"version": "1.60", "sha256": APP_SHA256},
        "conv": hex(CONV),
        "hook": {"va": hex(HOOK), "orig": struct.pack("<I", HOOK_ORIG).hex(), "new": struct.pack("<I", bl(HOOK, CAVE)).hex()},
        "cave": {"va": hex(CAVE), "orig": "from-exe", "new": code.hex()},
        "data": {"va": hex(DATA), "len": DATA_LEN, "orig": "zero"},
        "layout": LAYOUT,
        "note": "cave.orig is read by the unit agent from /proc/<pid>/exe; data must be all zero before install",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", help="your own 1.60 EP085_Main_R")
    ap.add_argument("--check", action="store_true", help="only compare a fresh assembly with patch.json")
    a = ap.parse_args(argv)
    code = assemble()
    new = patch_dict(code)
    path = os.path.join(HERE, "patch.json")
    if a.check:
        old = json.load(open(path))
        ok = old == new
        print("patch.json %s the assembled cave (%d bytes)" % ("matches" if ok else "DIFFERS from", len(code)))
        return 0 if ok else 1
    if not a.app:
        ap.error("--app or --check")
    app = open(a.app, "rb").read()
    if hashlib.sha256(app).hexdigest() != APP_SHA256:
        raise SystemExit("%s is not the 1.60 EP085_Main_R (SHA-256 differs)" % a.app)
    fo = lambda va: va - TEXT_VADDR          # the text LOAD segment has file offset 0 at vaddr 0x8000
    assert struct.unpack_from("<I", app, fo(HOOK))[0] == HOOK_ORIG, "hook word"
    assert struct.unpack_from("<I", app, fo(VT_SLOT2_PTR))[0] == SLOT2, "vtable slot 2"
    with open(path, "w") as f:
        json.dump(new, f, indent=1)
        f.write("\n")
    print("wrote patch.json: hook %s -> %s, cave %d bytes at %s" % (new["hook"]["orig"], new["hook"]["new"], len(code), hex(CAVE)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
