# Application payload rules and boot limits

Sources: U-F78–U-F84, U-F87; HF-F15, HF-F17–HF-F27; current
`pdj_strict.py` and `payload_envelope.py`. The source map is in [EVIDENCE.md](EVIDENCE.md).

## Two independent limits

The normal 1.60 NAND boot sets `rapid_boot=on` unconditionally. Its kernel initramfs reads
exactly **4,561,658 bytes** from the application partition and extracts five archives concurrently
into a **128 MiB tmpfs**. Extraction errors are not reliably propagated or checked.

| Limit | Required condition | Basis |
|---|---|---|
| Compressed application archive | `len(pdj.tar.gz) <= 4_561_658` bytes | Fixed kernel-initramfs read length, confirmed static-source |
| Peak tmpfs allocation | Modelled peak `<= 129_024` KiB | Builder policy: 131,072 KiB filesystem capacity minus 2,048 KiB margin |
| Archive interpretation | Pass the strict parser on the exact archive going into the ISO | Conservative builder policy grounded in device BusyBox differential tests |

The application partition is 20 MiB, but that does **not** allow a 20 MiB boot archive. A larger
archive can write and verify successfully, then be truncated at boot. Very compressible added
data can fit the compressed bound yet overflow tmpfs. Check both limits on every candidate.

The read-length constant lives inside the kernel's built-in initramfs, not in the application
archive. Raising the limit requires a separate kernel change, outside the tested envelope.

### Compression headroom

| Rebuild mode, stock content | Compressed bytes | Remaining fixed-read headroom |
|---|---:|---:|
| Stock / recorded GNU gzip reproduction | 4,561,658 | 0 |
| Recorded deterministic zlib rebuild | 4,558,783 | 2,875 |
| Recorded NORMALIZE v1.1 application payload | 4,559,142 | 2,516 |

The zlib baseline is content-equivalent to stock; its deflate stream differs. The 2,875-byte
headroom is a **recorded compressed result**, not a maximum source-code size or guaranteed
capacity on every zlib version. Measure the final archive, not the size of added text or machine
code. Record Python, zlib and compressor versions. GNU reproduction used the recorded GNU gzip
1.14 `-6 -n` path with stock header reconstruction; another gzip version is not pinned by that result.

## Tar/gzip compatibility contract

The device extracts with **BusyBox 1.20.2**, not Python `tarfile`. The strict parser deliberately
accepts less than all archives BusyBox can consume. These restrictions provide a reproducible,
testable subset, not a claim that the hardware rejects every other form.

| Area | Accepted subset / requirement |
|---|---|
| Gzip stream | One deflate gzip member, valid CRC/ISIZE, no reserved flag bits, no trailing bytes or concatenated member |
| Tar block size | Whole stream is a multiple of 512 bytes |
| Header family | GNU/POSIX ustar accepted by the implementation; plain-octal numeric fields |
| Extended header space | Bytes 345–511 zero; no prefix-based long names, sparse metadata or extended time fields there |
| Header checksum | Correct unsigned sum; at most seven octal digits after optional leading spaces, terminated by NUL/space within the eight-byte field |
| Types | Regular file `0`, directory `5`, symlink `2` only |
| Names | Canonical relative paths under `pdj/`; printable allowed ASCII names matching the parser's regex, NUL within the 100-byte name field; at most 99 bytes |
| Order | Each directory parent must be explicitly declared before its descendants |
| Root entry | First member of a non-empty accepted tree is `pdj/`, directory mode `0755`, uid/gid `0/0` |
| Duplicates | No duplicate declared paths |
| Directories | Name ends `/`, size zero, empty link field, mode exactly `0755` |
| Regular files | Name does not end `/`; empty link field; mode at most `0777`, without group/other write bits |
| Symlinks | Size zero; mode `0777`; relative printable target 1–99 bytes; containment rules below |
| Ownership | uid/gid both zero, uname/gname `root` or empty |
| Special modes | No setuid, setgid or sticky bits |
| Special files/headers | No device nodes, hardlinks, PAX, GNU longname/longlink, sparse or base-256 numeric fields |
| End marker | Two consecutive all-zero 512-byte blocks; all remaining tar bytes zero; no lone zero block followed by more headers |
| Cross-check | Python `tarfile` view must agree with the strict reader's member interpretation |

