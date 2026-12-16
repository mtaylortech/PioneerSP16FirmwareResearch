@ SP-16 1.60 panel-input injector trampoline (ARM mode). Assembled at CAVE (see build_cave.py).
@ Entered by `bl CAVE` at 0x56dcc4 in UIThread::run, replacing `bl 0x56d1b8` (record converter).
@ In:  r0 = UIThread*, r1 = raw 128-byte record (read() buffer), r2 = converted-record out buffer (caller sp+24)
@ Out: r0 = converter result (0 = CRC/type reject, nothing done).
@ DATA layout (bss tail, below brk start):
@   +0x00 u32 armed        (Mac writes; 0 = pass-through)
@   +0x04 u32 cnt_all      (cave: every accepted record)
@   +0x08 u32 cnt_inj      (cave: every accepted record while armed)
@   +0x0c u8[7] enc_req    (Mac: wrapping byte counters, fields 0x30,0x32,..,0x3c)
@   +0x14 u8[7] enc_done   (cave)
@   +0x1c u32 uithread     (cave: UIThread*)
@   +0x20 u8[128] mask     (converted-domain byte mask)
@   +0xa0 u8[128] val      (converted-domain values, already masked)
        .syntax unified
        .arm
        .text
cave:
        push    {r4, r5, r6, r7, r8, lr}
        mov     r4, r2
        mov     r5, r0
        ldr     ip, lit_conv
        blx     ip
        cmp     r0, #0
        beq     done
        ldr     r6, lit_data
        ldr     r3, [r6, #4]
        add     r3, r3, #1
        str     r3, [r6, #4]
        str     r5, [r6, #0x1c]         @ last UIThread* (lets the host find the rx/tx buffers)
        ldr     r3, [r6]
        cmp     r3, #0
        beq     done
        ldr     r3, [r6, #8]
        add     r3, r3, #1
        str     r3, [r6, #8]
        add     r1, r6, #0x20
        add     r2, r6, #0xa0
        mov     r3, r4
        mov     r7, #32
1:      ldr     r8, [r3]
        ldr     ip, [r1], #4
        bic     r8, r8, ip
        ldr     ip, [r2], #4
        orr     r8, r8, ip
        str     r8, [r3], #4
        subs    r7, r7, #1
        bne     1b
        @ encoder pulses: adjust the walker's saved previous record so the next walk sees +d once
        ldr     r3, [r5, #0x324]        @ receiver (UIInputManager)
        cmp     r3, #0
        beq     done
        ldr     ip, [r3]                @ vptr
        ldr     ip, [ip, #8]            @ slot 2
        ldr     r1, lit_slot2
        cmp     ip, r1
        bne     done
        ldr     r3, [r3, #8]            @ walker object W
        cmp     r3, #0
        beq     done
        add     r3, r3, #0x58           @ &W->prev[0x30]
        mov     r7, #0
2:      add     ip, r6, #0x0c
        ldrb    r1, [ip, r7]
        add     ip, r6, #0x14
        ldrb    r2, [ip, r7]
        subs    r8, r1, r2
        beq     3f
        strb    r1, [ip, r7]
        sxtb    r8, r8
        add     ip, r3, r7, lsl #1
        ldrh    r2, [ip]
        sub     r2, r2, r8
        strh    r2, [ip]
3:      add     r7, r7, #1
        cmp     r7, #7
        bne     2b
done:
        pop     {r4, r5, r6, r7, r8, pc}
lit_conv:  .word 0x0056d1b8
lit_slot2: .word 0x0055603c
lit_data:  .word 0x00f6ee00
