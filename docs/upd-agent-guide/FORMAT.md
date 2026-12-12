# Container and package specification

Scope: pinned official SP-16 firmware 1.60. Sources: U-F14–U-F18, U-F24–U-F38,
U-F54–U-F56; HF-F09, HF-F12–HF-F16. Source locators are in [EVIDENCE.md](EVIDENCE.md).

## 1. Identify the inputs before interpreting bytes

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| Official 1.60 source `.UPD` | 99,495,956 | `ff1cc60c4b6e2a3793196486826e78eb223e2f86cd95b5c968f6fca3ade537a4` |
| Decrypted 1.60 ISO | 99,495,936 | `6087b00add12936c4fe3964d62c72e61a3c2475c24b95dd1022fd17f87fac4eb` |
| Stock `images/pdj.tar.gz` | 4,561,658 | `c529afb5699a4d40926996423e12a2d4a618cfde7932c359a1dd29fa8408aee3` |
| Stock application `EP085_Main_R` | 12,000,396 | `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464` |
| Original `check_sig` | 8,905 | `217835e2a5903a9b68905635416c7ea5e234d6550bd7d324350c9513b929ac11` |
| Decrypted ISO volume descriptor, bytes `0x8000`–`0x87ff` (key check) | 2,048 | `be86535f13cfb0fae1212a7763f704fc2146881d3bcad70e6001f3b5bed841eb` |

Where to find the key file: Pioneer's SP-16 GPL source release, `pioneerdj_tsp.tar.gz` →
`initramfs.tar.gz` → `initramfs/usr/local/pdj/aes256.key` ([tools/decode/README.md](../../tools/decode/README.md)).
The same 90-byte file ships on the unit at `/usr/local/pdj/aes256.key` (rootfs3, U-F85). The
research pinned that file by hash privately; this repository publishes **no hash of the key
bytes** ([CONTRIBUTING.md](../../CONTRIBUTING.md)). The public tools check the key file by known
plaintext instead: it must decrypt the official package's volume descriptor to the bytes pinned
in the table. Do not publish the key's contents or put them in a prompt. The builder (`tools/upd/build_candidate.py`) checks four inputs: source package, key file, ISO and
stock application archive; `tools/upd/prepare_base.py` derives the last two from the first two. The envelope checker additionally pins the stock rootfs archives it models.

Verify source input hashes before and after a validation cycle. Never edit the source tree; make
copies under the authorized experiment or build directory. Hashes identify artifacts; they do not
confer authenticity on a modified artifact.

## 2. Outer container

The `.UPD` consists of an encrypted ISO body followed by a **20-byte trailer**. The trailer is not
encrypted. Let `T = total_file_length - 20`.

| Region | Length | Interpretation | Original checker behavior |
|---|---:|---|---|
| `[0, T)` | multiple of 512 for a correctly built body | Sector-encrypted ISO | CRC covers all these bytes |
| `[T, T+11)` | 11 | ASCII tag `LIVESAMPLER` | Compares only the first four characters, `LIVE` |
| `[T+11, T+16)` | 5 | Version text, NUL-padded | Printed; not used as a version acceptance gate |
| `[T+16, T+20)` | 4 | Little-endian unsigned CRC32 of `[0, T)` | Must equal computed ciphertext CRC |

Use the full canonical tag and a printable ASCII version of at most five bytes. The later builder
defaults to `1.60`. Keeping that value is the conservative baseline; release branding belongs in
the external manifest unless a separate version-display change is designed and tested. Changing
the trailer to “2.0” does not change the app or its installed version metadata.

CRC32 is the standard reflected CRC with polynomial `0xEDB88320`, initial/final XOR
`0xFFFFFFFF`, equivalent to `zlib.crc32(ciphertext) & 0xffffffff`. It excludes the entire trailer,
including its version field. Compute it **after encryption** and after all body changes.

The original checker accepts a self-consistent body even if the body will not decrypt to an ISO.
Therefore marker/CRC acceptance and decrypt/ISO validation must be separate recorded checks.

## 3. Encryption

The independently implemented encryptor reproduces the official ciphertext exactly (U-F55;
HF-F14). Its algorithm is:

- AES-256-CBC over each **512-byte sector independently**.
- Zero-based sector number `i` has IV `LE32(i)` followed by twelve zero bytes.
- Restart CBC for each sector; do not run a single CBC chain over the whole ISO.
- Encrypt all sector bytes without adding PKCS#7 padding. The plaintext ISO length is already a
  multiple of 512; ISO logical blocks are 2048 bytes.
- Reproduce the shipped loop-device key-input handling: take the raw key-file bytes before the
  first LF or NUL, take at most 31 of those bytes, then zero-pad to 32 bytes. Do not hex-decode,
  hash, trim arbitrary whitespace, substitute a passphrase KDF or treat the entire key file as
  a 32-byte binary key.