Use the parser itself as the executable contract for name characters and all boundary cases;
a prose summary is not a substitute for running it.

### Why `pdj/` must be an ordinary directory

The stock rootfs also creates `root/pdj` while archives are extracted concurrently. Giving the
payload root a different type or mode can make the result depend on extraction order. Explicit
`0755` root ownership/mode and explicit parents remove observed order/umask ambiguities.

### Symlink policy

Resolve targets from the link's parent against the **final** archive tree. The target must remain
at `pdj` or inside `pdj/`. Every traversed named component followed by another meaningful
component must be a declared directory. Do not traverse another symlink or a regular file, and
do not end on another symlink. Absolute targets and chains are refused.

This is a containment policy. It does **not** establish that every accepted target exists or can
be dereferenced: the research recorded accepted links whose lexical resolution remains inside
the tree but whose actual lookup gives `ENOTDIR`. For new features, prefer ordinary files and
directories; separately prove that any necessary symlink is usable at runtime. Later writes
through links need their own analysis.

### A successful tar exit is insufficient

The device BusyBox returned success on some corrupted/truncated archives while extracting only
part of the tree, or none. Compare paths, types, mode, uid/gid, symlink targets and file hashes
after extraction. Require the launch script and intended app to exist and have the right modes.
Validate the fixed-length storage read, including the erased tail of a shorter archive, rather
than testing only the clean source `.tar.gz`.

## Metadata-preserving archive editing

The existing `pdj_tar.py` rewrites the tar stream without extracting to the host. Unchanged
member headers and data blocks are retained. Replacements update the needed size/mode/checksum
fields; additions use root-owned headers. A no-edit tar rewrite is byte-identical before gzip.

The gzip writer uses no filename field, stock MTIME `1569374867`, OS byte `3`, and deterministic
compression. The tested baseline archive has **22 members**. Preserve unmodified member order,
metadata and content, and review the member diff instead of treating the compressed file diff
as an explanation of the feature change.

## Tmpfs estimator details

The estimator accounts for simultaneous residence of the five compressed tarballs, the four
stock rootfs trees, the candidate application tree, long symlink storage, and a test-mode file.
The compressed application allocation uses the fixed read length even when the archive is shorter.

For a regular file of `B` bytes, let `N = ceil(B / 4096)` data pages. The implemented index-page
term is zero for `N <= 16`, otherwise `1 + ceil((N - 16) / 1024)`. Total file allocation is
`N + index(N)` pages. Add one page per symlink where target length plus NUL exceeds 64 bytes,
and one page for the test-mode file. Directory entries are counted in reporting but no data-page
charge is added for them.

Recorded calibration: compressed tarballs **15,772 KiB**; peak before the test-mode file
**68,232 KiB**; stock conservative estimate with it **68,236 KiB**; after removal of tarballs
**52,464 KiB**. The 2,048 KiB margin is policy, not an additional measured hardware limit.
HF-F19 confirms the numerical calibration; the ledger qualifies the index-page mechanism as
`likely`. Keep that qualification when discussing its derivation.

The model does not certify tmpfs inode capacity, physical RAM sufficiency, all transient process
allocations, or later runtime writes. Keep explicit headroom and validate the actual boot path.

## Adding something useful

A file newly present in `pdj/` is inert unless an existing startup/app path reaches it. For a
startup feature, the established hook is in `pdj/apl_start` after eMMC mounting and before app
launch; absent payload must be a no-op, and a foreground long-running hook can block app launch.
For app features, validate the exact patched application identity and observable behavior.

New native helpers must match **ELF32 ARM EABI5 soft-float / armel**, loader `/lib/ld-linux.so.3`
and shipped glibc **2.13**. Host arm64, ARM hard-float and host Python assumptions do not transfer.
Python 2.4 was demonstrated for hooks; this is not evidence of a Python 3 runtime on the device.
