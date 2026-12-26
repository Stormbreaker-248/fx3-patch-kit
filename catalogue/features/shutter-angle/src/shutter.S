// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// shutter.S: the shutter as an angle in movie mode.
//
// Maximapple's shutterangle3 (zve1-open-gate-test pull request 39, a7siii-open-gate-test pull request 24), which grew out of shutter_angle_zv_202 in
// OpenGate Studio by jeromykovatana (GPL-3.0). It is written out here from the contributed builder's bytes: with AS_CONTRIBUTED it assembles to exactly
// those on both cameras (build_shutter.py --contributed). WAS(...) marks an instruction that only the contributed form has, NOW(...) one that only ours
// has, and so do the #ifdef blocks. What is different and why:
//   1. it starts switched off;
//   2. it steps aside while Sony's Variable Shutter is On: the wheel, the screen and C1 are Sony's then;
//   3. the screen shows the angle only while the camera's shutter really is the one that belongs to it at the present frame rate, or a step is on its
//      way. After a change from a phone, from recalled settings or in another mode it shows Sony's number (fn_angle_holds);
//   4. a wheel turned quickly: the camera answers a step a moment later, so the next step counts from where the last one leads and not from the old
//      value, which ended some steps too far (fn_on_its_way);
//   5. every step of the wheel is an angle step on the ZV-E1 too, also those Sony's code marks with 1 (as in the A7S III form);
//   6. C1 stays Sony's in playback;
//   7. the frame rate is read without taking a lock, since the drawing code asks for it now, and the counters for tests are gone;
//   8. the frame rate comes from the settings that hold it. The contributed form took the S&Q rate from the place of a setting that has nothing to do with
//      it, and on the A7S III the movie's rate from the rate S&Q clips are recorded at; the two functions it hooked for a new rate were those settings'
//      too. XAVC S-I DCI 4K recorded at 24.00p has an S&Q rate of its own (fn_rate). And the menu does not use the same function as the S&Q screen: here
//      every function by which one of these settings can change is followed by a new pick (hook_way1 and on);
//   9. on the ZV-E1 the contributed form told the screen of a change by the function that sends a setting to the other processors. The one that says "this
//      setting has changed" is next to it; it is called with Sony's lock held, as Sony's code does it (fn_tell).
// build_shutter.py holds every setting, and the functions of 8 and 9, to Sony's own names and numbers in the camera's file.
//
// How it works. C1 switches it on and off in the movie modes in which the shutter is set by hand. The wheel then goes through ANGLES. For the angle and
// the frame rate the routine picks the nearest speed from Sony's own list of allowed speeds and asks Sony's own function for that many steps: the
// camera sets its shutter as it always does, and nothing is stored that it does not store anyway. After a change of the frame rate, the file format or the
// S&Q rate the speed is picked again. On the screen Sony draws the speed in a layer of its own; while an angle is shown that layer is switched off and
// the text goes through Sony's text widget.
//
// The addresses of Sony's functions come from build_shutter.py (places.toml), the numbers that differ between the cameras too:
//   NOTIFY                       the number of the model's "shutter" property
//   MOVIE_*, SQ_*                the exposure modes in which the shutter can be set by hand: S, M and Flexible Exposure Mode, for movies and S&Q
//   DCI_FORMAT, OWN_FORMAT       the File Format number of XAVC S-I DCI 4K, and the one that means "see the second word"
//   RATE_2400, RATE_OWN          the same two for a movie or recording frame rate: 24.00p, and "see the second word"
//   SECOND_WORD                  Sony keeps two words for a setting: the value in use, and this far on the one the person has chosen
//   FORMAT_ROW                   the movie's frame rates, and the recording rates of S&Q: one for each file format, this far apart
//   DCI_SQ_RATE                  from the S&Q rate to the second one
//   WAYS                         4 to 8: how many functions of Sony's can change the frame rate, sony_way1 and on
//   KEY_NONE                     what a key is when it has nothing to do any more
//   TEXT_ONE_PART, TEXT_BELT     the text "${v1}", a pattern with one part, for the text widget and for the touch belt
//   PARTS_IN_X21, TWO_KEYS       1: the formatter has the list of text parts in x21 (else at x19 + F_PARTS); the key's caller wants its x2 word set too
//   F_*                          the formatter's output (x19): its numerator (the denominator follows), the byte "Sony's layer draws it", the byte
//                                "a speed in between" of Variable Shutter, the list of text parts, and MARK: a byte nothing uses, by which the drawing
//                                code further on knows our text
//   V_*, L_*, U_*                the same MARK and Sony's own byte in the view, in the three live view widgets, and in the view's update
//   VIEW_KIND                    where a view of the movie screen says what it shows: 5 is the shutter
//   A6700                        that camera only. Its program is of an older form: no DCI 4K, and with it no 24.00p and no second S&Q rate, so the rate the
//                                clips are recorded at does not matter; one place for a phone or computer that asks for one speed, not two; the list of
//                                speeds packed into 32-bit words; no function that gives a part of a text (PARTS_COUNT: where the list says how many it
//                                has); and the touch belt's function keeps no registers
//
// The state lies in the zero rest of the last page of the program's own data, where nothing of Sony's is.

