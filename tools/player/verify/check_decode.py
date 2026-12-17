# SP-16 firmware research, tools/player/verify. Own code (MIT, see LICENSE at the repository root); no firmware bytes.
"""Check tools/player/sample_decode.py (A-H014 part 1: sample decoding) against the real 1.60 routines in emulation.

S  static: constants read from your app (Config rate / limits, pool geometry, scales) and the converter literals of both
   analyze functions.
A  load gate: synthetic files (built here at run time) through the real loader 0xc021c with the real factory 0xbcae8
   (both decoder types registered by calling 0xbc9a8 as the static init 0xbcc94 does), real analyze, real Config
   0xbf230, real pool / page fill: status (+0x34) and source fields vs sample_decode.analyze, incl. 48 / 22.05 / 96 kHz,
   float, extensible, 8/32-bit, 3 channels, AIFC compressions, extensions.
B  conversion: WAV, AIFF, AIFC NONE/twos/in24/sowt x 16/24-bit x mono/stereo x 4 signals (full scale, zero, LSB steps
   incl. min/max, random): reads through the real reader slot 9 0xbfa28 -> BufferedAudioSource::read 0xbfbe8 ->
   converter at starts around 0, chunk (0x400 bytes) and page (4096 bytes) boundaries and past the end, raw float32 bits
   vs sample_decode.read.
C  alternative laws that must fail (scale 1/(2^(n-1)-1), endianness, channel order, mono -> zero right).
D  limits: 2822400 frames load, 2822401 are refused (9); pool exhaustion (3).
--plant scale|endian|interleave|mono_zero|rate applies a model error that must make the check exit 1.

Stand-ins (disclosed): File::existsAsFile -> true, File::createInputStream -> a Python InputStream over the synthetic
bytes, libc memcmp / strncpy / strcasecmp / towlower in Python, log printers 0x4f7534 / 0x4f782c skipped, the path is a hand-built
juce::String, the pool is the real pool object with fewer pages than the unit's 0x10000.  Threads are not run (the
loader is called directly; on the unit it runs from the reader open 0xc1810).  Inputs: your own 1.60 EP085_Main_R
(SP16_APP) and SP16_LIBDIR.  Nothing is written unless --out FILE is given (JSON report).

Run from the repository root:
  SP16_APP=... SP16_LIBDIR=... .venv/bin/python tools/player/verify/check_decode.py [--plant X] [--skip-limits] [--out F]
"""
import argparse, hashlib, json, os, random, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "tools", "seq", "verify", "lib")]
import standins, emu
from standins import fake_obj

POOL_CTOR, POOL_SET = 0x50190c, 0xc01f4
CFG_BUILDER, CFG = 0xbde18, 0xb81b5c
BAS_CTOR, LOADER, BAS_READ, READER_READ = 0xc0130, 0xc021c, 0xbfbe8, 0xbfa28
REGISTER, FACTORY = 0xbc9a8, 0xbcae8
WAV_TYPE_VT, AIFF_TYPE_VT = 0x832c28, 0x832920
EXISTS, CREATE_IS = 0x646364, 0x64e77c
LOG1, LOG2 = 0x4f7534, 0x4f782c
MAGIC = 0x5e715e28


def replace(e, addr, f):
    """Run f(e) instead of the function at addr: f sets r0/r1, then return to LR."""
    def cb(em):
        f(em); em.uc.reg_write(emu.PC, em.uc.reg_read(emu.LR))
    e.add_watch(addr, cb)


def _cstr(e, a):
    out = b""
    while True:
        c = e.rd(a, 1)
        if c == b"\0": return out
        out += c; a += 1


def _strcasecmp(e):
    a, b = _cstr(e, e.r(0)).lower(), _cstr(e, e.r(1)).lower()
    e.setr(0, 0 if a == b else (-1 if a < b else 1))


def _memcmp(e):
    a, b = e.rd(e.r(0), e.r(2)), e.rd(e.r(1), e.r(2))
    e.setr(0, 0 if a == b else (-1 if a < b else 1))


def _strncpy(e):
    d, src, n = e.r(0), e.r(1), e.r(2)
    b = _cstr(e, src)[:n]
    e.wr(d, b + b"\0" * (n - len(b)))
    e.setr(0, d)


