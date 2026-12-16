# The USB-stick autoexec route: run code on a running unit without flashing

The stock SP-16 firmware has a mechanism that runs a program from a USB stick
**as root, on a running unit, without writing any flash**: put an encrypted
file named `autoexec.bin` on a FAT stick and plug the stick into a unit that
is already switched on. It is the only route by which custom code has run on
real SP-16 hardware in this project's records (U-F100, firmware 1.5). It is
also the lowest-risk physical experiment available. Nothing is installed, and
removing the stick and power-cycling returns the unit to stock, as long as
your own code does not write to storage.

Tools: [`tools/upd/autoexec/`](../../tools/upd/autoexec/README.md). Evidence
IDs: `U-F…` (updater study) and `HF-F…` (feature-building study), as in
[EVIDENCE.md](EVIDENCE.md). Script line numbers refer to the 1.60 files whose
hashes are given below. Facts marked *checked 2026-12-12* were re-derived for
this page from the pinned 1.60 files, not only copied from the ledgers.

## Status at a glance

| Question | Answer | Scope |
|---|---|---|
| Does a unit run stick code without a reflash? | **Yes, on the owner's firmware 1.5 unit:** hot-plugging a FAT stick with an `autoexec.bin` showed a custom screen after about 1 s while the stock application kept running. | Physical, owner report (U-F100) |
| As which user? | `uid=0(root) gid=0(root)`, from a proof file the payload wrote to the stick on that unit | Physical (U-F100 corroboration) |
| On firmware 1.60? | **Yes, on one 1.60 unit (2026-12-15):** host-built `autoexec.bin` files ran as root in five runs and started an SSH server ([NETDBG.md](NETDBG.md)). Also shown in emulation with the device's 1.60 kernel and the unmodified stock script (U-F91, U-F92, HF-F34–F43) | Physical (one unit); emulated |
| Does it run if the stick is already in at power-on? | **No.** On the same 1.5 unit, a cold boot with the stick inserted showed only the stock boot logo. Only plugging in while running works. Why is not known. | Physical (U-F100); cause open |
| What protects it? | Only the AES key file. No signature, CRC, marker, version or model check on this path. | Static (U-F85); emulated (U-F92) |
| Can it be built without the device or its emulator? | Yes, with `make_autoexec.py`. The encryption is shown identical to the device's (2026-12-12), and host-made images mounted and ran in the emulator and on a 1.60 unit (2026-12-15). | Checked; physical |
| Does it change the unit? | The mechanism mounts the stick and the image and runs your script. Anything beyond that is whatever your script does. | Static |

## How the stock path works

### 1. The udev rule (rootfs4)

`etc/udev/rules.d/12-usb-memory-auto-mount.rules`, 1,326 bytes, SHA-256
`c31d3e9eec1b326cf66d3a05880dea5812fb11683cc2ce0847648a34b3285b0d`
(1.60; checked 2026-12-12; also pinned by U-F91 and HF-F34).

| Line | What it does |
|---|---|
| L1 | Only `sd*` kernel names (USB mass storage) are handled |
| L2 | A device on USB path `1-1:*` gets `usb_slot=usb1`. Which physical socket that is was not recorded |
| L10 | On `ACTION=="add"`, if `vol_id` reports **`vfat`**: mount at `/media/<usb_slot>/sda1` with `rw,dmask=000,fmask=000,shortname=mixed,utf8,noatime,usefree` (no `noexec`), then run `/root/pdj/decrypt_autoexec.sh <mount point>` |
| L11 | The same for **`hfsplus`** sticks (after `fsck.hfsplus`); never exercised |
| L13 | On `remove`: lazy unmount and `rmdir` |

So the stick must be **FAT (vfat)** or HFS+. exFAT and NTFS sticks never reach
the script (static inference from L10/L11). The trigger is a udev **add** event,
which is why hot-plugging matters.

### 2. The runner script (application archive)

`pdj/decrypt_autoexec.sh`, 1,122 bytes, mode 0755, SHA-256
`9a23060ff2bc4c9a1120ea1dd49745b656758577e74af28bb6fbec6c78062cb2` (1.60;
checked 2026-12-12).

