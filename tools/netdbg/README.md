# tools/netdbg — root SSH to a running SP-16 over its LINK port, from a USB stick, RAM only

`netdbg` gives your computer a **root shell on a running TORAIZ SP-16** over an Ethernet cable plugged into the
unit's **LINK** port. It is delivered by the stock firmware's USB-stick `autoexec.bin` mechanism
([AUTOEXEC.md](../../docs/upd-agent-guide/AUTOEXEC.md)), so **nothing is flashed or installed**. The SSH server,
your public key and the network address live in RAM only, and a power cycle returns the unit to stock.

With it you can read the live system (processes, `/proc`, the flash partitions), trace the stock application, and
take a read-only backup of the flash. It was used on a physical firmware 1.60 unit on 2026-12-15 to back up all 16
NAND partitions, record the control panel and touch strip, and study Pro DJ Link.

> **Read [DISCLAIMER.md](../../DISCLAIMER.md) first.** This is a root shell on your instrument. A wrong command
> **can** brick it (see [What not to run](#what-not-to-run)). The tool itself writes nothing to flash, but it does not
> stop *you* from doing so.

The full page, with the evidence, the scope of every claim and the backup recipe, is
[docs/upd-agent-guide/NETDBG.md](../../docs/upd-agent-guide/NETDBG.md).

| File | What it does |
|---|---|
| [`make_netdbg.py`](make_netdbg.py) | Builds `autoexec.bin` from `feature/feature.sh` and **your** public key, with [`make_autoexec.py`](../upd/autoexec/README.md). Refuses without a key, and refuses private keys |
| [`feature/feature.sh`](feature/feature.sh) | What runs on the unit: key-only `dropbear` on port 22, the alias address `10.16.16.2`, a RAM host key, a keep-alive loop, a stop file, status and log copies on the stick, opt-in Ethernet diagnostics |
| [`mac/ssh_config.example`](mac/ssh_config.example) | The SSH options the unit's old `dropbear` needs |
| [`mac/sp16ssh`](mac/sp16ssh) | Run a command (with `/sbin` on the PATH) or open a shell on the unit |
| [`mac/panel_capture.sh`](mac/panel_capture.sh), [`mac/panel_events.py`](mac/panel_events.py) | Record the control panel and touch strip from the running application (single-thread `strace`) and decode the result |
| [`mac/out_capture.sh`](mac/out_capture.sh), [`mac/out_sampler.py`](mac/out_sampler.py), [`mac/out_findobj.py`](mac/out_findobj.py), [`mac/out_events.py`](mac/out_events.py) | Record the **output** frames (LEDs) and input records by reading the application's own panel buffers through `/proc/<pid>/mem`: no ptrace, the application keeps running at full rate |
| [`prodjlink/`](prodjlink/) | `listen.py` (log Pro DJ Link traffic), `fakecdj.py` (act as a player; **with `--status` it changes the unit's tempo**), `link_state.py` (read the app's sync state, read-only). See [docs/prodjlink.md](../../docs/prodjlink.md) |
| [`../screen/`](../screen/README.md), [`../inject/`](../inject/README.md) | Grab the screen as PNG; press buttons, turn encoders and tap the touchscreen through a RAM-only input hook. See [Driving a unit hands-off](../../docs/upd-agent-guide/NETDBG.md#driving-a-unit-hands-off) |
| [`../ramwrite/`](../ramwrite/README.md) | Change the running app's memory: tempo through the pending cell, one-word code patches, with guards. See [docs/ramwrite.md](../../docs/ramwrite.md) |
| [`mac/check_backup.py`](mac/check_backup.py) | Check a read-only flash backup on the computer (sizes, CRC, `mtd0` boot blocks, UBI, stock-file comparison). Reads files only. See [RESTORE.md](../../docs/upd-agent-guide/RESTORE.md) |
| [`tests/test_netdbg.py`](tests/test_netdbg.py), [`tests/test_check_backup.py`](tests/test_check_backup.py) | Firmware-free checks (no unit, no key needed) |

## What you need

- An SP-16 on firmware **1.60** (the only version this was run on; 1.5x used the same autoexec route).
- A **FAT32** USB stick (not exFAT or NTFS), and an Ethernet cable from your computer straight to the SP-16's
  **LINK** port. No switch or router is needed. A computer without an Ethernet port needs a USB Ethernet adapter.
- On the computer: Python 3, `cryptography`, `dosfstools` and `mtools` (as for
  [`make_autoexec.py`](../upd/autoexec/README.md)), and an OpenSSH client.
- `$SP16_BASE` prepared with [`tools/upd/prepare_base.py`](../upd/README.md): the stock 1.60 `.UPD` and the key file
  from Pioneer's GPL source release. **This repository contains neither.**

## Step by step

1. **Make a key pair** (once). The unit's `dropbear` 0.52 accepts RSA keys only:

   ```sh
   ssh-keygen -t rsa -b 2048 -f ~/.ssh/sp16_netdbg -C sp16-netdbg
   ```

2. **Build the stick file:**

   ```sh
   export SP16_BASE=/path/to/your/private/sp16-base
   python3 -I tools/netdbg/make_netdbg.py build --pubkey ~/.ssh/sp16_netdbg.pub --out build-netdbg
   ```

   Copy **only** `build-netdbg/autoexec.bin` to the root of the FAT32 stick. Optional: also put an empty file named
   `NETDBG_DIAG` on the stick to record Ethernet and PHY state for the first minute (for cable problems).

3. **Set up the computer's Ethernet port** with a manual address of **10.16.16.1**, netmask **255.255.255.0**, and no
   router. On macOS: System Settings > Network > (your Ethernet or USB adapter) > Details > TCP/IP > Configure IPv4:
   Manually. Or, from a terminal, `sudo ifconfig en0 alias 10.16.16.1 255.255.255.0` (use your interface name).

4. **Cable and power.** Connect the cable to the SP-16's LINK port. Switch the SP-16 on and wait until its normal
   screen shows. **Then** plug the stick in. (On a 1.5 unit a stick already in at power-on was not run; on 1.60
   only hot-plugging has been tried.)

5. **Connect** after about 30 seconds (the unit makes a fresh RSA host key first):

   ```sh
   ssh -F tools/netdbg/mac/ssh_config.example sp16        # or copy the Host block into ~/.ssh/config
   tools/netdbg/mac/sp16ssh 'cat /proc/mtd; uptime'     # one command, with /sbin on the PATH
   ```

   You are `root` on BusyBox `ash`. Copy files with `scp -O` (the unit has no SFTP server), or with
   `ssh … 'cat file' > file`.

6. **Finish.** Remove the stick whenever you like; the shell stays up. Stop it with `touch /tmp/netdbg/stop`, or
   simply power-cycle the unit, which removes everything netdbg did.

The stick gets a `NETDBG/` folder with `netdbg.log` and `status.txt` (the addresses, listening ports and the host
key fingerprint), plus `HF2_SLOT_MARKER.txt` and `HF2_SLOT.log` from the stock-path dispatcher. Read them on the
computer if the connection does not come up.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Nothing on the stick afterwards | The stick was in at power-on (hot-plug it into a running unit), the stick is exFAT/NTFS (use FAT32), or `autoexec.bin` was built with the wrong key file. `make_autoexec.py inspect` checks the file |
| `HF2_SLOT_MARKER.txt` and `NETDBG/` are there, but SSH times out | Network side. Check the computer's address (10.16.16.1/24 on the right interface) and the cable. Put `NETDBG_DIAG` on the stick, power-cycle, hot-plug again, and read `NETDBG/netdiag.txt`: `carrier: 0` means no Ethernet link. On the first real-unit run a faulty cable gave exactly this; a different cable fixed it |
| `ssh` says no matching key exchange or host key type | Use the options in `mac/ssh_config.example` (`diffie-hellman-group1-sha1`, `ssh-rsa`) |
| `ssh` warns that the host key changed | Expected: the host key is made fresh at every boot, in RAM. The example config does not store it |
| `Permission denied (publickey)` | The wrong private key, or the `.pub` you built with is not that key's. Passwords are refused by design |
| `ifconfig: not found` in a one-shot `ssh host cmd` | Non-login commands get dropbear's PATH (`/usr/bin:/bin`). Use `mac/sp16ssh`, full paths, or `export PATH=/sbin:/usr/sbin:$PATH`. Interactive logins read `/root/.profile`, which netdbg sets up |
| Plain `scp` fails with `sftp-server: not found` | Use `scp -O` |
| A second hot-plug does nothing new | One copy at a time: a second plug only refreshes the status files. Power-cycle to start again |
| `ssh -tt host 'cmd'` exits 1 with no output | Keep stdin open (do not redirect it from `/dev/null`) for `-tt` one-shots. Interactive sessions are fine |

## What not to run

You are root on a unit whose bootloader, kernels and filesystems live in raw NAND. These can make it unbootable or
change it permanently, so do not run them unless you know exactly how you would recover:
`nandwrite`, `flash_erase`, `flash_eraseall`, `ubiformat`, `ubimkvol`, `ubirmvol`, `ubiupdatevol`, `fw_setenv`,
`mtd_debug write/erase`, `dd of=/dev/mtd*` or `of=/dev/mmcblk*`, and writes under `/root/data` (the unit's settings)
or `/mnt/emmc` (your samples). Do not open `/dev/watchdog` (the unit reboots when it is not fed). Do not stop or
restart the application `EP085_Main_R` casually. If you ran one of these anyway, see
[NETDBG.md → If you ran one of the forbidden commands anyway](../../docs/upd-agent-guide/NETDBG.md#if-you-ran-one-of-the-forbidden-commands-anyway).

**Never use `strace -f -p <pid>` on the application.** With the unit's `strace` 4.5.x it left **every thread** of the
application stopped (state `T`) after `strace` exited: pads, screen and sound froze until `kill -CONT <pid>`. Attach
to single threads instead (`strace -p <tid>`), as `mac/panel_capture.sh` does, and afterwards check
`grep State /proc/<pid>/task/*/status`.