class Rig:
    def __init__(self, npages=2048):
        emu.STUBS["strncpy"] = (_strncpy, "libc strncpy, harness stand-in")
        emu.STUBS["towlower"] = (lambda em: em.setr(0, ord(chr(em.r(0)).lower()[0]) if em.r(0) < 0x110000 else em.r(0)),
                                 "libc towlower, harness stand-in")
        emu.STUBS["memcmp"] = (_memcmp, "libc memcmp, harness stand-in")
        emu.STUBS["strcasecmp"] = (_strcasecmp, "libc strcasecmp (ASCII lower-case compare), harness stand-in")
        e = self.e = standins.make_emu()
        self.log = []
        replace(e, LOG1, lambda em: self.log.append(("log", em.r(2))))
        replace(e, LOG2, lambda em: self.log.append(("assert", em.r(2))))
        replace(e, EXISTS, lambda em: em.setr(0, 1))
        replace(e, CREATE_IS, lambda em: em.setr(0, self._new_stream()))
        self.stream_calls = []
        # real pool + global
        self.pool = e.malloc(0x100); e.wr(self.pool, b"\0" * 0x100)
        e.call(POOL_CTOR, self.pool, 0x1000, npages, 0)
        e.call(POOL_SET, self.pool)
        assert e.u32(0xb81bd0) == self.pool
        # real Config singleton (built by the reader factory 0xbde18 on first call)
        self.reader, _ = e.call(CFG_BUILDER)
        assert e.u32(CFG) == 0x832d80
        # decoder types, registered as the static init 0xbcc94 does (Wav first, then Aiff)
        for vt in (WAV_TYPE_VT, AIFF_TYPE_VT):
            t = e.malloc(8); e.w32(t, vt); e.w32(t + 4, MAGIC)
            e.call(REGISTER, t)
        self.data = b""

    def config(self):
        e = self.e
        return {"vt": e.u32(CFG), "pool_ptr": e.u32(CFG + 4), "max_bytes": e.u32(CFG + 8), "max_frames": e.u32(CFG + 12),
                "refuse_flag": e.rd(CFG + 16, 1)[0]}

    # ---- juce::String path -----------------------------------------------------------------------------------
    def jstring(self, s):
        e = self.e; b = s.encode() + b"\0"
        h = e.malloc(8 + len(b) + 8); e.w32(h, 0x3fffffff); e.w32(h + 4, len(b) + 8); e.wr(h + 8, b)
        holder = e.malloc(4); e.w32(holder, h + 8)
        return holder

    # ---- InputStream stand-in ----------------------------------------------------------------------------------
    def _new_stream(self):
        st = {"pos": 0}
        data = self.data
        calls = self.stream_calls

        def read(em):
            buf, n = em.r(1), em.r(2)
            n = max(0, min(n, len(data) - st["pos"]))
            em.wr(buf, data[st["pos"]:st["pos"] + n]) if n else None
            st["pos"] += n; calls.append(("read", n)); em.setr(0, n)

        def getpos(em):
            em.setr(0, st["pos"] & 0xffffffff); em.setr(1, st["pos"] >> 32); calls.append(("getpos", st["pos"]))

        def setpos(em):
            p = em.r(2) | (em.r(3) << 32)
            if p >= 1 << 63: p -= 1 << 64
            st["pos"] = max(0, min(p, len(data))); calls.append(("setpos", p)); em.setr(0, 1)

        def skip(em):
            p = em.r(2) | (em.r(3) << 32)
            st["pos"] = max(0, min(st["pos"] + p, len(data))); calls.append(("skip", p))

        def total(em):
            em.setr(0, len(data) & 0xffffffff); em.setr(1, 0)

        def exhausted(em):
            em.setr(0, 1 if st["pos"] >= len(data) else 0)

        slots = {1: lambda em: None, 2: total, 3: exhausted, 4: read, 22: getpos, 23: setpos, 24: skip}
        self._nstream = getattr(self, "_nstream", 0) + 1
        return fake_obj(self.e, "H14Stream%d" % self._nstream, slots, size=0x20, nslots=40)

    # ---- load ------------------------------------------------------------------------------------------------
    def load(self, filename, data):
        """Fresh BufferedAudioSource (real ctor, real Config), real loader 0xc021c on `filename` with file bytes `data`.
        Returns (status, BAS address)."""
        e = self.e
        self.data = data; self.log.clear(); self.stream_calls.clear()
        bas = e.malloc(0x80); e.wr(bas, b"\0" * 0x80)
        e.call(BAS_CTOR, bas, CFG)
        path = self.jstring(filename)
        r0, _ = e.call(LOADER, bas, path)
        st = e.u32(bas + 0x34)
        assert r0 == st, (r0, st)
        return st, bas

    def fields(self, bas):
        e = self.e
        b = e.rd(bas + 0x38, 4)
        return {"status": e.u32(bas + 0x34), "flag38": b[0], "bytes_per_sample": b[1], "channels": b[2], "le_flag": b[3],
                "converter": e.u32(bas + 0x3c), "frames": e.u32(bas + 0x40), "sample_rate": e.u32(bas + 0x44),
                "bytes_per_frame": e.u32(bas + 0x50), "chunk_frames": e.u32(bas + 0x54), "page_shift": e.u32(bas + 0x1c),
                "total_bytes": e.u32(bas + 0x24), "pages": e.u32(bas + 0x20), "table_cap": e.u32(bas + 0x2c),
                "table_used": e.u32(bas + 0x30)}

    def read(self, bas, start, n):
        """Real reader slot 9 (0xbfa28) on a reader whose +0xc is `bas` -> 0xbfbe8 -> converter. Returns raw float32
        bytes (n stereo frames)."""
        e = self.e
        rd = e.malloc(0x40); e.wr(rd, b"\0" * 0x40); e.w32(rd + 0xc, bas)
        dst = e.malloc(8 * n + 16)
        dst = (dst + 15) & ~15
        e.wr(dst, b"\xa5" * (8 * n))
        e.call(READER_READ, rd, start & 0xffffffff, n, dst)
        return e.rd(dst, 8 * n)