| Lines | What it does |
|---|---|
| L62–67 | Runs only if `<stick>/autoexec.bin` exists as a regular file. No file, nothing happens |
| L9–10 | Mount point `/mnt/iso`; key file `/usr/local/pdj/aes256.key` (rootfs3, 90 bytes; the same file as in Pioneer's GPL release, U-F85) |
| L14–19 | Loads `cryptoloop` if needed (built into the 1.60 kernel anyway) |
| L21–26 | Adds `-N` (no key hashing) when `losetup` supports it. The device's `losetup` does (U-F93), despite the script's comment |
| L32–34 | For `/dev/loop0`…`loop7`: pipes the key file into `losetup -e aes -N -p 0 <loop> <stick>/autoexec.bin`; uses the first loop device that attaches |
| L37–38 | `mount <loop> /mnt/iso` with **no filesystem type** (auto-detected) |
| L40–43 | `cd /mnt/iso; ./autoexec.sh <stick mount point>`, as root (udev RUN context) |
| L44–47 | `cd /`, `umount /mnt/iso`, `losetup -d` |
| L52–56, L69 | A non-zero result or a failed mount prints `autoexec error`; the script always exits 0 |

Consequences, from the research:

- A wrong key or random bytes make the mount fail ("Invalid argument") and
  nothing runs (U-F92, emulated; the critic's wrong-key plant flipped the
  verdict as expected).
- `autoexec.sh` runs from the mounted image, which is unmounted as soon as it
  returns. Anything that must keep running has to **copy itself to RAM first**.
  When a test feature ran directly from `/mnt/iso`, the stock `umount` failed and
  `/mnt/iso` stayed mounted; the copy-to-RAM dispatcher did not have this
  problem (HF-F36, emulated).
- udev cannot kill a long-running RUN program: the device's `udevd` (v117)
  imports no kill or signal functions (U-F94, static). Its event worker waits
  until the program returns. A long payload must therefore **detach** and
  return quickly. The tested dispatcher returns in 0.11–0.12 s (HF-F37,
  emulated).
- The script lives in `pdj.tar.gz` (mtd6), the archive a custom `.UPD` replaces.
  The `.UPD` builder keeps it unchanged unless you edit it. A package that
  removed or changed it would remove or change this route (inference; not
  tested).

### 3. Cipher and key

The device's `losetup` (util-linux-ng, `/sbin/losetup` in rootfs4, SHA-256
`0e13275a…`) is called with `-e aes -N -p 0`: cryptoloop AES, raw passphrase
from standard input, no hashing (U-F93, emulated). This is the same mechanism
`decrypt_update.sh` uses for `.UPD` files ([FORMAT.md §3](FORMAT.md#3-encryption)):

- AES-256-CBC, each 512-byte sector encrypted independently;
- IV = little-endian 32-bit sector number followed by 12 zero bytes;
- key = the key file's bytes before the first newline or NUL, at most 31, zero-padded to 32;
- unlike a `.UPD`, an `autoexec.bin` has **no trailer**: it is the encrypted
  image and nothing else.

**Checked 2026-12-12:** three `autoexec.bin` files built in emulation by the
device's own `losetup` and `mkfs.vfat` were decrypted with the public
`tools/upd/upd_crypto.py`. Each gave a FAT32 image, and re-encrypting each gave
the original file byte for byte:

| Research image | Bytes | SHA-256 | Contents after decryption |
|---|---:|---|---|
| U H33 splash deliverable | 2,097,152 | `b212cb05fb53396359c6e500b75f159de47daafb48a60a580a982e8d800dffa6` | FAT32 (OEM `mkdosfs`), `AUTOEXEC.SH` 1,267 B, `PDJ_TO~1.RGB` 768,000 B |
| HF H21 slot demo | 524,288 | `1f3783b7a5074e9941022d65b1ed6f2e86ec174d01661a52fe3b1eca8988180f` | FAT32, 512 B/sector, 1 sector/cluster, 1,024 sectors |
| HF H10 slot build | 2,097,152 | `73a14f6edeb53aef46ccdc6bbb9164f29e2204b77d0bfbed4917ac64d8eedb10` | FAT32, 4,096 sectors |

So a host program that encrypts a FAT image with this algorithm produces what
the device's `losetup` would.

### 4. Inside the image

- **Filesystem:** only **vfat (FAT32 made by busybox `mkdosfs`)** was tested.
  The mount auto-detects, and the 1.60 kernel has `VFAT_FS=y` and `EXT4_FS=y`,
  so other filesystems may work but are untested (U-F91, U-F99, HF-F39).
- **Size:** the research used 2 MiB images (U H30/H33) and payload-sized images
  with a 512 KiB minimum (HF). The image stays on the stick, so no upper limit
  was recorded.
- **Required:** an executable `autoexec.sh` in the root of the image. FAT has no
  execute bits; files on vfat mounted by root are executable by default (the
  research's images worked this way).

## What your code gets

| Resource | Value | Basis |
|---|---|---|
| User | root | Physical proof file (U-F100); emulated (U-F91) |
| Arguments / working directory | `$1` = stick mount point (`/media/usb1/sda1` when on path `1-1`); cwd `/mnt/iso` | Script L40–43; proof file `cwd: /mnt/iso` |
| Kernel seen on the 1.5 unit | `Linux freescale 3.0.101-2790-gc248ed7 … armv7l` (built 14 May 2018). The 1.60 kernel has the same version string but was built 25 Sep 2019 | Proof file; U-F91 |
| Clock | Unset on that unit (read `Jan 1 2016`) | Proof file |
| Shell and tools | BusyBox 1.20.2, bash, python2.4, `/dev/fb0`. See [NATIVE-CODE.md](NATIVE-CODE.md) | U-F87, U-F97, HF-F05 |
| RAM for your files | `/tmp`, `/etc` and `/var` share **one 10,240 KiB tmpfs**; about 9,576 KiB is free at boot, less while running. The tools cap a payload's RAM copy at **4,096 KiB**, counted the way the 3.0 kernel charges tmpfs | HF-F38, HF-F43–F46 |
| Display | `/dev/fb0`, 800×480 RGB565. Writing it works; the stock application does not continuously repaint, so a picture you draw stays until the app redraws that area | U-F99, U-F100; H33 deliverable source comment |
| Buttons, pads, encoders | **Readable.** They are not keyboard or evdev input, but the panel arrives as 128-byte records on the character device `/dev/subucom_spi0.1`. See [Reading the control panel](#reading-the-control-panel) | Kernel driver source; app code (static) |

## Reading the control panel

The pads, buttons and encoders are scanned by panel microcontrollers. The
application reads them through an ordinary Linux character device, so your code
can open the same device.

**Status:** worked out statically from Pioneer's GPL kernel driver, the 1.60
application and the panel MCU firmware. The unchanged 1.60 application was then run
in an emulator with a simulated panel: it accepted these records, reached the predicted
controls and sent the frames described below. On one 1.60 unit (2026-12-15/16) the
application's own reads of this device were recorded with `strace` and matched these
records, its LED frames were read from its memory
([real-unit.md](../control-panel/real-unit.md)), and input was injected through a RAM hook
in the application ([input-injection.md](../input-injection.md)). Code of your own has not
yet opened the device on a unit, and no frame built here has been sent to a live panel.
The full protocol, with every field and LED bit, is in
[docs/control-panel/](../control-panel/README.md).

| Item | Value | Basis |
|---|---|---|
| Device | `/dev/subucom_spi0.1`: SPI bus 0, chip select 1, the MCU programmed from `PANELCOM2.mot`. The app opens it with `O_RDWR`. The app never opens `/dev/subucom_spi0.0` (the `PANELCOM1` MCU) | App constructor `0x384c00`; app strings; updater bus map |
| Driver | Pioneer `subucom_spi` (GPL, `arch/arm/mach-mx6/subucom_spi.c` in the 3.0.101 BSP): SPI mode 1, 1.5 MHz, 32-bit words, ioctl magic `'p'` | Kernel source, board file |
| Record size | Exactly **128 bytes** per `read()`. The app accepts only a full 128-byte read | Driver; app worker `0x56d66c` |
| Checksum | **CRC-16/X-25** over bytes `0x00–0x7B` (124 bytes): reflected polynomial `0x8408`, init `0xFFFF`, final XOR `0xFFFF`. Stored little-endian at `0x7C`. Check value: `"123456789"` gives `0x906E` | App converter `0x56d1b8`, CRC routine `0x508a08` |
| Record type | Byte `0x00`. **Only type 1** passes to the app's input handler. Type 0, other types and records with a bad CRC are dropped | App converter |

How the driver delivers records:

- Records arrive only while the driver's polling timer is on
  (`SUBUCOM_IOC_WR_TIMER_STATUS`, `0x40017001`, value 1). The default interval
  is 3 ms, and a transfer happens only when the panel toggles its XREADY GPIO.
  The stock app sets 32-bit words (`0x80027003` read / `0x40027003` write), endian 1,
  128-byte records and interval 3, then turns the timer on from its UI thread
  (`PanelMicon::startTimer`); see
  [control-panel/transport.md](../control-panel/transport.md#setup-and-timer-ioctls).
- `read(fd, buf, 128)` returns the **latest** record. It is a snapshot, not a
  queue: a record not read before the next transfer is overwritten.
  `poll`/`epoll` report `POLLIN` when a new record has arrived.
- The driver keeps one buffer and one "new record" flag for all readers. If your
  code reads while the stock app is running, each read clears the flag, so the
  app can miss panel events and so can you. If the app is not running, your code
  must start the timer itself.

Record layout as the app decodes it (multi-byte fields arrive big-endian):

| Bytes | What the app does with them |
|---|---|
| `0x00` | Record type (1 = input) |
| `0x01–0x05` | 37 button bits plus the push-encoder switch (`0x01` b1). Bit map with names in [input-record.md](../control-panel/input-record.md#buttons) |
| `0x06–0x25` | Sixteen 16-bit pad values: each pad's highest reading since the last record |
| `0x26`, `0x28`, `0x2A` | Three 10-bit volume controls (DSF DRIVE, MASTER, DSF HIGHPASS). The app uses `1023 − value` for `0x26` and `0x2A` |
| `0x2C`, `0x2E` | Touch x, y (`0x03FF` = no touch) |
| `0x30–0x3D` | Seven 16-bit encoder counters (signed). `0x34` is encoder 3; `0x3C` is the encoder with a push switch |
| `0x3E` bit 0 | Hard-mute status |
| `0x3F–0x5E` | Sixteen 16-bit pad values at an odd offset: each pad's lowest reading since the last record |
| `0x7C–0x7D` | CRC (little-endian) |

Checking a record in Python 2.4 (on the unit):

```python
def crc_x25(data):          # data: a str of 124 bytes
    crc = 0xFFFF
    for ch in data:
        crc ^= ord(ch)
        for i in range(8):
            if crc & 1: crc = (crc >> 1) ^ 0x8408
            else:       crc >>= 1
    return crc ^ 0xFFFF

ok = crc_x25(rec[:124]) == (ord(rec[124]) | (ord(rec[125]) << 8))
is_input = ok and ord(rec[0]) == 1
```

**Sending to the panel (LEDs).** While polling is on, the driver refuses
`write()`. The app sends with `ioctl(fd, 0x40107000, &t)`
(`SUBUCOM_IOC_MESSAGE(1)`), where `t` is 16 bytes:
`{u8 multi_id=0, u8 0, u8 part_id=0, u8 part_num=1, u32 bytes=128, u64 tx_buf}`.
The driver re-sends the last frame on every transfer until a new one replaces
it. The app's frames are type 2: byte `0x00` = 2, bytes `0x01–0x60` hold 32 RGB
triplets (`likely` the pads and step keys), bytes `0x61–0x6E` hold on/off and
second bits for single LEDs, the CRC sits at `0x7C` as on input, and `0x77` is
`0xAA` (an earlier draft said `0x7F`; the code and the emulator both show `0x77`). The full bit map is in
[control-panel/output-frame.md](../control-panel/output-frame.md). Sending while the stock app runs will be
overwritten by the app's next frame. **Never send byte 0 ≥ `0xF0`:** the panel MCU
latches into its update mode until reset
([panel-mcus.md](../control-panel/panel-mcus.md#update-mode-latch)).

Still unknown: which physical LED each output index lights, and whether each
test-mode button label is the printed legend. The panel MCU sends only type 1 in
normal running. The 2026-10-09 emulator work that established the record
format is in
[`research-notes/C-ui-input/panel-record-contract-20261009.md`](../../research-notes/C-ui-input/panel-record-contract-20261009.md);
its supervision timings are about that emulator run, not about the panel.

## The dispatcher used by the tools

`make_autoexec.py` puts your files behind the research's tested dispatcher
(`autoexec_slot.py`, HF H10/H21/H24). Your feature folder needs an executable
`feature.sh`; it receives the stick mount point as `$1`. The dispatcher does
this, in order:

1. Copies the whole payload to RAM (`/tmp/hf2`) **before** the stock script
   unmounts `/mnt/iso`, and runs the feature from there.
2. Writes `HF2_SLOT.log` and `HF2_SLOT_MARKER.txt` (build nonce, `id`,
   `uname -a`) to the stick. This is your proof that it ran.
3. Starts `feature.sh` fully detached (a double fork, so it is re-parented to
   init) and records its exit status in the log.
4. Returns to the stock script at once. The tested return time was 0.11–0.12 s,
   and a feature sleeping more than 60 s still wrote its late marker (HF-F37).

In emulation, the research's scored runner checked ten cases with the
unmodified stock script: right key, at-size payload, late marker, deliverable,
file absent, plaintext-only, wrong key, failing feature, and two deliberately
broken dispatchers. All behaved as expected (`SLOT-GATE-C: PASS`, HF-F39–F43).
The broken dispatchers showed that both the copy-to-RAM step and the detach
step are needed.

## Building one

```sh
export SP16_BASE=/path/to/your/private/sp16-base      # tools/upd/prepare_base.py
python3 -I tools/upd/autoexec/make_autoexec.py build --feature myfeature --out build-ae1
python3 -I tools/upd/autoexec/make_autoexec.py inspect build-ae1/autoexec.bin
```

The details, including what has and has not been tested about host-built
images, are in [tools/upd/autoexec/README.md](../../tools/upd/autoexec/README.md).
The research route was different. It built the image inside the emulator with
the device's own tools: `dd` a blank file, attach it with
`losetup -e aes -N -p 0` and the key file, `mkfs.vfat`, mount, copy the files,
unmount, detach (U H30/H33; HF `autoexec_slot_run.py`, not published).

## Using it on a unit

Read [HARDWARE-TESTING.md](HARDWARE-TESTING.md) first. This project does not
ask anyone to test on their own instrument.

1. Back up projects and samples. A first payload should only write a file to the
   stick, and should not touch the internal storage.
2. Format a USB stick **FAT32** (or FAT). Copy **only** `autoexec.bin` to its
   root. Do not rename it or put it in a folder.
3. Switch the unit on and wait for its normal screen.
4. **Then** plug the stick in. Do not plug it in before switching on: a cold
   boot with the stick inserted does not run it (U-F100). Keep it separate from
   firmware updating, which is entered with MODE + HOLD at power-on
   ([RECOVERY.md](RECOVERY.md#how-the-official-update-starts-vendor-procedure)).
   How the two interact is not recorded.
5. Wait (the 1.5 run reacted after about 1 s), then unplug. On a computer,
   check the stick for `HF2_SLOT_MARKER.txt`, `HF2_SLOT.log` and your feature's
   output.
6. Power-cycle the unit to return it fully to stock. Nothing from the stick
   persists unless your code wrote it to the unit's storage.

If nothing happens: check the stick format (vfat, not exFAT); check that the
file decrypts (`make_autoexec.py inspect`); try another USB socket (only path
`1-1` gets a named mount point; the others mount at `/media//sda1`, untested);
and report it, especially if you used a host-built image.

## Rules for payloads

- **Don't write flash or the boot environment.** No `fw_setenv`, `nandwrite`,
  `flash_erase`, `ubiformat` or writes to `/dev/mtd*`. This route is safe only
  because it writes nothing. A payload can break that.
- **Don't open `/dev/watchdog`.** The kernel is built with `NOWAYOUT`; opening it
  arms a reset (U-F86).
- Copy to RAM and detach, as the dispatcher does; keep the RAM copy small.
- Write logs to the stick, not to `/tmp`.
- Expect the stock application to keep running alongside your code. On the 1.5
  unit it kept running while the custom picture showed (a pad LED lit by the
  app; U-F100).

## Corrections to earlier records

- An earlier description of the splash payload gave a "~60 s re-paint hold".
  The later version holds about 10 s, then restores the previous screen. The
  build that ran on the 1.5 unit logged only `paint_done`, so it was an
  intermediate version. That later 10 s version has not been run on hardware.
- One early research instruction said to insert the stick with the unit off and
  then switch on. That is the cold-boot case, which does **not** work (U-F100).
- U-F100 calls the payload "the F99 `autoexec.bin`". Its proof file shows it was
  a rebuild with the same mechanism and different bytes.
- The `-N` comment in `decrypt_autoexec.sh` ("only on Debian/Ubuntu") is wrong
  for the device's `losetup` (U-F93).
- Some research notes say the splash was "flashed". Nothing was flashed: this
  route writes no flash.

## Open questions

1. **Does it work on a 1.60 unit?** Yes on one unit (2026-12-15, [NETDBG.md](NETDBG.md)).
   Research notes say the rule and script are byte-identical in 1.40 and 1.60,
   but no 1.40/1.50 tree was available to re-check this.
2. **Why does a stick present at power-on not run?** The boot runs
   `udevtrigger` and `udevsettle --timeout=300` (rootfs4 `init.d/udev`
   L22–24), which might be expected to replay the add event. The planned
   emulation study (H34) never ran. One unverified idea is that the initramfs
   mounts a present stick for its update check before the root filesystem
   starts.
3. ~~Does a host-built (dosfstools) image mount on a unit?~~ Yes, on a 1.60 unit (2026-12-15).
4. Which physical socket is USB path `1-1`? What happens on the other sockets,
   with partitioned sticks, and with HFS+ sticks?
5. Other filesystems inside `autoexec.bin` (ext2/ext4).
6. How much RAM is actually free on a running unit.
7. A long-running payload under a live `udevd`: the no-kill result is static only.
