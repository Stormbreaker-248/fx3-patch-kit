// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// For the PC only (emu_core.py): the few library functions that Sony's code calls tens of thousands of times per clip, as machine code instead of Python.
// They do what the C++ library does in the "C" locale. emu_core.py holds the assembled bytes; `python -B emu_core.py` makes them again and compares.
        .text
// void *operator new(size_t n): the next free place of the heap (its address is the first word of the data area), 16 bytes between two pieces
        ldr     x9, heap
        ldr     x10, [x9]
        add     x11, x0, #0x1f
        and     x11, x11, #~15
        add     x11, x10, x11
        str     x11, [x9]
        mov     x0, x10
        ret                                     // +0x1c: also operator delete, which gives nothing back
heap:   .quad   0x72000000
        .balign 0x40
// +0x40, +0x50: std::use_facet<ctype>, <collate>: an address, filled in by emu_core.py
        ldr     x0, 1f
        ret
1:      .quad   0
        ldr     x0, 1f
        ret
1:      .quad   0
// +0x60: memmove(d, s, n), memcpy
        cbz     x2, 3f
        cmp     x0, x1
        b.hi    2f
        mov     x9, #0
1:      ldrb    w10, [x1, x9]
        strb    w10, [x0, x9]
        add     x9, x9, #1
        cmp     x9, x2
        b.ne    1b
        ret
2:      sub     x2, x2, #1
        ldrb    w10, [x1, x2]
        strb    w10, [x0, x2]
        cbnz    x2, 2b
3:      ret
        .balign 0x20
// +0xa0: std::string::_S_copy_chars(d, from, to)
        cmp     x1, x2
        b.eq    2f
1:      ldrb    w9, [x1], #1
        strb    w9, [x0], #1
        cmp     x1, x2
        b.ne    1b
2:      ret
        .balign 0x20
// +0xc0: std::ctype<char>::do_tolower(this, from, to)
        cmp     x1, x2
        b.eq    2f
1:      ldrb    w9, [x1]
        sub     w10, w9, #'A'
        cmp     w10, #25
        b.hi    3f
        add     w9, w9, #32
        strb    w9, [x1]
3:      add     x1, x1, #1
        cmp     x1, x2
        b.ne    1b
2:      mov     x0, x2
        ret
        .balign 0x20
// +0x100: std::string std::collate<char>::transform(this, from, to): the same text; up to 15 characters, longer ones go to the Python stand-in
        sub     x9, x2, x1
        add     x10, x8, #16
        cmp     x9, #15
        b.hi    3f
        stp     x10, x9, [x8]
        strb    wzr, [x10, x9]
1:      cbz     x9, 2f
        sub     x9, x9, #1
        ldrb    w11, [x1, x9]
        strb    w11, [x10, x9]
        b       1b
2:      ret
3:      ldr     x9, 4f
        br      x9
        .balign 8
4:      .quad   0                               // +0x138: the stand-in's address, filled in by emu_core.py
