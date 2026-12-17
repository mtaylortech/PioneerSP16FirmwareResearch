# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Sample decoding of the 1.60 sample player (A-H014 part 1): file on disk -> BufferedAudioSource -> float frames.

Where it lives (1.60 EP085_Main_R, static source; see docs/sample-player/README.md):
  * loader 0xc021c(BAS, path) (called from the reader open 0xc1810): empty path -> 2; File::existsAsFile (0x646364,
    one sched_yield retry) -> 2; AudioFormatDecoderFactory::createDecoderFor 0xbcae8 -> NULL -> 1; analyze (vt+0xc):
    1 -> 6, 3 -> 2, other non-zero -> 1; copy decoder fields; bytes/channels/frames must be non-zero and
    Config vt[0] 0xbf230(rate) == (rate == 44100) else 1; frames > Config+0xc (2822400) -> 9 when Config+0x10 (1) is set
    (else truncated); pool pages for channels*bytes*frames (0x502e74) -> 3 when the pool is short; readRawSamples copies
    the raw data bytes (no conversion) into the pages -> 5 on a short read; then 0.
  * factory: two types, registered by the static init 0xbcc94 in this order: WavFormatDecoderType (canHandle 0xbce64:
    extension strcasecmp ".wav") and AiffFormatDecoderType (canHandle 0xbb9e8: ".aif" or ".aiff").  Detection is by
    file extension only; the header is checked afterwards by analyze.
  * WavFormatDecoder::analyze 0xbcfbc: "RIFF" + "WAVE", then chunks skipped (size rounded up to even) to "fmt ";
    the first 16 fmt bytes: format must be 1 (PCM), channels <= 2, bits 16 or 24; rate stored (any value); then
    "data" (searched from the end of the fmt chunk); frames = data size / (channels * bytes), 0 -> 1; byteRate == 0 -> 1
    (loader status 6).  Little-endian flag (+0xb) = 1 from the ctor 0xbd37c.
  * AiffFormatDecoder::analyze 0xbbcdc: "FORM" + ("AIFF" | "AIFC"), chunks skipped to "COMM"; 0xbba60: AIFF needs a
    COMM size of exactly 18; AIFC needs size > 18 and compression 'NONE' | 'twos' | 'in24' (big-endian) or 'sowt'
    (little-endian), anything else -> 2.  channels = low byte of the big-endian u16 (<= 2), bits 16 or 24, rate =
    (top 32 mantissa bits) >> ((0x1e - low exponent byte) & 0xff) (integer, 0 -> 2); "SSND" searched from the end of
    COMM; frames = (SSND size - 8) / (channels * bytes) (< 1 -> 1); data starts 8 bytes into SSND (offset field ignored).
  * converter (decoder +0xc -> BAS +0x3c), chosen by (little-endian flag, bytes, channels); always writes stereo
    float32 frames; mono is written to both channels; scale 2^-15 (16-bit) / 2^-23 (24-bit), exact in float32:
        LE 16/2 0xbc370   LE 16/1 0xbc194   LE 24/2 0xbc518   LE 24/1 0xbc22c
        BE 16/2 0xbc290   BE 16/1 0xbc13c   BE 24/2 0xbc428   BE 24/1 0xbc1cc
    (a ninth one, 0xbc120 = raw 8-byte copy, is selected only when decoder +8 != 0, which no 1.60 code sets.)
  * store: raw file bytes in 4096-byte pool pages (pool 0x10000 pages = 256 MiB, built at start-up 0x56e7bc ->
    0x50190c; page shift 12); BAS +0x40 frames, +0x44 rate, +0x50 bytes per frame, +0x54 = 0x400 / bytes per frame.
  * read 0xbfa28 (reader slot 9) -> BufferedAudioSource::read 0xbfbe8(start, n, dst): frames outside [0, frames) are
    0.0f; inside, chunks of +0x54 frames are gathered from the pages and passed to the converter.