#define ANGLES          19
#define START_ANGLE     6               // 180 degrees
#define TEXT_BYTES      12
#define MARK            0x41
#define KEY_C1          0x02150000      // pressed; + 1 let go, + 2 repeated
#define TEXT_CENTRE     0x02066026
#define MOVIE           3               // sony_run_mode
#define WAY_MS          1000            // longer than the camera takes to answer a step
#ifdef A6700
#define FORMATS         6               // the file formats that have a movie frame rate, from number 5 on
#define RATES           7               // the movie frame rates
#define LIST_COUNT      0               // in what Sony's list of speeds gives: how many, and the first speed
#define LIST_FIRST      8
#else
#define FORMATS         7
#define RATES           9
#define LIST_COUNT      8
#define LIST_FIRST      0x158
#endif

// the state
#define S_MAGIC         0x00
#define S_ON            0x04
#define S_ANGLE         0x08            // number in ANGLES
#define S_BUSY          0x0c
#define S_FPS           0x10            // the frame rate (x 100) the last speed was picked for
#ifdef AS_CONTRIBUTED
#define S_WANT_N        0x14
#define S_WANT_D        0x18
#define S_SET_N         0x1c
#define S_SET_D         0x20
#define S_MODE_OK       0x24
#define S_PRESSES       0x28
#define S_STEPS         0x2c
#define S_KEY           0x30
#define S_DRAWN         0x34
#define WAS(...)        __VA_ARGS__
#define NOW(...)
#else
#define S_SENT          0x14            // when the last step was sent (ms)
#define S_SET           0x18            // the speed that was picked, as Sony's list has it: numerator << 32 | denominator
#define WAS(...)
#define NOW(...)        __VA_ARGS__
#endif

        .text
        .arch   armv8-a
        .globl  _start
        .globl  hook_step, hook_key, hook_text, hook_view, hook_live1, hook_live2, hook_live3, hook_update, hook_layer, hook_belt, end
_start:

        .macro  addr rd, what
        adrp    \rd, \what
        add     \rd, \rd, :lo12:\what
        .endm

        .macro  state rd
        adrp    \rd, our_state
#ifndef STATE_AT_PAGE
        add     \rd, \rd, :lo12:our_state
#endif
        .endm

        .macro  number rd, value                // as the contributed assembler puts it: the low half, then every other half that is not 0
        movz    \rd, #((\value) & 0xffff)
        .if     ((\value) >> 16) & 0xffff
        movk    \rd, #(((\value) >> 16) & 0xffff), lsl #16
        .endif
        .if     ((\value) >> 32) & 0xffff
        movk    \rd, #(((\value) >> 32) & 0xffff), lsl #32
        .endif
        .if     ((\value) >> 48) & 0xffff
        movk    \rd, #(((\value) >> 48) & 0xffff), lsl #48
        .endif
        .endm

        .macro  tell
#ifdef AS_CONTRIBUTED
        movz    w0, #NOTIFY
        bl      sony_notify
#else
        bl      fn_tell
#endif
        .endm

        .macro  first_part                      // x0 a list of text parts that is empty -> x0 its first part, in use from now on
