#!/usr/bin/env python3
"""autoexec_slot.py -- reusable USB-autoexec feature-slot builder (H10, firmware 1.60).

Public copy (2026-12-12) of the research builder (private feature-building workspace "HF", experiments H10/H21/H24),
published unchanged apart from this note. It is stdlib-only and needs no firmware. In the research, the
encrypted autoexec.bin was made in emulation by the device's own mkfs.vfat + losetup (the "runner" named below,
not published). For a host-side route that needs no emulator, use make_autoexec.py in this folder, which reuses
this module's validation, bounds and dispatcher. The stick-side log/marker names (HF2_SLOT.log,
HF2_SLOT_MARKER.txt) and the RAM dir /tmp/hf2 are the research names, kept because they are what was tested.

stdlib only; run with `python3 -I`.  SCOPE: this is the HOST-SIDE builder.  It validates an owner
feature directory and assembles the PLAINTEXT payload (a standard dispatcher `autoexec.sh` generalised
from the Henry-Ford splash route U-F85/F91-F94/F99, plus the feature's files) into a deterministic
`payload.tar` and a manifest.  The encrypted, device-mountable `autoexec.bin` is produced by the
DEVICE's own cryptoloop `losetup -e aes -N -p 0` (raw 90-byte key, U-F93) under the device 1.60
kernel in the emulated runner (`h10_slot.py`); this builder never implements the cipher itself.

Division of labour (so the crypto stays device-faithful, U-F91/F93):
  * builder (here, host):   feature-dir validation + dispatcher + deterministic payload.tar + manifest
  * runner  (h10_slot.py):  in-guest `losetup -e aes` encrypt of payload.tar's content -> autoexec.bin,
                            then the BYTE-UNMODIFIED stock `decrypt_autoexec.sh` mounts & runs it as root.

Feature contract (see docs/autoexec-slot.md):
  A feature directory has an executable entry `feature.sh` (+ optional extra files, all <= the bound).
  The dispatcher: (1) copies the whole payload to RAM (/tmp/hf2) BEFORE the stock script unmounts
  /mnt/iso; (2) writes a bounded log + a proof marker carrying this build's NONCE (and uid/uname) to
  the stick ($1); (3) detaches the feature (DOUBLE-FORK, backgrounded -- NO setsid: the outer subshell
  backgrounds the inner and exits, reparenting the feature to init) so it returns to decrypt_autoexec.sh
  quickly, recording the feature's exit status; (4) is a no-op otherwise.  Payload absent -> the stock
  script never calls a dispatcher, so nothing runs (reversible).

Usage:
  python3 -I autoexec_slot.py build --feature <dir> --out <dir> [--nonce HEX12] [--dispatcher MODE]
  python3 -I autoexec_slot.py selftest
MODE in {standard, plant_nocopy, plant_fg}; the plants exist only so the runner can prove the
copy-to-RAM (C4c) and the detach (C5) are load-bearing -- an owner build always uses `standard`.
"""
import argparse, hashlib, io, json, os, sys, tarfile
from pathlib import Path

# --- PAYLOAD_MAX: bound on total plaintext feature-file bytes (dispatcher excluded) ---------------
# Derived from F38 (static): the slot dispatcher copies the whole payload into the device RAM disk,
# which is ONE 10,240 KiB tmpfs shared by /tmp + /etc + /var (rootfs4 rc.conf TMPFS_SIZE="10240k").
# Stock /etc already occupies ~664 KiB, and /var/log (syslog) plus the app's own /tmp files grow at
# runtime, so only <= ~9,576 KiB is free at boot and less at runtime.  We reserve the majority of that
# for the system and cap the feature payload at 4 MiB:
#     9,576 KiB free - 4,096 KiB payload = 5,480 KiB headroom for /etc + /var/log + app /tmp.
# 4 MiB is the ceiling the H21 plan allows without a device-representative runtime free-space
# measurement (the emulated initramfs /tmp is NOT the device's 10,240 KiB tmpfs, so the emulator does
# not prove device RAM headroom -- see docs/autoexec-slot.md "Bounds").
PAYLOAD_MAX = 4 * 1024 * 1024           # 4,194,304 B == 4096 KiB (byte ceiling, kept as a 2nd check)
DISPATCHER_NAME = 'autoexec.sh'
FEATURE_ENTRY = 'feature.sh'