# =====================================================================================================================
# synthetic files (built at run time)
def wav_file(ch, bits, rate, pcm, fmt_tag=1, byte_rate=None, extra_chunk=False, fmt_size=16, data_size=None):
    ba = ch * bits // 8
    fmt = struct.pack("<HHIIHH", fmt_tag, ch, rate, rate * ba if byte_rate is None else byte_rate, ba, bits)
    fmt += b"\0" * (fmt_size - 16)
    body = b"WAVE"
    if extra_chunk: body += b"LIST" + struct.pack("<I", 5) + b"abcde\0"          # odd size, padded
    body += b"fmt " + struct.pack("<I", fmt_size) + fmt
    body += b"data" + struct.pack("<I", len(pcm) if data_size is None else data_size) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


def ext80(rate):
    """IEEE 80-bit extended of an integer rate (AIFF COMM)."""
    e = rate.bit_length() - 1
    return struct.pack(">HQ", 0x3fff + e, rate << (63 - e))


def aiff_file(ch, bits, rate, pcm, form=b"AIFF", comp=None, comm_extra=0, ssnd_size=None):
    nfr = len(pcm) // (ch * bits // 8)
    comm = struct.pack(">hIh", ch, nfr, bits) + ext80(rate)
    if form == b"AIFC": comm += comp + b"\x00\x00"
    comm += b"\0" * comm_extra
    body = form + b"COMM" + struct.pack(">I", len(comm)) + comm
    body += b"SSND" + struct.pack(">I", (len(pcm) + 8) if ssnd_size is None else ssnd_size) + b"\0" * 8 + pcm
    return b"FORM" + struct.pack(">I", len(body)) + body


def pack(vals, nbytes, le):
    return b"".join((v & ((1 << (8 * nbytes)) - 1)).to_bytes(nbytes, "little" if le else "big") for v in vals)