#ifdef A6700
        movz    w1, #1                          // the list has one part now, and begins with it
        str     w1, [x0, #PARTS_COUNT]
#else
        movz    w1, #0
        bl      sony_text_part
#endif
        .endm

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// Tables
angles:                                         // thousandths of a degree
        .word   360000, 300000, 270000, 240000, 216000, 210000, 180000, 172800, 150000, 144000
        .word   120000, 90000, 86400, 72000, 45000, 30000, 22500, 11250, 5600
movie_rates:                                    // frames per second x 100, by Sony's number of the movie frame rate
#ifdef A6700
        .hword  5994, 5000, 2997, 2500, 2398, 11988, 10000
#elif defined(AS_CONTRIBUTED) || RATE_2400 == 8
        .hword  5994, 5000, 2997, 2500, 2398, 11988, 10000, 2398, 2400
#else
        .hword  5994, 5000, 2997, 2500, 2398, 11988, 10000, 2400, 2398
#endif
sq_rates:                                       // frames per second, by Sony's number of the S&Q frame rate
        .byte   240, 200, 120, 100, 60, 50, 30, 25, 15, 12, 8, 6, 4, 3, 2, 1
#ifndef A6700
NOW(dci_sq_rates:)                              // the same for the S&Q rate of XAVC S-I DCI 4K at 24.00p
NOW(    .byte   48, 24, 12, 6, 3, 2, 1)
#endif
        .balign 4
angle_texts:
        .macro  angle_text t:vararg
1:      .ascii  \t
        .ascii  "\302\260"                      // the degree sign
        .zero   TEXT_BYTES - (. - 1b)
        .endm
        angle_text "360"
        angle_text "300"
        angle_text "270"
        angle_text "240"
        angle_text "216"
        angle_text "210"
        angle_text "180"
        angle_text "172.8"
        angle_text "150"
        angle_text "144"
        angle_text "120"
        angle_text "90"
        angle_text "86.4"
        angle_text "72"
        angle_text "45"
        angle_text "30"
        angle_text "22.5"
        angle_text "11.25"
        angle_text "5.6"
        .balign 4

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// -> x0 the state, set up at the first call after the battery was in
fn_state:
        state   x0
        ldr     w1, [x0, #S_MAGIC]
        number  w2, MAGIC
        cmp     w1, w2
        b.eq    1f
        str     w2, [x0, #S_MAGIC]
WAS(    movz    w1, #1)
WAS(    str     w1, [x0, #S_ON])
NOW(    str     wzr, [x0, #S_ON])               // off until C1 is pressed
        movz    w1, #START_ANGLE
        str     w1, [x0, #S_ANGLE]
        str     wzr, [x0, #S_BUSY]
WAS(    str     wzr, [x0, #S_DRAWN])
NOW(    stp     xzr, xzr, [x0, #S_FPS])         // S_FPS, S_SENT, S_SET
1:      ret

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// -> w0 = 1: a movie or S&Q mode in which the shutter is set by hand. No lock: each value is one word that Sony's small functions give the place of.
fn_by_hand:
        stp     x29, x30, [sp, #-0x20]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        bl      sony_exposure_mode
        ldr     w19, [x0]
        bl      sony_flexible_shutter
        ldr     w20, [x0]

        cmp     w19, #MOVIE_S
        b.eq    3f
        cmp     w19, #MOVIE_M
        b.eq    3f
        cmp     w19, #SQ_S
        b.eq    3f
        cmp     w19, #SQ_M
        b.eq    3f
        cmp     w19, #MOVIE_FLEXIBLE
        b.eq    1f
        cmp     w19, #SQ_FLEXIBLE
        b.ne    2f
1:      cmp     w20, #1                         // Flexible Exposure Mode with the shutter on manual
        b.eq    3f

2:      movz    w0, #0
        b       4f
3:
#ifndef AS_CONTRIBUTED
        bl      sony_variable_shutter           // 0: On. Sony steps through its own fine speeds then
        ldr     w0, [x0]
        cbz     w0, 4f
#endif
        movz    w0, #1
4:
#ifdef AS_CONTRIBUTED
        state   x1
        str     w0, [x1, #S_MODE_OK]
#endif
        ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x20
        ret

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// -> w0 the frame rate x 100: of the movie format in use, or in S&Q the rate the sensor is read at
#ifdef AS_CONTRIBUTED
fn_rate:
        stp     x29, x30, [sp, #-0x40]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        stp     x21, x22, [sp, #0x20]
        add     x19, x29, #0x30
        mov     x0, x19
        bl      sony_lock
        bl      sony_exposure_mode
        ldr     w20, [x0]
        bl      sony_file_format
        ldr     w21, [x0]
        cmp     w21, #OWN_FORMAT
        b.ne    1f
        bl      sony_file_format_2
        ldr     w21, [x0]
1:
        mov     x0, x19
        bl      sony_unlock

        mov     w0, w20
        bl      sony_is_sq
        tst     w0, #0xff
        b.eq    4f

        mov     x0, x19
        bl      sony_lock
        bl      sony_sq_rate
#if DCI_FORMAT == 12
        cmp     w21, #DCI_FORMAT
        b.ne    2f
        add     x0, x0, #0x28
2:
#endif
        ldr     w20, [x0]
        cmp     w20, #16
        b.ne    3f
        ldr     w20, [x0, #8]
3:
        mov     x0, x19
        bl      sony_unlock
        cmp     w20, #15
        b.hi    7f
        adr     x1, sq_rates
        ldrb    w0, [x1, w20, uxtw]
        movz    w1, #100
        mul     w0, w0, w1
        b       8f

4:      sub     w21, w21, #5
#if DCI_FORMAT == 12
        cmp     w21, #7
        b.hi    7f
        cmp     w21, #6
        b.eq    7f
        cmp     w21, #7
        b.ne    5f
        movz    w21, #6
5:
#else
        cmp     w21, #6
        b.hi    7f
#endif
        mov     x0, x19
        bl      sony_lock
        bl      sony_movie_rates
        movz    w1, #0x28
        mul     w1, w21, w1
        add     x0, x0, w1, uxtw
        ldr     w20, [x0]
        cmp     w20, #7
        b.ne    6f
        ldr     w20, [x0, #8]
6:
        mov     x0, x19
        bl      sony_unlock
        cmp     w20, #8
        b.hi    7f
        adr     x1, movie_rates
        ldrh    w0, [x1, w20, uxtw #1]
        b       8f

7:      movz    w0, #2398
8:      ldp     x21, x22, [sp, #0x20]
        ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x40
        ret
#else
fn_rate:
        stp     x29, x30, [sp, #-0x20]!
        mov     x29, sp
        str     x19, [sp, #0x10]
        bl      sony_file_format
        mov     w1, #OWN_FORMAT
        bl      fn_value
        mov     w19, w0
        bl      sony_exposure_mode
        ldr     w0, [x0]
        bl      sony_is_sq
        tst     w0, #0xff
        b.eq    3f

#ifndef A6700
        cmp     w19, #DCI_FORMAT                // S&Q: Sony's menu has two rates. The second counts for XAVC S-I DCI 4K recorded at 24.00p
        b.ne    1f
        bl      sony_sq_rec_rates               // the rate the clips are recorded at
        add     x0, x0, #6 * FORMAT_ROW
        mov     w1, #RATE_OWN
        bl      fn_value
        cmp     w0, #RATE_2400
        b.ne    1f
        bl      sony_sq_rate
        add     x0, x0, #DCI_SQ_RATE
        mov     w1, #7
        bl      fn_value
        adr     x1, dci_sq_rates
        cmp     w0, #7
        b.lo    2f
        b       5f
#endif
1:      bl      sony_sq_rate                    // the first counts for everything else
        mov     w1, #16
        bl      fn_value
        adr     x1, sq_rates
        cmp     w0, #16
        b.hs    5f
2:      ldrb    w0, [x1, w0, uxtw]
        mov     w1, #100
        mul     w0, w0, w1
        b       6f

3:      sub     w19, w19, #5                    // the movie: a rate for each file format from number 5 on
#if DCI_FORMAT == 12                            // number 11 means "see the second word" there, and has none
        cmp     w19, #6
        b.eq    5f
        cmp     w19, #7
        b.ne    4f
        mov     w19, #6
4:
#endif
        cmp     w19, #FORMATS - 1
        b.hi    5f
        bl      sony_movie_rates
        mov     w1, #FORMAT_ROW
        mul     w1, w19, w1
        add     x0, x0, w1, uxtw
        mov     w1, #RATE_OWN
        bl      fn_value
        adr     x1, movie_rates
        cmp     w0, #RATES - 1
        b.hi    5f
        ldrh    w0, [x1, w0, uxtw #1]
        b       6f
5:      mov     w0, #2398                       // a number no menu of the camera gives
6:      ldr     x19, [sp, #0x10]
        ldp     x29, x30, [sp], #0x20
        ret

// x0 the place of a setting's value in use, w1 the number that means "see the second word" -> w0 the value
fn_value:
        ldr     w2, [x0]
        cmp     w2, w1
        b.ne    1f
        ldr     w2, [x0, #SECOND_WORD]
1:      mov     w0, w2
        ret
#endif

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// Picks the speed for the angle and the frame rate and asks the camera to go there
fn_pick:
        stp     x29, x30, [sp, #-0x70]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        stp     x21, x22, [sp, #0x20]
        stp     x23, x24, [sp, #0x30]
        stp     x25, x26, [sp, #0x40]
        stp     x27, x28, [sp, #0x50]
        sub     sp, sp, #0x490                  // Sony's list takes 0x440 bytes

        bl      fn_state
        mov     x19, x0
        ldr     w0, [x19, #S_BUSY]
        cbnz    w0, pick_ret
        ldr     w0, [x19, #S_ON]
        cbz     w0, pick_ret

        bl      fn_by_hand
        cbz     w0, pick_ret

        movz    w0, #1
        str     w0, [x19, #S_BUSY]

        bl      fn_rate
        mov     w20, w0
        str     w20, [x19, #S_FPS]
        ldr     w21, [x19, #S_ANGLE]
        cmp     w21, #ANGLES - 1
        b.ls    1f
        movz    w21, #START_ANGLE
        str     w21, [x19, #S_ANGLE]
1:      adr     x0, angles
        ldr     w21, [x0, w21, uxtw #2]         // the speed wanted is x21 / x22 seconds
        movz    w0, #3600
        umull   x22, w20, w0

WAS(    lsr     x0, x21, #1)
WAS(    add     x0, x22, x0)
WAS(    udiv    x0, x0, x21)
WAS(    movz    w1, #1)
WAS(    str     w1, [x19, #S_WANT_N])
WAS(    str     w0, [x19, #S_WANT_D])

        add     x20, sp, #0x470                 // the camera's shutter now, and the slowest and fastest one allowed
        mov     x0, x20
        bl      sony_lock
        bl      sony_shutter
        ldp     x2, x3, [x0]
        str     x2, [sp, #0x440]
        str     x3, [sp, #0x448]
        ldp     x4, x5, [x0, #0x10]
        str     x4, [sp, #0x450]
        str     x5, [sp, #0x458]
        ldr     w23, [x0]
        ldr     w24, [x0, #4]
        bl      sony_step_size
        ldr     w25, [x0]
        bl      sony_speed_limit
        ldr     w26, [x0]
        mov     x0, x20
        bl      sony_unlock

        movz    x27, #0                         // the same as the list has it: 1/x, and from 0.4 s on in tenths of a second
        number  w0, 0xffff
        cmp     w23, w0
        b.eq    3f
        add     w0, w23, w23, lsl #1
        cmp     w0, w24
        b.hi    2f
        lsl     x0, x23, #32
        add     x27, x24, x0
        b       3f
2:      movz    w0, #10
        umull   x0, w23, w0
        udiv    x0, x0, x24
        lsl     x0, x0, #32
        add     x27, x0, #10
3:
#ifndef AS_CONTRIBUTED
        bl      fn_on_its_way                   // the last step has not arrived yet: count from where it leads
        cbz     w0, 4f
        ldr     x0, [x19, #S_SET]
        cbz     x0, 4f
        mov     x27, x0
4:
#endif

#ifndef A6700
        movz    w3, #0                          // no 1/24, 1/48 and 1/96: the list has them for two cinema rates, the camera's shutter skips them
        movz    w4, #0
#endif
        mov     w1, w25
        mov     w2, w26
        mov     x8, sp
        add     x0, sp, #0x440
        bl      sony_speed_list                 // how many there are, and the speeds from slow to fast, one step apart

        ldr     x20, [sp, #LIST_COUNT]
        cbz     x20, pick_none
        add     x23, sp, #LIST_FIRST
        movz    x24, #0
        number  w25, 0xffffffff                 // the camera's speed in the list
        movz    w26, #0                         // the nearest one to the speed wanted
        number  x10, 0x7fffffffffffffff
        movz    x11, #10000
        number  x12, 0x7fffffffffffffff
        number  w13, 0xffffffff                 // the nearest one to the camera's speed
        lsr     x14, x27, #32
        mov     w15, w27
NOW(    mov     x9, #0)

pick_loop:
#ifdef A6700
        ldr     w1, [x23, x24, lsl #2]          // numerator << 16 | denominator
        lsr     w0, w1, #16
        sub     w1, w1, w0, lsl #16
        add     x0, x1, x0, lsl #32
#else
        ldr     x0, [x23, x24, lsl #3]
#endif
        cmp     x0, x27
        b.ne    1f
        mov     w25, w24
1:      lsr     x1, x0, #32
        mov     w2, w0
        mul     x3, x1, x22                     // how far off as a ratio, larger over smaller, x 10000
        mul     x4, x2, x21
        cbz     x3, 3f
        cbz     x4, 3f
        cmp     x3, x4
        csel    x5, x3, x4, hs
        csel    x6, x4, x3, hs
        mul     x5, x5, x11
        udiv    x5, x5, x6
        cmp     x5, x10
        b.hs    2f
        mov     x10, x5
        mov     w26, w24
WAS(    str     w1, [x19, #S_SET_N])
WAS(    str     w2, [x19, #S_SET_D])
NOW(    mov     x9, x0)

2:      mul     x3, x1, x15
        mul     x4, x2, x14
        cbz     x3, 3f
        cbz     x4, 3f
        cmp     x3, x4
        csel    x5, x3, x4, hs
        csel    x6, x4, x3, hs
        mul     x5, x5, x11
        udiv    x5, x5, x6
        cmp     x5, x12
        b.hs    3f
        mov     x12, x5
        mov     w13, w24

3:      add     x24, x24, #1
        cmp     x24, x20
        b.lo    pick_loop

        cmp     w25, #0
        b.ge    4f
        mov     w25, w13
        cmp     w25, #0
        b.lt    pick_none
4:
NOW(    str     x9, [x19, #S_SET])
        sub     w1, w26, w25
        cbz     w1, pick_tell
        mov     x20, x1
#ifndef AS_CONTRIBUTED
        bl      fn_now
        str     w0, [x19, #S_SENT]
#endif
        add     x28, sp, #0x460
        str     xzr, [sp, #0x460]
        mov     x0, x28
        bl      sony_control_lock
        mov     x0, x28
        mov     w1, w20
        movz    w2, #0
        bl      step_as_sony
        mov     x0, x28
        bl      sony_control_unlock

WAS(    ldr     w0, [x19, #S_STEPS])
WAS(    add     w0, w0, #1)
WAS(    str     w0, [x19, #S_STEPS])

pick_tell:
        tell                                    // the screen is drawn again
        str     wzr, [x19, #S_BUSY]
pick_ret:
        add     sp, sp, #0x490
        ldp     x19, x20, [sp, #0x10]
        ldp     x21, x22, [sp, #0x20]
        ldp     x23, x24, [sp, #0x30]
        ldp     x25, x26, [sp, #0x40]
        ldp     x27, x28, [sp, #0x50]
        ldp     x29, x30, [sp], #0x70
        ret
#ifdef AS_CONTRIBUTED
        .equ    pick_none, pick_tell
#else
pick_none:                                      // no list, or a shutter without a time (bulb): there is no speed for the angle, and the screen shows none
        str     xzr, [x19, #S_SET]
        b       pick_tell
#endif

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 1. Sony's "so many steps of the shutter" (x0 a lock, w1 how many, w2 the kind): the wheel. Three callers ask for one speed and not for steps, and keep
//    what they had: a list in a menu, and two for a phone or computer (on the A6700 one).
step_as_sony:
        stp     x29, x30, [sp, #-0x70]!
        b       sony_step + 4

hook_step:
#if defined(AS_CONTRIBUTED) && !TWO_KEYS        // on the ZV-E1 only
        cbnz    w2, step_as_sony
#endif
        addr    x9, sony_back_menu
        cmp     x30, x9
        b.eq    step_as_sony
        addr    x9, sony_back_remote1
        cmp     x30, x9
        b.eq    step_as_sony
#ifndef A6700
        addr    x9, sony_back_remote2
        cmp     x30, x9
        b.eq    step_as_sony
#endif

        state   x9
        ldr     w10, [x9, #S_MAGIC]
        number  w11, MAGIC
        cmp     w10, w11
        b.ne    1f
        ldr     w10, [x9, #S_BUSY]
        cbnz    w10, step_as_sony
        ldr     w10, [x9, #S_ON]
        cbz     w10, step_as_sony

1:      stp     x29, x30, [sp, #-0x30]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        str     w2, [sp, #0x20]
        mov     x19, x0
        mov     w20, w1

        bl      fn_state
        ldr     w1, [x0, #S_BUSY]
        cbnz    w1, step_through
        ldr     w1, [x0, #S_ON]
        cbz     w1, step_through
        bl      fn_by_hand
        cbz     w0, step_through

        bl      fn_state
        ldr     w2, [x0, #S_ANGLE]
        cmp     w2, #ANGLES - 1
        b.ls    2f
        movz    w2, #START_ANGLE
2:      cmp     w20, #0
        b.lt    4f
        cmp     w20, #ANGLES - 1
        b.ls    3f
        movz    w20, #ANGLES - 1
3:      add     w2, w2, w20
        cmp     w2, #ANGLES - 1
        b.ls    7f
        movz    w2, #ANGLES - 1
        b       7f

4:      sub     w20, wzr, w20
        cmp     w20, #ANGLES - 1
        b.ls    5f
        movz    w20, #ANGLES - 1
5:      cmp     w2, w20
        b.lo    6f
        sub     w2, w2, w20
        b       7f
6:      movz    w2, #0

7:      str     w2, [x0, #S_ANGLE]
        bl      fn_pick
        movz    w0, #1
        ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x30
        ret

step_through:
        mov     x0, x19
        mov     w1, w20
        ldr     w2, [sp, #0x20]
        ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x30
        b       step_as_sony

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 2. Sony's functions by which the frame rate can change: a new movie frame rate, file format, S&Q rate or recording rate of S&Q, each from the menu and from
//    wherever else it can be set. First Sony's work, then the speed for the angle is picked again. None of them gives an answer.
#ifndef AS_CONTRIBUTED
        .macro  way n
        .globl  hook_way\n
way\n\()_as_sony:
        stp     x29, x30, [sp, #-0x60]!
        b       sony_way\n + 4

hook_way\n:
        stp     x29, x30, [sp, #-0x10]!
        mov     x29, sp
        bl      way\n\()_as_sony
        b       pick_again
        .endm
        way     1
        way     2
        way     3
        way     4
#if WAYS > 4
        way     5
        way     6
        way     7
#endif
#if WAYS > 7
        way     8
#endif

pick_again:
        bl      fn_pick                         // it does nothing while the angle is off
        ldp     x29, x30, [sp], #0x10
        ret
#else
        .macro  then_pick what, sony, frame
\what\()_as_sony:
        stp     x29, x30, [sp, #-\frame]!
        b       \sony + 4

hook_\what:
        stp     x29, x30, [sp, #-0x20]!
        mov     x29, sp
        bl      \what\()_as_sony
        .ifc    \what, sq_rate
        str     w0, [sp, #0x10]
        .endif
        bl      fn_state
        ldr     w0, [x0, #S_ON]
        cbz     w0, 1f
        bl      fn_pick
1:
        .ifc    \what, sq_rate
        ldr     w0, [sp, #0x10]
        .endif
        ldp     x29, x30, [sp], #0x20
        ret
        .endm
        then_pick movie_rate, sony_set_movie_rate, 0x60
        then_pick format, sony_set_format, 0x60
        then_pick sq_rate, sony_set_sq_rate, 0x70
#endif

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 3. The call that turns a key into the function it is set to (x1: the key; x2 with TWO_KEYS: the function it had). C1 is taken here.
hook_key:
        ldr     w9, [x1]
        number  w10, KEY_C1
        sub     w11, w9, w10
        cmp     w11, #2
        b.hi    key_as_sony

        stp     x29, x30, [sp, #-0x40]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        stp     x21, x22, [sp, #0x20]
        str     w4, [sp, #0x30]
        str     w11, [sp, #0x34]
        mov     x19, x0
        mov     x20, x1
        mov     x21, x2
        mov     x22, x3

        bl      fn_by_hand
        cbz     w0, key_through
#ifndef AS_CONTRIBUTED
        bl      sony_run_mode                   // playback has a word of its own here; the exposure mode stays what it was
        ldr     w0, [x0]
        cmp     w0, #MOVIE
        b.ne    key_through
#endif

        ldr     w11, [sp, #0x34]
        cbnz    w11, key_taken                  // let go, or repeated

        bl      fn_state
WAS(    number  w3, KEY_C1)
WAS(    str     w3, [x0, #S_KEY])
        ldr     w1, [x0, #S_ON]
        eor     w1, w1, #1
        str     w1, [x0, #S_ON]
WAS(    ldr     w2, [x0, #S_PRESSES])
WAS(    add     w2, w2, #1)
WAS(    str     w2, [x0, #S_PRESSES])
        cbz     w1, 1f
        bl      fn_pick
        b       key_taken

1:      tell

key_taken:
        number  w1, KEY_NONE
        str     w1, [x20]
#if TWO_KEYS
        str     w1, [x21]
#endif
        ldp     x21, x22, [sp, #0x20]
        ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x40
        ret

key_through:
        mov     x0, x19
        mov     x1, x20
        mov     x2, x21
        mov     x3, x22
        ldr     w4, [sp, #0x30]
        ldp     x21, x22, [sp, #0x20]
        ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x40
key_as_sony:
        b       sony_key

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 4. Sony's formatter for the shutter on the screen, where it has filled in the speed (x19: its output) and is about to make the text parts. No lock here.
hook_text:
        stp     x29, x30, [sp, #-0x20]!
        mov     x29, sp
        str     x20, [sp, #0x10]

        strb    wzr, [x19, #F_MARK]
        bl      fn_state
        mov     x20, x0
WAS(    ldr     w0, [x20, #S_ON])
WAS(    cbz     w0, text_as_sony)
WAS(    bl      fn_by_hand)
NOW(    ldp     w0, w1, [x19, #F_SPEED])
NOW(    bl      fn_angle_holds)
        cbz     w0, text_as_sony

        ldr     w1, [x20, #S_ANGLE]
        cmp     w1, #ANGLES - 1
        b.ls    1f
        movz    w1, #START_ANGLE
1:      adr     x2, angle_texts
        movz    w3, #TEXT_BYTES
        mul     w1, w1, w3
        add     x20, x2, w1, uxtw

#if PARTS_IN_X21
        mov     x0, x21
#else
        add     x0, x19, #F_PARTS
#endif
        first_part
        mov     x1, x20
        bl      sony_part_is_text

#ifdef AS_CONTRIBUTED
        state   x20
        ldr     w0, [x20, #S_DRAWN]
        add     w0, w0, #1
        str     w0, [x20, #S_DRAWN]
#endif

        strb    wzr, [x19, #F_LAYER]            // not Sony's own layer: the text widget
        movz    w0, #MARK
        strb    w0, [x19, #F_MARK]

        ldr     x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x20
        b       sony_text_end

text_as_sony:
        ldr     x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x20
        ldrb    w0, [x19, #F_BETWEEN]
        b       sony_text + 4

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 5. The view of the movie screen picks the text's pattern (x20: the view, x19: the text widget's settings in it)
hook_view:
        ldrb    w0, [x20, #V_MARK]
        cmp     w0, #MARK
        b.ne    2f
        number  w1, TEXT_CENTRE
        str     w1, [x19, #0x4c]
        ldr     w1, [x20, #0x294]               // where the box is: held upright it is wider
        cmp     w1, #480
        b.hs    1f
        movz    w1, #94
        str     w1, [x19, #0x20]
1:      movz    w0, #(TEXT_ONE_PART & 0xffff)   // Sony's code adds the upper half
        b       sony_view_go_on
2:      ldrb    w0, [x20, #V_BETWEEN]
        b       sony_view + 4

// 6. The same choice in the three live view widgets
        .macro  live n
hook_live\n:
        ldrb    w0, [x29, #L_MARK]
        cmp     w0, #MARK
        b.ne    1f
        movz    w0, #(TEXT_ONE_PART & 0xffff)
        b       sony_live\n\()_go_on
1:      ldrb    w0, [x29, #L_BETWEEN]
        b       sony_live\n + 4
        .endm
        live    1
        live    2
        live    3

// 7. The view's update: a view that shows nothing hides its text widget too
hook_update:
        ldrb    w0, [x19, #0x2a4]
        cbz     w0, 1f
        ldrb    w0, [x19, #U_LAYER]
        cbz     w0, 2f
1:      add     x0, x19, #U_WIDGET
        movz    w1, #3
        bl      sony_set_widget_mode
        b       sony_update_end
2:      b       sony_update_draw

// 8. Two calls that ask in which mode the view's widget is; Sony's layer draws unless the answer is 3
hook_layer:
        ldr     w9, [x0, #VIEW_KIND]
        cmp     w9, #5
        b.ne    1f
        ldrb    w9, [x0, #V_MARK]
        cmp     w9, #MARK
        b.ne    1f
        movz    w0, #3
        ret
1:      b       sony_widget_mode

// ---------------------------------------------------------------------------------------------------------------------------------------------------
        .macro  belt_kept
#ifdef A6700
        ldr     x21, [sp, #0x20]
        ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x30
#endif
        .endm
// 9. The touch belt's value (x1: its text, x3 = x20: the speed; Sony's code has saved x19 to x22, but not on the A6700)
hook_belt:
        ldr     w4, [x3]
        cbz     w4, 2f
#ifdef A6700
        stp     x29, x30, [sp, #-0x30]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        str     x21, [sp, #0x20]
        mov     x20, x3
#endif
        mov     x19, x1
WAS(    bl      fn_state)
WAS(    ldr     w0, [x0, #S_ON])
WAS(    cbz     w0, 3f)
WAS(    bl      fn_by_hand)
NOW(    ldp     w0, w1, [x20])
NOW(    bl      fn_angle_holds)
        cbz     w0, 3f
        bl      fn_state
        ldr     w1, [x0, #S_ANGLE]
        cmp     w1, #ANGLES - 1
        b.ls    1f
        movz    w1, #START_ANGLE
1:      adr     x2, angle_texts
        movz    w3, #TEXT_BYTES
        mul     w1, w1, w3
        add     x21, x2, w1, uxtw
        number  w2, TEXT_BELT
        str     w2, [x19, #0x30]
        add     x0, x19, #0x58
        bl      sony_clear_parts
        add     x0, x19, #0x58
        first_part
        mov     x1, x21
        bl      sony_part_is_text
        belt_kept
2:      b       sony_belt_end
3:      mov     x1, x19
        mov     x3, x20
        belt_kept
        ldr     w4, [x3]
        b       sony_belt + 4

#ifndef AS_CONTRIBUTED
// ---------------------------------------------------------------------------------------------------------------------------------------------------
// w0 / w1 = the camera's shutter -> w0 = 1: the screen may show the angle
fn_angle_holds:
        stp     x29, x30, [sp, #-0x20]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        add     w2, w0, w0, lsl #1              // as fn_pick has it
        cmp     w2, w1
        b.hi    1f
        add     x19, x1, x0, lsl #32
        b       2f
1:      mov     w2, #10
        umull   x0, w0, w2
        udiv    x0, x0, x1
        lsl     x0, x0, #32
        add     x19, x0, #10
2:      bl      fn_state
        mov     x20, x0
        ldr     w0, [x20, #S_ON]
        cbz     w0, 4f
        bl      fn_by_hand
        cbz     w0, 4f
        bl      fn_rate
        ldr     w1, [x20, #S_FPS]
        cmp     w0, w1                          // the speed was picked for another frame rate
        b.ne    3f
        ldr     x0, [x20, #S_SET]
        cbz     x0, 4f                          // no speed was picked
        cmp     x0, x19
        mov     w0, #1
        b.eq    4f
        bl      fn_on_its_way
        b       4f
3:      mov     w0, #0
4:      ldp     x19, x20, [sp, #0x10]
        ldp     x29, x30, [sp], #0x20
        ret

// -> w0 = 1: a step was sent just now, the camera's answer may still be to come
fn_on_its_way:
        stp     x29, x30, [sp, #-0x10]!
        mov     x29, sp
        bl      fn_now
        state   x1
        ldr     w1, [x1, #S_SENT]
        sub     w0, w0, w1
        cmp     w0, #WAY_MS
        cset    w0, lo
        ldp     x29, x30, [sp], #0x10
        ret

// Says that the shutter's setting has changed: whatever shows it on the screen is drawn again
fn_tell:
        stp     x29, x30, [sp, #-0x20]!
        mov     x29, sp
        add     x0, sp, #0x10
        bl      sony_lock
        movz    w0, #NOTIFY
        bl      sony_notify
        add     x0, sp, #0x10
        bl      sony_unlock
        ldp     x29, x30, [sp], #0x20
        ret

// -> w0 the camera's running time in milliseconds (its lower 32 bits)
fn_now:
        stp     x29, x30, [sp, #-0x20]!
        mov     x29, sp
        add     x8, sp, #0x10                   // Sony's function puts its answer there
        bl      sony_msec_now
        ldr     w0, [sp, #0x10]
        ldp     x29, x30, [sp], #0x20
        ret
#endif
end:
