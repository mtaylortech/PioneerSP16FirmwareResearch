# tools/upd/autoexec — run your own code on a running SP-16 without flashing

The stock firmware runs `autoexec.bin` from a FAT USB stick when the stick is
**hot-plugged into a running unit**. No flash is written. These tools build that
file on a host computer. The page explaining what is known, what was tested and
what is not is [docs/upd-agent-guide/AUTOEXEC.md](../../../docs/upd-agent-guide/AUTOEXEC.md).

| File | What it does | Needs |
|---|---|---|
| `autoexec_slot.py` | The research's slot builder (HF H10/H21/H24), published unchanged apart from a note: checks a feature folder, generates the standard `autoexec.sh` dispatcher, enforces the 4,096 KiB RAM bound, sizes the FAT image | stdlib |
| `make_autoexec.py` | New host route: dispatcher + your files → FAT32 image → encrypted `autoexec.bin` → verified. `inspect` decrypts an existing `autoexec.bin` in memory and lists its files | `cryptography`, `mkfs.fat` + `fsck.fat` (dosfstools), `mcopy` + `mmd` (mtools); `$SP16_BASE` prepared |

## Quick use

```sh
pip install cryptography                 # plus: apt install dosfstools mtools  /  brew install dosfstools mtools
export SP16_BASE=/path/to/your/private/sp16-base     # made with ../prepare_base.py
python3 -I tools/upd/autoexec/make_autoexec.py selftest   # no firmware needed

mkdir -p myfeature && cat > myfeature/feature.sh <<'EOF'
#!/bin/sh
# $1 = the stick's mount point. Runs as root, detached, from a RAM copy (/tmp/hf2).
{ echo "hello from feature"; uname -a; date; } > "$1/FEATURE_RAN.txt"
sync
EOF
chmod +x myfeature/feature.sh
python3 -I tools/upd/autoexec/make_autoexec.py build --feature myfeature --out build-ae1
python3 -I tools/upd/autoexec/make_autoexec.py inspect build-ae1/autoexec.bin
```

Copy **only** `autoexec.bin` to the root of a FAT/FAT32 stick. With the unit
switched on and showing its normal screen, plug the stick in. Afterwards, look
on the stick for `HF2_SLOT_MARKER.txt` and `HF2_SLOT.log`, written by the
dispatcher, and whatever your feature writes. Then remove the stick and
power-cycle the unit.

## What has been checked, and what has not

| Claim | Status |
|---|---|
| The encryption `make_autoexec.py` uses equals the device's `losetup -e aes -N -p 0` with the shipped key file | **Shown 2026-12-12.** The two research `autoexec.bin` files that the device's own `losetup` made in emulation (`1f3783b7…`, 524,288 B; `73a14f6e…`, 2,097,152 B) decrypt with `upd_crypto` to FAT32 images, and re-encrypting those images gives back byte-identical files |
| The dispatcher is the one the research tested | `autoexec_slot.py` with nonce `878d63813de9` produces the H21 dispatcher exactly (1,274 B, SHA-256 `2e1b0b90…67fc`) |
| A device-made `autoexec.bin` with this dispatcher works | In emulation, all 10 scored cases passed with the device 1.60 kernel and the unmodified stock script (HF-F39–F43, `SLOT-GATE-C: PASS`). On hardware, see the next rows |
| A **host-made** `autoexec.bin` with this dispatcher works **on a 1.60 unit** | **Shown 2026-12-15** on one physical 1.60 unit: five runs of `make_autoexec.py` builds (the [netdbg](../../netdbg/README.md) feature) each wrote the marker with the build's nonce and `uid=0`, and the feature gave a root SSH login ([NETDBG.md](../../../docs/upd-agent-guide/NETDBG.md)) |
| A Henry Ford splash `autoexec.bin` (different payload) ran on a real unit | Owner-observed on a **firmware 1.5** unit, hot-plug, nothing flashed (U-F100) |
| A **host-made** image (dosfstools + mtools) mounts on the unit | **Yes**: in the emulator (1.60 kernel, unmodified stock script) and on one physical 1.60 unit, 2026-12-15. The FAT layout still differs from busybox mkdosfs in details (reserved sectors 32 instead of 6, volume id); the kernel's vfat driver accepted it |
| `make_autoexec.py` itself | Self-test passed; build checked with a test key in the cloud workspace (FAT32, `fsck.fat` clean, every file reads back, deterministic, wrong key → no FAT). The real-key path uses the same `upd_crypto.load_key()` as `prepare_base.py` |

The research built its images in emulation with the device's own tools so
that the filesystem would be "device-faithful by construction". Host-built
files have since worked on a 1.60 unit; if yours does nothing, check the stick
format (FAT32), the key file, and that you hot-plugged into a running unit.
`inspect` at least confirms the file decrypts and contains `autoexec.sh`.