# --- RAM_MAX_KIB: the BINDING bound -- tmpfs PAGES incl. shmem INDEX pages (H24) -------------------
# H21 round 2 counted data pages only; the H21 critic measured (device kernel 3.0.101, in-guest df) that
# a 17-page file costs 19 pages.  The 1.60 kernel predates the 3.1 shmem rewrite: mm/shmem.c (3.0)
# keeps each file's swap vector as SHMEM_NR_DIRECT = 16 entries inline in the inode (i_direct) and, for
# page index >= 16, an index page i_indirect whose first ENTRIES_PER_PAGE/2 = 512 slots each point to a
# swap-entry page of ENTRIES_PER_PAGE = 1024 entries (32-bit swp_entry_t).  shmem_swp_alloc() charges
# EVERY such index page to the sb's used_blocks (= df Used, = what size= limits), exactly like a data page.
# So a p-page file costs   p + (p > 16 ? 1 + ceil((p - 16) / 1024) : 0)   pages, for p <= 16 + 512*1024
# (the 2nd half of i_indirect -- double-indirect -- starts beyond 2 GiB; never reachable under a 4 MiB
# bound, counted below for completeness but never measured).  Measured to the page in H24 (C1 table:
# 1/16/17/18/1040/1041/1100/2065-page files, 1,000 files, med60, rootfs4 /etc).
#     ram_kib = 4 KiB x ( sum over files [ max(1, ceil(size/4096)) + index_pages ] + #directories )
# where files = dispatcher + every feature file and directories = the RAM root /tmp/hf2 + every distinct
# sub-directory.  Directories and empty files cost 0 tmpfs pages (H21 critic + H24 measured), so the
# 1-page-per-dir and min-1-page-per-file terms are a deliberate over-count (they make "thousands of
# tiny files / deep trees" pay for their inode/dentry slab, which size= does not limit).
#     F38: stock /etc = 166 data pages, no /etc file > 16 pages -> 0 index pages -> 664 KiB (H24 df-
#     measured on a tmpfs cp -a of rootfs4 /etc), so <= ~9,576 KiB is free at boot and
#     9,576 - 4,096 (RAM_MAX_KIB) = 5,480 KiB headroom -- now TRUE for every accepted payload, since the
#     model is >= the measured footprint (and the in-guest build also copies the verified tree into a
#     tmpfs of exactly size=${RAM_MAX_KIB}k and refuses on any error, autoexec_slot_run.py build_bin).
# Examples: the critic's 2,400 one-byte files cost 4 x (2,401 + 1 + 1) = 9,612 KiB -> refused; 1,021
# one-byte files + feature.sh + dispatcher + root = 4,096 KiB fits; med60 (60 x 17-page files) =
# 4 x (60 x 19 + 3) = 4,572 KiB -> refused; one big file fits up to 1,019 pages (1,019 + 2 index + 3).
PAGE = 4096
RAM_MAX_KIB = 4096
SHMEM_NR_DIRECT = 16                    # 3.0 mm/shmem.c, include/linux/shmem_fs.h
ENTRIES_PER_PAGE = PAGE // 4            # swp_entry_t is one 32-bit word on ARM