`load(app)` reads every constant used here from your own 1.60 app (hash checked) and asserts the instruction words
that carry them.  `analyze(name, data, c)` -> dict (status and fields as the loader leaves them),
`convert(raw, le, nbytes, nch)` -> list of float32 bit patterns (2 per frame), `read(src, start, n)` -> float32 bits.
"""
import hashlib, struct

SHA = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"
CONVERTERS = {(1, 2, 2): 0xbc370, (1, 2, 1): 0xbc194, (1, 3, 2): 0xbc518, (1, 3, 1): 0xbc22c,
              (0, 2, 2): 0xbc290, (0, 2, 1): 0xbc13c, (0, 3, 2): 0xbc428, (0, 3, 1): 0xbc1cc}


def load(app):
    data = open(app, "rb").read()
    assert hashlib.sha256(data).hexdigest() == SHA, "not the 1.60 EP085_Main_R"
    u32 = lambda va: struct.unpack_from("<I", data, va - 0x8000)[0]            # text/rodata: file offset = VA - 0x8000
    imm16 = lambda w: ((w >> 4) & 0xf000) | (w & 0xfff)
    c = {}
    # 16-bit and 24-bit scales: literal words used by the mono converters (vldr s14, [pc, #..])
    c["scale16"] = u32(0xbc1c8); c["scale24"] = u32(0xbc228)
    assert c["scale16"] == 0x38000000 and c["scale24"] == 0x34000000
    # Config vt[0] 0xbf230: movw r0, #rate ; rate == r1
    w = u32(0xbf230); assert (w & 0xfff0f000) == 0xe3000000; c["rate"] = imm16(w)
    # default Config (0xbde18 / 0xbe728): d16 literal {max bytes, max frames}, refuse flag strb #1
    c["max_bytes"], c["max_frames"] = u32(0xbdea8), u32(0xbdeac)
    assert (u32(0xbeae8), u32(0xbeaec)) == (c["max_bytes"], c["max_frames"])
    assert u32(0xbde78) == 0xe3a03001 and u32(0xbde7c) == 0xe5c63010            # mov r3,#1 ; strb r3,[r6,#0x10]
    c["refuse"] = 1
    # pool: 0x56e7bc -> 0x50190c(pool, 0x1000, 0x10000, 0)
    assert u32(0x56e824) == 0xe3a01a01 and u32(0x56e830) == 0xe3a02801             # mov r1,#0x1000 ; mov r2,#0x10000
    c["page"], c["pool_pages"] = 0x1000, 0x10000
    c["chunk_bytes"] = 0x400
    return c


def f32bits(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def _scale(c, nbytes):
    return struct.unpack("<f", struct.pack("<I", c["scale16"] if nbytes == 2 else c["scale24"]))[0]


def sample_int(b, le, nbytes):
    v = int.from_bytes(b, "little" if le else "big")
    return v - (1 << (8 * nbytes)) if v >> (8 * nbytes - 1) else v


def convert(c, raw, le, nbytes, nch):
    """Bits of the float32 stereo frames the converter selected for (le, nbytes, nch) writes for `raw`."""
    s = _scale(c, nbytes); out = []
    fb = nbytes * nch
    for k in range(len(raw) // fb):
        fr = raw[k * fb:(k + 1) * fb]
        v = [sample_int(fr[i * nbytes:(i + 1) * nbytes], le, nbytes) for i in range(nch)]
        if nch == 1: v = [v[0], v[0]]
        out += [f32bits(v[0] * s), f32bits(v[1] * s)]     # exact: |v| < 2^23 and s is a power of two
    return out


def _chunks(data, start, ident, le):
    """Chunk walk as skipToChunk 0xbcf0c / 0xbbbec: 8-byte header, skip size rounded up to even. -> (pos, size) or None."""
    p = start
    while p + 8 <= len(data):
        cid = data[p:p + 4]; sz = int.from_bytes(data[p + 4:p + 8], "little" if le else "big")
        if cid == ident: return p + 8, sz
        p = p + 8 + ((sz + 1) & ~1)
    return None


def _wav(data):
    if data[:4] != b"RIFF" or len(data) < 12 or data[8:12] != b"WAVE": return None
    f = _chunks(data, 12, b"fmt ", True)
    if f is None or f[0] + 16 > len(data): return None
    fmt, ch, rate, brate, _, bits = struct.unpack_from("<HHIIHH", data, f[0])
    if ch > 2 or fmt != 1 or bits not in (16, 24): return None
    d = _chunks(data, f[0] + f[1], b"data", True)
    if d is None: return None
    nb = bits >> 3
    frames = d[1] // (ch * nb) if ch else 0
    return {"rate": rate, "channels": ch, "nbytes": nb, "le": 1, "frames": max(frames, 1), "data_pos": d[0],
            "byte_rate_zero": brate == 0}


def _aiff(data):
    if data[:4] != b"FORM" or len(data) < 12 or data[8:12] not in (b"AIFF", b"AIFC"): return None
    form = data[8:12]
    m = _chunks(data, 12, b"COMM", False)
    if m is None: return None
    pos, sz = m
    if form == b"AIFF":
        if sz != 18: return None
        kind = 1
    else:
        if sz <= 18: return None
        comp = data[pos + 18:pos + 22]
        kind = 1 if comp in (b"NONE", b"twos", b"in24") else (2 if comp == b"sowt" else 0)
        if kind == 0: return None
    if pos + 18 > len(data): return None
    ch = data[pos + 1]
    bits = int.from_bytes(data[pos + 6:pos + 8], "big")
    elo = data[pos + 9]; mant = int.from_bytes(data[pos + 10:pos + 14], "big")
    rate = mant >> ((0x1e - elo) & 0xff) if ((0x1e - elo) & 0xff) < 32 else 0
    if rate == 0 or ch > 2 or bits not in (16, 24): return None
    s = _chunks(data, pos + sz, b"SSND", False)
    if s is None: return None
    nb = bits >> 3
    frames = (s[1] - 8) // (ch * nb) if ch else 0          # unsigned divide in 1.60; sizes < 8 not modelled
    return {"rate": rate, "channels": ch, "nbytes": nb, "le": 1 if kind == 2 else 0, "frames": max(frames, 1),
            "data_pos": s[0] + 8, "byte_rate_zero": False}


def analyze(c, name, data, pool_free_pages=None):
    """Loader status (BAS +0x34) and the source fields for file `name` with bytes `data`."""
    if not name: return {"status": 2}
    ext = name[name.rfind("."):].lower() if "." in name.rsplit("/", 1)[-1] else ""
    if ext == ".wav": h = _wav(data)
    elif ext in (".aif", ".aiff"): h = _aiff(data)
    else: return {"status": 1}
    if h is None: return {"status": 1}
    if h["byte_rate_zero"]: return {"status": 6}
    if not (h["nbytes"] and h["channels"] and h["frames"] > 0) or h["rate"] != c["rate"]:
        return dict(h, status=1)
    if h["frames"] > c["max_frames"]:
        if c["refuse"]: return dict(h, status=9)
        h["frames"] = c["max_frames"]
    nbytes = h["channels"] * h["nbytes"] * h["frames"]
    pages = (nbytes + c["page"] - 1) // c["page"]
    free = c["pool_pages"] if pool_free_pages is None else pool_free_pages
    if pages > free: return dict(h, status=3)
    raw = data[h["data_pos"]:h["data_pos"] + nbytes]
    if len(raw) < nbytes: return dict(h, status=5)
    bpf = h["channels"] * h["nbytes"]
    return dict(h, status=0, raw=raw, bytes_per_frame=bpf, chunk_frames=c["chunk_bytes"] // bpf, pages=pages,
                converter=CONVERTERS[(h["le"], h["nbytes"], h["channels"])])


def read(c, src, start, n):
    """float32 bits of n stereo frames from frame `start` (zeros outside [0, frames))."""
    out = []
    bpf = src["bytes_per_frame"]
    for j in range(start, start + n):
        if 0 <= j < src["frames"]:
            out += convert(c, src["raw"][j * bpf:(j + 1) * bpf], src["le"], src["nbytes"], src["channels"])
        else:
            out += [0, 0]
    return out
