# Test run, 2026-12-17 (cloud ARM VM)

qemu-system-arm -M virt, Cortex-A15, 512 MB, Ubuntu 6.8.0-71 armhf kernel, Ubuntu busybox 1.36.1 static, virtio-scsi 64 MB FAT32 stick.
Binaries: out/hf-boot and out/hf-stackscan as built by build.sh (SHA-256 below). gdbserver: the vendor toolchain's gdbserver 7.2 (linaro 2011.05).

```
ac79befa62305caac358d1538041d9a8b12cdd89f76fa0d7bb8fd241abe68bf5  hf-boot
cb001edf0c4867b0ca69e5f1a6a49f942b966e07a3648d6b31ac22e37b9aadbf  hf-stackscan

RESULT T01_no_stick PASS 60 ms
RESULT T02_plain_stick PASS 259 ms, unmounted again
RESULT T03_cfg_without_autoexec PASS 250 ms
RESULT T04_timeout_stock_nodes_missing PASS 3939 ms, private node, screen restored
RESULT T05_log_on_stick PASS 
RESULT T06_input_pad2 PASS 1730 ms -> stock
RESULT T06_input_back PASS 1640 ms -> stock
RESULT T06_input_tap_right PASS 1839 ms -> stock
RESULT T06_input_badcrc_pad1 PASS 3949 ms -> stock
RESULT T06_input_held_pad1 PASS 3839 ms -> stock
RESULT T07_pad1_henryford PASS 1719 ms, stick left mounted
RESULT T08_crashd_running PASS pid 1056
RESULT T09_dispatcher_ran PASS 
RESULT T10_crash_saved PASS after 6s: COMPLETE ID.txt SIGSEGV.txt backtrace.txt collector.log dmesg.txt free.txt info.txt maps.txt meminfo.txt messages mount.txt ps.txt status.txt threads.txt 
RESULT T11_backtrace_crash_frame PASS pc 0x000096b8 in crash_leaf, lr 0x000096d4 in crash_mid
RESULT T12_backtrace_caller_chain PASS crash_top return address found
RESULT T13_vendor_txt_copied PASS 
RESULT T14_app_still_frozen PASS app state t, gdbserver listening again
RESULT T15_second_crash_new_folder PASS crash-002 (gone), crash-001 kept
RESULT T16_stick_absent_then_back PASS held in RAM, saved as crash-003
RESULT T17_single_collector PASS 
RESULT T21_already_mounted_no_second_run PASS 140 ms
RESULT T18_input_tap_left PASS 1840 ms -> henryford
RESULT T18_input_enc_push PASS 1829 ms -> henryford
RESULT T19_paused_hard_cap PASS 27970 ms
RESULT T20_silent_payload_bounded PASS 10839 ms
RESULT T22_late_payload_keeps_off_screen PASS loader returned after 10769 ms; payload saw it was too late
SUMMARY pass=27 fail=0
```

## backtrace.txt from the crash test (T10 to T12)

```
hf-stackscan 1 pid=1094
exe: /root/pdj/EP085_Main_R

== threads from /proc (5)
  tid 1094   EP085_Main_R     state t  pc 0x00000000                                  sp 0x00000000
  tid 1095   EP085_Main_R     state S  pc 0x00000000                                  sp 0x00000000
  tid 1096   EP085_Main_R     state S  pc 0x00000000                                  sp 0x00000000
  tid 1097   EP085_Main_R     state S  pc 0x00000000                                  sp 0x00000000
  tid 1098   EP085_Main_R     state S  pc 0x00000000                                  sp 0x00000000

== gdbserver 127.0.0.1:2345
qSupported: PacketSize=3fff;QPassSignals+;qXfer:libraries:read+;qXfer:auxv:read+;qXfer:spu:read+;qXfer:spu:write+;qXfer:siginfo:read
stop reply: T050b:00000000;0d:b03cebbe;0f:cccf0000;thread:446;core:1;
threads via gdbserver: 1

-- thread 1094 (EP085_Main_R)
    r0  00000000    r1  0118f4c0    r2  0118f084    r3  00000002
    r4  00000000    r5  000095c8    r6  00000000    r7  0000001d
    r8  00000000    r9  00000000    r10 00000000    fp  00000000
    ip  00000000    sp  beeb3cb0    lr  0000cfc4    pc  0000cfcc
    cpsr 80000010 (arm)
    #0  0x0000cfcc  EP085_Main_R @0xcfcc                     pc
    #1  0x0000cfc4  EP085_Main_R @0xcfc4                     lr
    stack scan: 0xbeeb3cb0..0xbeeb4000 (848 bytes)
    #2  0x000097b4  EP085_Main_R @0x97b4                     sp+0x4 after bl
    #3  0x0000f2dc  EP085_Main_R @0xf2dc                     sp+0xa4 after blx
    #4  0x0000f29c  EP085_Main_R @0xf29c                     sp+0xdc after bl
    #5  0x00009500  EP085_Main_R @0x9500                     sp+0x1e4 after bl

== signal frames (the crash itself)

** SIGNAL FRAME (classic) at 0xb4751970 (stack 0xb3f54000-0xb4753000): fault_address 0x00000000 trap 14 err 0xa07 (trap 14 = data abort: bad memory access)
   registers at the crash:
    r0  00000000    r1  00000000    r2  00000000    r3  00001234
    r4  0006d200    r5  000186a0    r6  0008bc80    r7  00000152
    r8  0006d210    r9  0008c3bc    r10 b4751e40    fp  b4751e3c
    ip  00000152    sp  b4751c68    lr  000096d4    pc  000096b8
    cpsr 20000010 (arm)
   crash backtrace (frame 0 = crash pc, 1 = lr, then likely return addresses above the crash sp):
    #0  0x000096b8  EP085_Main_R @0x96b8                     crash pc
    #1  0x000096d4  EP085_Main_R @0x96d4                     crash lr
    stack scan: 0xb4751c68..0xb4753000 (5016 bytes)
    #2  0x000096e4  EP085_Main_R @0x96e4                     sp+0x4 after bl
    #3  0x0000971c  EP085_Main_R @0x971c                     sp+0xc after bl
    #4  0x0000ab78  EP085_Main_R @0xab78                     sp+0x1c after blx
    #5  0x0000ab48  EP085_Main_R @0xab48                     sp+0x4c after bl
    #6  0x000284f8  EP085_Main_R @0x284f8                    sp+0x1d4 after ldr-pc

signal-frame search: 5 stack regions, 1 frame(s) found

== done (191 packets); closing the connection (gdbserver keeps the app stopped)
```

Fake app symbols: crash_leaf 0x000096b4 0x000096c0, crash_mid 0x000096c0 0x000096d8, return into crash_top 0x000096e4.