def _pages(n):
    return max(1, (n + PAGE - 1) // PAGE)


def shmem_index_pages(p):
    """Index pages kernel-3.0 tmpfs charges for a file of p data pages (written densely from 0)."""
    if p <= SHMEM_NR_DIRECT:
        return 0
    q = p - SHMEM_NR_DIRECT
    half = (ENTRIES_PER_PAGE // 2) * ENTRIES_PER_PAGE            # 512 x 1024 pages via single indirect
    if q <= half:
        return 1 + (q + ENTRIES_PER_PAGE - 1) // ENTRIES_PER_PAGE
    q2 = q - half                                                 # double-indirect (unmeasured, > 2 GiB)
    epp2 = ENTRIES_PER_PAGE * ENTRIES_PER_PAGE
    return (1 + ENTRIES_PER_PAGE // 2 + (q2 + epp2 - 1) // epp2
            + (q2 + ENTRIES_PER_PAGE - 1) // ENTRIES_PER_PAGE)


def tmpfs_file_pages(size):
    """EXACT tmpfs pages (data + index) a regular file of `size` bytes costs on the 3.0 kernel (0 if empty)."""
    p = (size + PAGE - 1) // PAGE
    return p + shmem_index_pages(p)


def ram_kib_h21(entries):
    """The H21 round-2 (REFUTED, no index pages) model.  Kept ONLY for the test-only `oldmodel` plant."""
    files = sum(_pages(sz) for _r, sz in entries)
    dirs = len(_dirs_of([r for r, _s in entries]))
    return 4 * (files + dirs)


def _dirs_of(rels):
    """Every distinct parent directory (relative, '' = the RAM root) of the given relative paths."""
    ds = {''}
    for r in rels:
        parts = r.split('/')[:-1]
        for i in range(1, len(parts) + 1):
            ds.add('/'.join(parts[:i]))
    return ds


def ram_kib(entries):
    """tmpfs footprint bound (KiB) of the RAM copy.  entries = [(relpath, size_bytes)] incl. the dispatcher.

    Per file: max(1, data pages) + shmem index pages (H24); + 1 page per directory (over-count)."""
    files = sum(_pages(sz) + shmem_index_pages(_pages(sz)) for _r, sz in entries)
    dirs = len(_dirs_of([r for r, _s in entries]))
    return 4 * (files + dirs)


def max_single_file_pages(fixed_pages):
    """Largest p such that one p-page file + `fixed_pages` other model pages <= RAM_MAX_KIB (at-bound edge)."""
    lim = RAM_MAX_KIB // 4 - fixed_pages
    p = lim
    while p > 0 and p + shmem_index_pages(p) > lim:
        p -= 1
    return p


def image_kib(entries):
    """Device vfat image size (KiB) for an autoexec.bin holding `entries` = [(relpath, size)].

    H21 round 2 (critic C1): the round-1 1.2 x tar + 128 KiB heuristic did not bound vfat usage (the
    critic's 200 files x 47-level dirs needed ~9,400 directory clusters in a 512 KiB image).  Now the
    data region is counted per object at a 4 KiB worst-case cluster (busybox mkdosfs clusters are
    <= 4 KiB at these sizes, so this over-counts): each file ceil(size/4096) clusters; each directory
    (root + every sub-dir) ceil(32 B x (2 dot entries + sum over children of 1 SFN + ceil(len/13)
    LFN slots) / 4096) clusters.  Then + data/32 for two FAT32 copies (4 B per cluster, 2x margin)
    + 128 KiB fixed (reserved sectors, boot/backup boot, FSInfo), rounded up to 32 KiB, floor 512.
    The in-guest build ALSO fails closed on any tar error and on any per-file md5 mismatch, so a
    size estimate that is ever too small surfaces as a refusal, never as a silent truncation.
    """
    data = sum(_pages(sz) for _r, sz in entries) * PAGE
    children = {}
    for r, _s in entries:
        parts = r.split('/')
        for i in range(len(parts)):
            parent = '/'.join(parts[:i]); name = parts[i]
            children.setdefault(parent, set()).add(name)
    for d in _dirs_of([r for r, _s in entries]):
        slots = 2 + sum(1 + (len(n) + 12) // 13 for n in children.get(d, ()))
        data += _pages(32 * slots) * PAGE
    need = data + data // 32 + 128 * 1024
    kib = (need + 1023) // 1024
    kib = ((kib + 31) // 32) * 32
    return max(512, kib)


_VFAT_BAD = set('<>:"\\|?*') | {chr(c) for c in range(32)}

# ---- dispatcher templates (the generalised slot; __NONCE__ filled at build) -----------------------
# standard: copy-to-RAM, marker, detach.  The two plants deliberately break one property each.
_DISP_HEAD = r'''#!/bin/sh
# H10 USB-autoexec feature-slot dispatcher (generalised from U-F99).  $1 = stick mountpoint.
STICK="$1"
ISO=`pwd`
RAM=__RAM__
NONCE="__NONCE__"
LOG="$STICK/HF2_SLOT.log"
MARK="$STICK/HF2_SLOT_MARKER.txt"
: > "$LOG" 2>/dev/null
read U0 _ < /proc/uptime 2>/dev/null
echo "dispatch_start nonce=$NONCE iso=$ISO up=$U0" >> "$LOG"
'''

_DISP_COPY = r'''# (1) copy payload to RAM BEFORE the stock script unmounts /mnt/iso
rm -rf "$RAM" 2>/dev/null; mkdir -p "$RAM"
cp -a "$ISO"/. "$RAM"/ 2>>"$LOG"
sync
RUNDIR="$RAM"
'''

_DISP_NOCOPY = r'''# (plant_nocopy) deliberately SKIP the copy-to-RAM: run from the soon-unmounted /mnt/iso
RUNDIR="$ISO"
echo "plant_nocopy: no RAM copy" >> "$LOG"
'''

_DISP_MARK = r'''# (2) proof marker: the dispatcher ran, as root, from this build
{
  echo "HF2-SLOT-MARKER"
  echo "nonce=$NONCE"
  echo "uid=`id -u 2>/dev/null`"
  echo "id=`id 2>/dev/null`"
  echo "uname=`uname -a 2>/dev/null`"
} > "$MARK" 2>>"$LOG"
sync
'''

_DISP_DETACH = r'''# (3) detach + run the feature, record its exit; return to decrypt_autoexec.sh fast.
# double-fork (outer subshell backgrounds the inner and exits) reparents the feature to init
# without needing setsid; udevd cannot kill it (U-F94).
if [ -x "$RUNDIR/feature.sh" ]; then
  ( ( cd "$RUNDIR"; ./feature.sh "$STICK" >> "$LOG" 2>&1; echo "feature_exit=$?" >> "$LOG"; sync ) & ) </dev/null >/dev/null 2>&1
  read U1 _ < /proc/uptime 2>/dev/null
  echo "detached up=$U1" >> "$LOG"
else
  echo "no_feature_entry" >> "$LOG"
fi
'''

_DISP_FOREGROUND = r'''# (plant_fg) deliberately run the feature in the FOREGROUND (no detach): blocks the stock script
if [ -x "$RUNDIR/feature.sh" ]; then
  ( cd "$RUNDIR"; ./feature.sh "$STICK" >> "$LOG" 2>&1; echo "feature_exit=$?" >> "$LOG" )
  read U1 _ < /proc/uptime 2>/dev/null
  echo "foreground_done up=$U1" >> "$LOG"
else
  echo "no_feature_entry" >> "$LOG"
fi
'''

_DISP_TAIL = r'''sync
exit 0
'''


def dispatcher_text(nonce, mode='standard', ram='/tmp/hf2'):
    if mode == 'standard':
        body = _DISP_HEAD + _DISP_COPY + _DISP_MARK + _DISP_DETACH + _DISP_TAIL
    elif mode == 'plant_nocopy':
        body = _DISP_HEAD + _DISP_NOCOPY + _DISP_MARK + _DISP_DETACH + _DISP_TAIL
    elif mode == 'plant_fg':
        body = _DISP_HEAD + _DISP_COPY + _DISP_MARK + _DISP_FOREGROUND + _DISP_TAIL
    else:
        raise ValueError('bad dispatcher mode: %s' % mode)
    return body.replace('__NONCE__', nonce).replace('__RAM__', ram)


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _validate_feature(feature: Path):
    """Return (sorted list of (relname, mode, bytes)) or raise ValueError on any contract breach."""
    if not feature.is_dir():
        raise ValueError('feature dir not found: %s' % feature)
    entry = feature / FEATURE_ENTRY
    if not entry.is_file():
        raise ValueError('feature dir has no %s' % FEATURE_ENTRY)
    if not os.access(entry, os.X_OK):
        raise ValueError('%s is not executable (chmod +x it)' % FEATURE_ENTRY)
    members = []
    total = 0
    seen_lower = set()
    for p in sorted(feature.rglob('*')):
        rel = p.relative_to(feature).as_posix()
        if p.is_symlink():
            raise ValueError('symlinks not allowed in feature dir: %s' % rel)
        if p.is_dir():
            continue
        if not p.is_file():
            raise ValueError('only regular files allowed: %s' % rel)
        bad = [c for c in rel if c in _VFAT_BAD]
        if bad or any(part.endswith(('.', ' ')) for part in rel.split('/')):
            raise ValueError('name not storable on vfat: %r' % rel)
        low = rel.lower()
        if low in seen_lower or low == DISPATCHER_NAME:
            raise ValueError('name collides (vfat is case-insensitive / reserved): %r' % rel)
        seen_lower.add(low)
        data = p.read_bytes()
        total += len(data)
        mode = 0o755 if (os.access(p, os.X_OK) or rel == FEATURE_ENTRY) else 0o644
        members.append((rel, mode, data))
    if total > PAYLOAD_MAX:
        raise ValueError('payload %d B exceeds bound %d B' % (total, PAYLOAD_MAX))
    # the dispatcher is ~2 KiB (1 page) in every mode; count it as one page here and exactly at build
    rk = ram_kib([(DISPATCHER_NAME, 1)] + [(r, len(d)) for r, _m, d in members])
    if rk > RAM_MAX_KIB:
        raise ValueError('RAM (tmpfs) footprint %d KiB exceeds bound %d KiB (%d files; 4 KiB/data page + shmem index pages per file, 4 KiB/dir)'
                         % (rk, RAM_MAX_KIB, len(members) + 1))
    return members, total


def _tarinfo(name, mode, size):
    ti = tarfile.TarInfo(name)
    ti.mode = mode
    ti.size = size
    ti.mtime = 0            # deterministic
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = ''
    ti.type = tarfile.REGTYPE
    return ti


def build_payload(feature: Path, nonce: str, mode='standard', ram='/tmp/hf2'):
    """Deterministic plaintext payload.tar bytes + manifest dict.  Raises ValueError on contract breach."""
    members, total = _validate_feature(feature)
    disp = dispatcher_text(nonce, mode, ram).encode()
    # assemble a deterministic tar: dispatcher first (autoexec.sh, 0755), then feature files sorted.
    buf = io.BytesIO()
    # GNU_FORMAT + fixed fields => byte-deterministic
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.GNU_FORMAT) as tf:
        ti = _tarinfo(DISPATCHER_NAME, 0o755, len(disp))
        tf.addfile(ti, io.BytesIO(disp))
        for rel, m, data in members:
            ti = _tarinfo(rel, m, len(data))
            tf.addfile(ti, io.BytesIO(data))
    payload = buf.getvalue()
    entries = [(DISPATCHER_NAME, len(disp))] + [(rel, len(data)) for rel, _m, data in members]
    if ram_kib(entries) > RAM_MAX_KIB:
        raise ValueError('RAM (tmpfs) footprint %d KiB exceeds bound %d KiB' % (ram_kib(entries), RAM_MAX_KIB))
    manifest = {
        'tool': 'autoexec_slot.py',
        'nonce': nonce,
        'dispatcher_mode': mode,
        'dispatcher_ram': ram,
        'dispatcher_sha256': sha_bytes(disp),
        'dispatcher_bytes': len(disp),
        'feature_entry': FEATURE_ENTRY,
        'feature_file_shas': {rel: sha_bytes(data) for rel, _m, data in members},
        'feature_file_modes': {rel: oct(m) for rel, m, _d in members},
        'feature_payload_bytes': total,
        'payload_bound_bytes': PAYLOAD_MAX,
        # the deterministic PLAINTEXT payload.tar the device encrypts.  The ciphertext autoexec.bin's
        # sha is NOT here -- it is produced in-guest and recorded by the runner's generated manifest
        # (image_sha256 there == sha of the exfiltrated autoexec.bin).  Named distinctly so the two
        # cannot be confused (H10 C1 defect: a hand-written manifest reused the plaintext sha).
        'plaintext_payload_sha256': sha_bytes(payload),
        'plaintext_payload_bytes': len(payload),
        'ram_footprint_kib': ram_kib(entries),       # tmpfs data+index pages (+1/dir) the RAM copy costs (binding bound)
        'ram_bound_kib': RAM_MAX_KIB,
        'image_kib': image_kib(entries),             # vfat image size the runner builds for this payload
        # md5 of EVERY file in the payload (dispatcher + feature files) -- the in-guest build re-attaches
        # the encrypted image and checks each extracted file against this list (fails closed).
        'file_md5s': dict([(DISPATCHER_NAME, hashlib.md5(disp).hexdigest())] +
                          [(rel, hashlib.md5(data).hexdigest()) for rel, _m, data in members]),
    }
    return payload, manifest


def md5_list_text(manifest):
    """'<md5> <relpath>' lines (single space; path is the rest of the line) for the in-guest check."""
    return ''.join('%s %s\n' % (m, r) for r, m in sorted(manifest['file_md5s'].items()))


def cmd_build(a):
    feature = Path(a.feature).resolve()
    out = Path(a.out).resolve()
    nonce = a.nonce if a.nonce else os.urandom(6).hex()
    if len(nonce) < 6 or any(c not in '0123456789abcdef' for c in nonce.lower()):
        print('REFUSE: nonce must be hex (>=6 chars)', file=sys.stderr); sys.exit(2)
    try:
        payload, manifest = build_payload(feature, nonce, a.dispatcher, a.ram)
    except ValueError as e:
        print('REFUSE: %s' % e, file=sys.stderr)
        sys.exit(3)                              # nothing written
    out.mkdir(parents=True, exist_ok=True)
    (out / 'payload.tar').write_bytes(payload)
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True))
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


def _blob(nbytes, salt):
    out = bytearray(); c = (('HF2-EDGE-%s-' % salt).encode() * 256)
    while len(out) < nbytes:
        out += c
    return bytes(out[:nbytes])


EDGE_FEATURE_SH = '#!/bin/sh\nN=`find . -type f | wc -l`\necho "HF2-EDGE files=$((N))" > "$1/HF2_FEATURE.proof"\nsync\nexit 0\n'


def edge_feature(d: Path, kind, plus1=False, feature_sh=EDGE_FEATURE_SH):
    """Write an at-bound (or +1) test feature dir.  Fixed overhead in the model: RAM root + dispatcher +
    feature.sh = 3 pages.  Kinds (H24):
      manyfit  1,021 one-byte files                      -> 4,096 KiB   (+1: a 1,022nd file)
      bigfit   one file of max_single_file_pages(3) = 1,019 pages (+2 index) -> 4,096 KiB (+1: +1 byte)
      medfit   53 x 17-page files (19 pages each) + one 14-page filler -> 4,096 KiB (+1: 1st 17-page file +1 B)
      med60    the H21 critic's 60 x 17-page files (H21 model 4,092 KiB; real 4,572)   [refuse]
      big1021  H21's old FIT big.bin, 1,021 pages (H21 model 4,096 KiB; real 4,104)    [refuse]
    """
    d.mkdir(parents=True)
    fe = d / FEATURE_ENTRY; fe.write_text(feature_sh); os.chmod(fe, 0o755)
    one = 1 if plus1 else 0
    if kind == 'manyfit':
        for i in range(1021 + one):
            (d / ('f%04d' % i)).write_bytes(b'x')
    elif kind == 'bigfit':
        (d / 'big.bin').write_bytes(_blob(max_single_file_pages(3) * PAGE + one, 'big'))
    elif kind == 'medfit':
        for i in range(53):
            (d / ('m%02d.bin' % i)).write_bytes(_blob(17 * PAGE + (one if i == 0 else 0), 'm%d' % i))
        (d / 'filler.bin').write_bytes(_blob(14 * PAGE, 'fill'))
    elif kind == 'med60':
        for i in range(60):
            (d / ('m%02d.bin' % i)).write_bytes(_blob(17 * PAGE + one, 'm%d' % i))
    elif kind == 'big1021':
        (d / 'big.bin').write_bytes(_blob(1021 * PAGE + one, 'big'))
    else:
        raise ValueError(kind)
    return d



def cmd_selftest(a):
    """Host-only teeth: determinism + the three refusals.  No device, no network."""
    import tempfile, subprocess
    td = Path(tempfile.mkdtemp(prefix='autoexec_slot_selftest_'))
    ok = True
    # good feature
    good = td / 'good'; good.mkdir()
    fe = good / FEATURE_ENTRY; fe.write_text('#!/bin/sh\necho hi > "$1/x"\n'); os.chmod(fe, 0o755)
    (good / 'data.txt').write_text('payload-data')
    p1, m1 = build_payload(good, 'aabbccddeeff')
    p2, m2 = build_payload(good, 'aabbccddeeff')
    det = (p1 == p2 and m1['plaintext_payload_sha256'] == m2['plaintext_payload_sha256'])
    print('determinism(same nonce) -> same plaintext_payload_sha256: %s' % det); ok &= det
    p3, _ = build_payload(good, '112233445566')
    print('different nonce -> different payload: %s' % (p3 != p1)); ok &= (p3 != p1)
    # refusal 1: no feature.sh
    r1 = td / 'nofe'; r1.mkdir(); (r1 / 'other').write_text('x')
    # refusal 2: non-exec feature.sh
    r2 = td / 'notexec'; r2.mkdir(); (r2 / FEATURE_ENTRY).write_text('#!/bin/sh\n'); os.chmod(r2 / FEATURE_ENTRY, 0o644)
    # refusal 3: payload one byte over the bound (PAYLOAD_MAX + 1)
    r3 = td / 'toobig'; r3.mkdir(); fe3 = r3 / FEATURE_ENTRY; fe3.write_text('#!/bin/sh\n'); os.chmod(fe3, 0o755)
    (r3 / 'big.bin').write_bytes(b'\0' * (PAYLOAD_MAX + 1 - len('#!/bin/sh\n')))
    # refusal 4: a symlink anywhere in the feature dir
    r4 = td / 'symlink'; r4.mkdir(); fe4 = r4 / FEATURE_ENTRY; fe4.write_text('#!/bin/sh\n'); os.chmod(fe4, 0o755)
    os.symlink('/etc/passwd', r4 / 'evil')
    # H21 round 2 (C2): tmpfs PAGE bound.  r5 = the critic's 2,400 one-byte files -> refused;
    # r6 = 1,022 one-byte files (1 page over) -> refused; r7 = a 47-level-deep tree (critic C1 overflow
    # shape, 200 chains) -> refused; r8 = a vfat-invalid name -> refused.
    def tiny(dirp, n):
        dirp.mkdir(); f = dirp / FEATURE_ENTRY; f.write_text('#!/bin/sh\n'); os.chmod(f, 0o755)
        for i in range(n):
            (dirp / ('f%04d' % i)).write_bytes(b'x')
        return dirp
    r5 = tiny(td / 'tiny2400', 2400)
    r6 = tiny(td / 'tiny1022', 1022)
    r7 = td / 'deep200'; r7.mkdir(); f7 = r7 / FEATURE_ENTRY; f7.write_text('#!/bin/sh\n'); os.chmod(f7, 0o755)
    for i in range(200):
        dd = r7.joinpath('z%03d' % i, *(['a'] * 46)); dd.mkdir(parents=True); (dd / 'x').write_bytes(b'x')
    r8 = td / 'badname'; r8.mkdir(); f8 = r8 / FEATURE_ENTRY; f8.write_text('#!/bin/sh\n'); os.chmod(f8, 0o755)
    (r8 / 'a:b').write_text('x')
    # H24: must-PASS edges at EXACTLY RAM_MAX_KIB under the index-page model, and the same shape + 1
    # byte / + 1 file refused.  The same generator (edge_feature) feeds the runner's FIT case and the H24
    # in-guest edge builds, so host and guest test identical shapes.
    for kind in ('manyfit', 'bigfit', 'medfit'):
        a = edge_feature(td / ('edge_' + kind), kind)
        _p, ma = build_payload(a, 'aabbccddeeff')
        ok_a = (ma['ram_footprint_kib'] == RAM_MAX_KIB)
        print('accept %-8s at bound ram_kib=%d bytes=%d image_kib=%d -> %s'
              % (kind, ma['ram_footprint_kib'], ma['feature_payload_bytes'], ma['image_kib'],
                 'OK' if ok_a else 'BAD')); ok &= ok_a
        a1 = edge_feature(td / ('edge_' + kind + '_plus1'), kind, plus1=True)
        ents = [(DISPATCHER_NAME, 1)] + [(pp.relative_to(a1).as_posix(), pp.stat().st_size)
                                         for pp in a1.rglob('*') if pp.is_file()]
        rk = ram_kib(ents)
        rc = subprocess.call([sys.executable, '-I', __file__, 'build', '--feature', str(a1),
                              '--out', str(td / ('out_edge_' + kind + '_plus1'))],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wrote = (td / ('out_edge_' + kind + '_plus1')).exists()
        good = (rc == 3 and not wrote and rk > RAM_MAX_KIB)
        print('refuse %-8s+1 ram_kib=%d rc=%d wrote=%s -> %s' % (kind, rk, rc, wrote, 'OK' if good else 'BAD'))
        ok &= good
    # the H21 critic's shapes, accepted by the H21 model, must now be refused
    r10 = edge_feature(td / 'med60', 'med60')
    r11 = edge_feature(td / 'big1021', 'big1021')
    # index-page arithmetic (3.0 mm/shmem.c): no index for <= 16 pages; 1 + ceil((p-16)/1024) above
    arith = [(p, shmem_index_pages(p)) for p in (16, 17, 1040, 1041, 16 + 512 * 1024)]
    ok_ar = (arith == [(16, 0), (17, 2), (1040, 2), (1041, 3), (16 + 512 * 1024, 513)])
    print('index-page arithmetic %s -> %s' % (arith, 'OK' if ok_ar else 'BAD')); ok &= ok_ar
    r9 = edge_feature(td / 'bigfit_h21', 'big1021', plus1=True)       # H21's old bigfit+1 (1 page over H21)
    for tag, d in (('no_feature.sh', r1), ('nonexec_feature.sh', r2),
                   ('over_bound+1', r3), ('symlink', r4), ('tiny2400_pages', r5),
                   ('tiny1022_pages', r6), ('deep200x47', r7), ('vfat_badname', r8),
                   ('h21_bigfit+1_page', r9), ('med60_h21crit', r10), ('big1021_h21fit', r11)):
        od = td / ('out_' + tag)
        rc = subprocess.call([sys.executable, '-I', __file__, 'build', '--feature', str(d), '--out', str(od)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wrote = od.exists() and any(od.iterdir()) if od.exists() else False
        good_refuse = (rc != 0) and (not wrote)
        print('refuse %-18s rc=%d wrote=%s -> %s' % (tag, rc, wrote, 'OK' if good_refuse else 'BAD')); ok &= good_refuse
    print('SELFTEST %s' % ('PASS' if ok else 'FAIL'))
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build'); b.add_argument('--feature', required=True); b.add_argument('--out', required=True)
    b.add_argument('--nonce', default=None); b.add_argument('--dispatcher', default='standard',
                   choices=['standard', 'plant_nocopy', 'plant_fg'])
    b.add_argument('--ram', default='/tmp/hf2')
    sub.add_parser('selftest')
    a = ap.parse_args()
    if a.cmd == 'build':
        cmd_build(a)
    elif a.cmd == 'selftest':
        cmd_selftest(a)


if __name__ == '__main__':
    main()
