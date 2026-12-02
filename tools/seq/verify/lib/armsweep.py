"""Word-by-word ARM linear sweep of target/EP085_Main_R_fw160 .text (own code, cycle 008 / H008).

capstone's Cs.disasm() stops at the first undecodable word, so a range scan with it silently ends early wherever data sits in
.text. This sweep decodes every aligned word independently (undecodable words are skipped and counted) and returns
(address, mnemonic, op_str) tuples. Results are cached (pickle keyed by the target SHA-256) in the caller-chosen cache dir.
Deterministic; reads the target read-only."""
import os, pickle, struct
import capstone

_MEM = {}


def sweep(im, cache_dir, lo=None, hi=None):
    lo = lo or im.sec[".text"][0]
    hi = hi or im.sec[".text"][1]
    key = (lo, hi)
    if key in _MEM:
        return _MEM[key]
    path = os.path.join(cache_dir, "armsweep_%s_%x_%x.pkl" % (im.__class__.__module__ + "_" + _sha(im)[:16], lo, hi))
    if os.path.exists(path):
        with open(path, "rb") as f:
            res = pickle.load(f)
        _MEM[key] = res
        return res
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
    o = im.off(lo)
    out = []
    bad = 0
    for k in range((hi - lo) // 4):
        a = lo + 4 * k
        d = im.data[o + 4 * k:o + 4 * k + 4]
        ins = next(md.disasm_lite(d, a), None)
        if ins is None:
            bad += 1
            continue
        out.append((a, ins[2], ins[3]))
    res = {"ins": out, "undecodable": bad}
    os.makedirs(cache_dir, exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump(res, f)
    _MEM[key] = res
    return res


def _sha(im):
    import hashlib
    return hashlib.sha256(im.data[:1 << 20]).hexdigest()