These are algorithm descriptions, not key material. The key is supplied privately by the owner.
There is no RSA/ECDSA signing step, signing certificate, HMAC or signing-server dependency in the
studied acceptance path. The executable name `check_sig` should not be read as evidence of a
cryptographic signature.

Before modifying anything, demonstrate the stock decode/re-encode identity on the actual inputs.
A correct CRC on ciphertext encrypted with the wrong key still passes the first checker.

## 4. ISO mastering and metadata

The working builder opens the pinned stock ISO, removes explicitly omitted records, replaces the
application archive, and writes a new ISO. It preserves parsed metadata rather than extracting a
tree to the host and making a fresh ISO with host defaults.

| Property | Stock value / tested builder practice |
|---|---|
| Filesystem | ISO 9660, logical block size 2048; no UDF or El Torito |
| System / volume identifiers | `LINUX` / `UsbAuto` |
| Names | Stock relaxed lowercase ISO names; preserve Rock Ridge and Joliet names |
| Extensions | Rock Ridge 1.09 and Joliet supplementary volume descriptor |
| Permissions/owners | Preserve Rock Ridge mode, uid, gid, links and symlink metadata |
| Installer | `/update` retains its executable stock mode `100555` |
| Directory/file timestamps | Preserve stock ISO/Joliet/Rock Ridge values; freeze mastering time |
| Replaced archive record | Preserve its stock names, mode and timestamp metadata |

These metadata rules are the **tested reproducibility baseline**. The study did not establish
that every volume identifier or timestamp is a necessary device acceptance condition. Avoid
turning fidelity choices into invented firmware requirements.

The builder temporarily permits level-4 name validation in `pycdlib` for adding the lowercase
archive name, then restores the previous level. It restores stock volume-descriptor modification
dates after writing. Recreating the image with a generic ZIP/ISO GUI or host `tar` can alter
executable bits, uid/gid, archive headers and name extensions; such an image has not followed the
validated construction path.

## 5. Conservative package layout

The original ISO has **113 non-root Rock Ridge entries**. The tested layout retains 103: **102
copied** plus **one replaceable payload**; it omits ten files. Counts include directories and
are not the number of top-level files. Every source entry must have an explicit disposition;
unexpected or missing entries abort the build.

| ISO path or group | Disposition | Reason |
|---|---|---|
| `/update` | Copy unchanged | Runs as installer from the mounted ISO |
| `/pre_update.sh` | Copy unchanged | Runs before installer decision inputs are read |
| `/mot2bin`, `/UPDATEAGAIN.rgb565`, `/.log` | Copy unchanged | Preserve supporting stock records; no panel image is supplied |
| `/gui/**`, `/lib/**`, `/usr/**` | Copy unchanged | Installer graphics and runtime dependencies |
| `/images` directory | Preserve | Each contained file has its own disposition |
| `/images/pdj.tar.gz` | Replace | Intended application/startup feature payload |
| `/images/uImage` | Copy unchanged | Stock kernel written to inactive bank before the bank flip |
| `/images/fw_env.txt` | Copy unchanged | Final environment uses its partition/load-address values |
| `/images/release.txt` | Copy unchanged | Required for the successful final environment path |
| `/images/system.rev`, `app.rev`, `subucom1.rev`, `subucom2.rev`, `subucom.rev` | Copy unchanged | Preserve revision records; last is recorded as inert in the installer |
| `/images/u-boot.bin.nand` | Omit | Avoid bootloader erase/write |
| `/images/PANELCOM1.mot`, `/images/PANELCOM2.mot` | Omit | Avoid panel firmware erase/program operations |
| `/images/rootfs1.tar.gz` through `rootfs4.tar.gz` | Omit all four | Keep the rootfs region; partial replacement is hazardous |
| `/images/bin.sfs`, `/images/lib.sfs`, `/images/share.sfs` | Omit all three | Avoid the misc/UBIFS update path |

“Omit” means absence from the ISO, not a zero-length placeholder. Missing images are skipped by
the installer before their erase/write operation. This is a conservative change envelope, not
the minimum set of files that `check_sig` alone accepts.

### Why keep a kernel in an application-only feature package?

The successful USB finalization flips `kernel_bank` without checking whether the kernel
downloader wrote anything (U-F24/U-F35). Omitting `uImage` could select an unwritten/stale bank.
The envelope therefore supplies the **byte-stock kernel**, not a patched kernel. Stock kernel
size is 4,732,596 bytes, within the U-Boot **5 MiB / 5,242,880-byte** read length (U-F27).

### What the envelope still permits

It still performs the inactive-kernel update, application update and environment finalization.
Panel mode-query/reset commands still occur even though panel flash programming is absent.
The environment can independently trigger user-data-region formatting. Consequently “no
bootloader/panel flash writes” is supported; “no other state changes,” “no panel interaction,”
“data preservation guaranteed” and “cannot brick” are not.

See [VALIDATION.md](VALIDATION.md) for the write map and modelled conditions.
