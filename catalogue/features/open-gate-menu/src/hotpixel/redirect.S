/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Maximapple (contributor; see NOTICE)
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 *
 * redirect.S: Maximapple's step "ddxbase" as source text: an open gate picture gets the lists of the whole sensor.
 *
 * Sony's function sony_load gets a descriptor (r2) of the lists that belong to the read-out in use, and the picture's window (rows, columns, first
 * row, first column). Where the picture is taller than the camera's normal one, this routine asks Sony's own lookup for the lists of the whole
 * sensor (number 0x8000, whose lists are never cut to a picture: bit 1 of the byte at 0x14) and passes those on. In every other case, or when the
 * camera has no such lists, everything goes on as before.
 *
 * Written out from the contributed bytes (a7rv-open-gate-test pull request 7, a6700-open-gate-test 26, zve10ii-open-gate-test 12): with each of those
 * bodies' places it assembles to exactly those (build_hotpixel.py --contributed).
 *   APSC   the five drive modes of the APS-C bodies: 0x820, 0x880, 0x8c0 and their twins with 0x10
 *   OLDER  the ZV-E10 II, whose code around the call is of an older kind
 */
    .syntax unified
    .thumb
    .text
    .global redirect
    .thumb_func
redirect:
#ifndef OLDER
    mov     r3, r5                          /* what stood here: the window for Sony's function */
#endif
    ldr.w   r12, [r6]                       /* the read-out's number; 0x2000 marks its cropped twin */
    bic     r12, r12, #0x2000
#ifdef APSC
    bic     r12, r12, #0x10
    cmp.w   r12, #0x820
    beq     1f
#endif
    cmp.w   r12, #0x880
    beq     1f
    cmp.w   r12, #0x8c0
    bne     9f
1:  ldr.w   r12, [r2]                       /* the camera has no list for it: nothing to correct */
    movw    lr, #0xffff
    cmp     r12, lr
    beq     9f
    ldrb.w  r12, [r2, #0x14]                /* already the whole sensor's */
    tst.w   r12, #2
    bne     9f
    ldrh.w  r12, [r3]                       /* no taller than the normal picture */
    movw    lr, #NORMAL_ROWS
    cmp     r12, lr
    bls     9f
    ldrh.w  lr, [r2, #0x1c]                 /* the lists fit the picture as it is */
    cmp     r12, lr
    beq     9f
    push    {r0, r1, r2, r3}
    sub     sp, #0x28
    movs    r0, #0
    movs    r1, #0
    strd    r0, r1, [sp]
    strd    r0, r1, [sp, #8]
    strd    r0, r1, [sp, #0x10]
    strd    r0, r1, [sp, #0x18]
    mov.w   r0, #0x8000                     /* the whole sensor, read out in the same direction (bits 5 and 6) */
    str     r0, [sp, #0x20]
    ldrb    r0, [r6, #4]
    and     r0, r0, #0x60
    orr     r0, r0, #0x10
#ifdef OLDER
    strh.w  r0, [sp, #0x24]
#else
    strb.w  r0, [sp, #0x24]
#endif
    mov     r0, sp
    add     r1, sp, #0x20
#ifdef OLDER
    ldr     r2, [r7, #0xc]
#else
    mov     r2, r9
#endif
    bl      sony_lookup
    ldrb.w  r12, [sp, #0x14]
    add.w   lr, sp, #0x28
    ldm.w   lr, {r0, r1, r2, r3}
    tst.w   r12, #2
    it      ne
    movne   r2, sp                          /* found: Sony's function gets our descriptor, which lies right at the stack's end */
    bl      sony_load
    add     sp, #0x38
    b.w     sony_next
9:  bl      sony_load
    b.w     sony_next
    .balign 4