def signals(nbytes, nch, nfr, seed):
    lo, hi = -(1 << (8 * nbytes - 1)), (1 << (8 * nbytes - 1)) - 1
    rnd = random.Random(seed)
    n = nfr * nch
    full = [hi if (k // nch + k % nch) % 2 == 0 else lo for k in range(n)]
    zero = [0] * n
    steps = [((k % 33) - 16) for k in range(n)]
    steps[:8] = [lo, lo + 1, hi - 1, hi, 1, -1, 2, -2][:min(8, n)]
    rand = [rnd.randint(lo, hi) for _ in range(n)]
    return {"fullscale": full, "zero": zero, "lsb_steps": steps, "random": rand}


FORMATS = []        # (label, filename, builder(ch, bits, rate, pcm), le)
FORMATS.append(("WAV", "s.wav", lambda ch, b, r, p: wav_file(ch, b, r, p), 1))
FORMATS.append(("AIFF", "s.aif", lambda ch, b, r, p: aiff_file(ch, b, r, p), 0))
for comp, le in ((b"NONE", 0), (b"twos", 0), (b"in24", 0), (b"sowt", 1)):
    FORMATS.append(("AIFC-" + comp.decode(), "s.aiff", lambda ch, b, r, p, comp=comp: aiff_file(ch, b, r, p, b"AIFC", comp), le))


def rejection_cases():
    p16 = pack(range(-40, 40), 2, True)
    p8 = bytes(range(80)); p32 = pack(range(-20, 20), 4, True)
    pb = pack(range(-40, 40), 2, False)
    C = [("wav float (fmt 3, 32 bit)", "f.wav", wav_file(2, 32, 44100, p32, fmt_tag=3)),
         ("wav extensible 0xfffe", "e.wav", wav_file(2, 16, 44100, p16, fmt_tag=0xfffe, fmt_size=40)),
         ("wav 8-bit", "b8.wav", wav_file(1, 8, 44100, p8)),
         ("wav 32-bit pcm", "b32.wav", wav_file(2, 32, 44100, p32)),
         ("wav 3 channels", "c3.wav", wav_file(3, 16, 44100, pack(range(-30, 30), 2, True))),
         ("wav 48000", "r48.wav", wav_file(2, 16, 48000, p16)),
         ("wav 22050", "r22.wav", wav_file(2, 16, 22050, p16)),
         ("wav 96000", "r96.wav", wav_file(2, 24, 96000, pack(range(-30, 30), 3, True))),
         ("wav 44099", "r44099.wav", wav_file(1, 16, 44099, p16)),
         ("wav byteRate 0", "br0.wav", wav_file(2, 16, 44100, p16, byte_rate=0)),
         ("wav no data chunk", "nd.wav", wav_file(2, 16, 44100, b"", data_size=0)[:-8]),
         ("wav extra LIST chunk + fmt size 18", "x.wav", wav_file(2, 16, 44100, p16, extra_chunk=True, fmt_size=18)),
         ("upper-case .WAV", "U.WAV", wav_file(2, 16, 44100, p16)),
         ("upper-case .AIF", "U.AIF", aiff_file(2, 16, 44100, pb)),
         (".aiff AIFF", "a.aiff", aiff_file(2, 16, 44100, pb)),
         ("aiff 48000", "r48.aif", aiff_file(2, 16, 48000, pb)),
         ("aiff 22050", "r22.aif", aiff_file(1, 16, 22050, pb)),
         ("aiff COMM size 20", "c20.aif", aiff_file(2, 16, 44100, pb, comm_extra=2)),
         ("aifc fl32", "fl.aiff", aiff_file(2, 16, 44100, pb, b"AIFC", b"fl32")),
         ("aifc ulaw", "ul.aiff", aiff_file(2, 16, 44100, pb, b"AIFC", b"ulaw")),
         ("aiff 8-bit", "b8.aif", aiff_file(1, 8, 44100, bytes(80))),
         ("wav content named .flac", "w.flac", wav_file(2, 16, 44100, p16)),
         ("wav content named .mp3", "w.mp3", wav_file(2, 16, 44100, p16)),
         ("wav content named .aif", "w.aif", wav_file(2, 16, 44100, p16)),
         ("aiff content named .wav", "a.wav", aiff_file(2, 16, 44100, pb)),
         ("no extension", "noext", wav_file(2, 16, 44100, p16)),
         ("empty path", "", wav_file(2, 16, 44100, p16)),
         ("wav short data (header says more)", "sh.wav", wav_file(2, 16, 44100, p16, data_size=len(p16) + 400))]
    return C


# =====================================================================================================================
FAILS = []


def check(ok, msg):
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok: FAILS.append(msg)


def apply_plant(M, plant):
    if plant == "scale":            # 1/(2^(n-1)-1) instead of 2^-(n-1)
        M._scale = lambda c, nb: 1.0 / ((1 << (8 * nb - 1)) - 1)
    elif plant == "endian":         # byte order swapped
        f = M.sample_int; M.sample_int = lambda b, le, nb: f(b, 1 - le, nb)
    elif plant == "interleave":     # channels swapped
        f = M.convert
        def g(c, raw, le, nb, nch):
            o = f(c, raw, le, nb, nch)
            return [o[i ^ 1] for i in range(len(o))]
        M.convert = g
    elif plant == "mono_zero":      # mono -> right channel 0
        f = M.convert
        def g(c, raw, le, nb, nch):
            o = f(c, raw, le, nb, nch)
            return [x if (nch == 2 or i % 2 == 0) else 0 for i, x in enumerate(o)]
        M.convert = g
    elif plant == "rate":           # 48 kHz accepted
        f = M.analyze
        def g(c, name, data, pool_free_pages=None):
            c2 = dict(c); r = f(c2, name, data, pool_free_pages)
            if r.get("status") == 1 and r.get("rate") == 48000:
                c2["rate"] = 48000; r = f(c2, name, data, pool_free_pages)
            return r
        M.analyze = g


FIELDS = ("rate", "channels", "nbytes", "le", "frames", "converter", "bytes_per_frame", "chunk_frames")


def rig_fields(rig, bas):
    f = rig.fields(bas)
    return {"rate": f["sample_rate"], "channels": f["channels"], "nbytes": f["bytes_per_sample"], "le": f["le_flag"],
            "frames": f["frames"], "converter": f["converter"], "bytes_per_frame": f["bytes_per_frame"],
            "chunk_frames": f["chunk_frames"]}


def section_s(M, c, rep):
    print("== S static (constants from your app; converter selection literals in both analyze functions)")
    data = open(os.environ["SP16_APP"], "rb").read()
    u32 = lambda va: struct.unpack_from("<I", data, va - 0x8000)[0]
    rep["constants"] = {k: v for k, v in c.items()}
    # literal pools that hold the converter pointers next to the analyze functions (order as decompiled)
    wav_lits = {u32(a) for a in range(0xbd358, 0xbd37c, 4)}
    aiff_lits = {u32(a) for a in range(0xbc0a0, 0xbc0c4, 4)}
    conv = set(M.CONVERTERS.values())
    check(conv <= wav_lits and conv <= aiff_lits and 0xbc120 in aiff_lits,
          "S1: all 8 converters are literals of WavFormatDecoder::analyze and AiffFormatDecoder::analyze (+0xbc120 raw copy in Aiff)")
    check(c["rate"] == 44100 and c["max_frames"] == 2822400 and c["max_bytes"] == 16934400 and c["page"] == 4096,
          "S2: Config rate 44100 (0xbf230), max frames 2822400 / max bytes 16934400 (0xbdea8), page 0x1000 x 0x10000 (0x56e824)")


def section_a(M, c, rep):
    print("== A load gate: real loader 0xc021c status + source fields vs model.analyze")
    rig = Rig(npages=512)
    rows = []; bad = 0
    rate_args = []
    rig.e.add_watch(0xbf230, lambda em: rate_args.append(em.r(1)))
    for label, name, data in rejection_cases():
        st, bas = rig.load(name, data)
        m = M.analyze(c, name, data)
        real = rig_fields(rig, bas) if st == 0 else {}
        ok = st == m["status"] and (st != 0 or all(real[k] == m[k] for k in FIELDS))
        bad += not ok
        rows.append({"case": label, "file": name, "real_status": st, "model_status": m["status"], "equal": ok,
                     "config_rate_arg": rate_args[-1] if rate_args else None})
        rate_args.clear()
        print("   %-38s real %d model %d %s" % (label, st, m["status"], "" if ok else "<-- MISMATCH"))
    rep["gate"] = rows
    check(bad == 0, "A: %d gate cases (formats, rates, extensions, malformed headers): real status == model, %d mismatching"
          % (len(rows), bad))
    return rows


def section_b(M, c, rep, nfr=2500):
    print("== B conversion: real read 0xbfa28 -> 0xbfbe8 -> converter vs model.read (float32 bits)")
    rig = Rig(npages=2048)
    res = []; bad = 0; nread = 0; seen = set()
    for label, name, build, le in FORMATS:
        for bits in (16, 24):
            for ch in (1, 2):
                nb = bits // 8
                for sname, vals in signals(nb, ch, nfr, 20261216 + bits + ch).items():
                    pcm = pack(vals, nb, le)
                    data = build(ch, bits, 44100, pcm)
                    st, bas = rig.load(name, data)
                    m = M.analyze(c, name, data)
                    real = rig_fields(rig, bas) if st == 0 else {}
                    okf = st == 0 and m["status"] == 0 and all(real[k] == m[k] for k in FIELDS)
                    seen.add(real.get("converter"))
                    bpf = nb * ch; per_page = 4096 / bpf
                    starts = [-5, -1, 0, 1, 169, 170, 171, int(per_page) - 1, int(per_page), int(per_page) + 1,
                              1000, nfr - 3, nfr - 1, nfr + 2]
                    okr = True; first = None
                    for s0 in starts:
                        for n in (1, 7, 171, 300):
                            got = struct.unpack("<%dI" % (2 * n), rig.read(bas, s0, n))
                            want = M.read(c, m, s0, n) if okf else None
                            nread += 1
                            if list(got) != want:
                                okr = False
                                if first is None: first = (s0, n)
                    whole = struct.unpack("<%dI" % (2 * (nfr + 4)), rig.read(bas, 0, nfr + 4))
                    okw = okf and list(whole) == M.read(c, m, 0, nfr + 4)
                    ok = okf and okr and okw
                    bad += not ok
                    res.append({"format": label, "bits": bits, "ch": ch, "signal": sname, "converter": hex(real.get("converter", 0)),
                                "fields_equal": okf, "reads_equal": okr, "whole_equal": okw, "first_mismatch": first,
                                "sha256_whole": hashlib.sha256(struct.pack("<%dI" % len(whole), *whole)).hexdigest()})
                    if not ok: print("   MISMATCH %s %d-bit %dch %s fields %s first %s" % (label, bits, ch, sname, okf, first))
                print("   %-10s %2d-bit %d ch  converter %s  (4 signals done)" % (label, bits, ch, hex(real.get("converter", 0))))
    rep["conversion"] = res
    check(bad == 0 and set(M.CONVERTERS.values()) <= seen,
          "B: %d format x signal cases, %d reads + whole-sample reads, all 8 converters exercised: %d mismatching"
          % (len(res), nread, bad))
    return rig


def section_c(M, c, rep):
    print("== C alternative laws (each must FAIL against the real converters)")
    rig = Rig(npages=256)
    alts = {}
    cases = [("WAV", "s.wav", FORMATS[0][2], 1), ("AIFF", "s.aif", FORMATS[1][2], 0)]
    import copy
    for alt in ("scale", "endian", "interleave", "mono_zero", "int32_shift8"):
        hit = 0; tot = 0
        for label, name, build, le in cases:
            for bits in (16, 24):
                for ch in (1, 2):
                    nb = bits // 8
                    vals = signals(nb, ch, 300, 7)["random"]
                    data = build(ch, bits, 44100, pack(vals, nb, le))
                    st, bas = rig.load(name, data)
                    got = list(struct.unpack("<600I", rig.read(bas, 0, 300)))
                    m = M.analyze(c, name, data)
                    if alt == "int32_shift8":
                        want = []
                        for j in range(300):
                            fr = m["raw"][j * nb * ch:(j + 1) * nb * ch]
                            v = [M.sample_int(fr[i * nb:(i + 1) * nb], le, nb) for i in range(ch)]
                            if ch == 1: v = v * 2
                            want += [M.f32bits((x << (32 - 8 * nb)) * 2.0 ** -31) for x in v]
                    else:
                        saved = (M._scale, M.sample_int, M.convert)
                        apply_plant(M, alt)
                        want = M.read(c, m, 0, 300)
                        M._scale, M.sample_int, M.convert = saved
                    tot += 1; hit += got == want
        alts[alt] = {"cases": tot, "equal_to_real": hit}
        print("   alt %-13s equal to real in %d / %d format cases" % (alt, hit, tot))
    rep["alternatives"] = alts
    check(all(alts[a]["equal_to_real"] < alts[a]["cases"] for a in ("scale", "endian", "interleave", "mono_zero")),
          "C: scale 1/(2^(n-1)-1), swapped endianness, swapped channels, mono->zero right each fail on >= 1 case")
    print("   note: int32<<(32-n) * 2^-31 is the same number as int * 2^-(n-1) (exact in float32): %s"
          % ("indistinguishable (equal in all cases)" if alts["int32_shift8"]["equal_to_real"] == alts["int32_shift8"]["cases"] else "differs"))


def section_d(M, c, rep):
    print("== D limits: max frames boundary (16-bit mono) and pool exhaustion")
    out = {}
    rig = Rig(npages=1500)
    mx = c["max_frames"]
    for nfr in (mx, mx + 1):
        pcm = bytes(2 * nfr) if nfr == mx else b""
        data = wav_file(1, 16, 44100, pcm, data_size=2 * nfr)
        st, bas = rig.load("big.wav", data)
        m = M.analyze(c, "big.wav", data, pool_free_pages=1500)
        f = rig.fields(bas)
        out["frames_%d" % nfr] = {"real_status": st, "model_status": m["status"], "frames": f["frames"], "pages": f["pages"]}
        print("   frames %d: real status %d (frames %d, pages %d), model %d" % (nfr, st, f["frames"], f["pages"], m["status"]))
    ok1 = out["frames_%d" % mx]["real_status"] == 0 == out["frames_%d" % mx]["model_status"] and \
        out["frames_%d" % (mx + 1)]["real_status"] == 9 == out["frames_%d" % (mx + 1)]["model_status"]
    check(ok1, "D1: %d frames load (status 0), %d frames are refused (status 9), model agrees" % (mx, mx + 1))
    rig = Rig(npages=8)
    rows = []
    for nfr in (4096, 8192, 8193, 100):
        data = wav_file(2, 16, 44100, bytes(4 * nfr))
        st, bas = rig.load("p.wav", data)
        used = sum(r["pages"] for r in rows if r["real_status"] == 0)
        m = M.analyze(c, "p.wav", data, pool_free_pages=8 - used)
        rows.append({"frames": nfr, "real_status": st, "model_status": m["status"], "pages": (4 * nfr + 4095) // 4096})
        print("   pool 8 pages, request %d frames (%d pages): real %d model %d" % (nfr, rows[-1]["pages"], st, m["status"]))
    out["pool"] = rows
    check(all(r["real_status"] == r["model_status"] for r in rows) and any(r["real_status"] == 3 for r in rows),
          "D2: pool exhaustion -> status 3, model agrees (%d loads)" % len(rows))
    rep["limits"] = out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", choices=("scale", "endian", "interleave", "mono_zero", "rate"))
    ap.add_argument("--skip-limits", action="store_true"); ap.add_argument("--out")
    a = ap.parse_args()
    sys.path.insert(0, os.path.join(ROOT, "tools", "player"))
    import sample_decode as M
    c = M.load(os.environ["SP16_APP"])
    if a.plant: apply_plant(M, a.plant); print("PLANTED model error: %s" % a.plant)
    rep = {"plant": a.plant}
    t0 = time.time()
    section_s(M, c, rep)
    section_a(M, c, rep)
    section_b(M, c, rep)
    if not a.plant: section_c(M, c, rep)
    if not a.skip_limits: section_d(M, c, rep)
    rep["fails"] = FAILS; rep["seconds"] = round(time.time() - t0, 1)
    if a.out:
        with open(a.out, "w") as fh: json.dump(rep, fh, indent=1, default=str)
    print("RESULT: %s (%d failing checks)" % ("PASS" if not FAILS else "FAIL", len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
