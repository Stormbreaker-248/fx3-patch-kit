/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 *
 * hotpixel.S: the way into hotpixel.c, in place of the one call of Sony's copying routine.
 *
 * Only a list that our own step handed over is taken. That step (Maximapple's ddxbase) calls Sony's function with a descriptor on its own stack, so the
 * descriptor lies right where the stack was at that call: FRAME bytes above the function's own. Sony's caller has its descriptor elsewhere, and every
 * list of Sony's goes to Sony's routine, as before.
 */
    .syntax unified
    .thumb
    .text
    .global entry
    .thumb_func
entry:
#ifdef STUB                                             /* the call is not at a multiple of 4, so one word before it leads here: this does what stood there */
    ldr     r2, [r0, #4]
    ldr     r3, [r0, #0xc]
    mov     r0, r10
    stm.w   sp, {r5, r8, r9, r11}
    bl      1f
    b.w     sony_back
1:
#endif
    ldr.w   r12, [sp, #DESC * 4]
    sub.w   r12, r12, #FRAME
    cmp     sp, r12
    bne     2f
    cbz     r3, 2f                                      /* an empty list: Sony's routine has nothing to copy either */
    mov     r3, sp
    b.w     hotpixel
2:  b.w     sony_copy
    .balign 4
