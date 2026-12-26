// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 jeromykovatana (contributor; see NOTICE)
// Copyright (C) 2026 lynchseattle (contributor; see NOTICE)
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)
//
// clipinfo: open gate clips that say what they are.
//
// The camera's libmpr.so writes an MP4 file and, beside it and inside it, an XML text about the clip. With the kit's open gate steps the picture is open
// gate. Two things still tell another story: the XML says 2160 lines and 16:9, and the MP4's codec record says the level that belongs to other sizes.
// These three short routines put both right. Each one is entered from one call in Sony's code, does its work with registers that a call may change anyway,
// and then goes on to the function Sony's code wanted to call. No stack, no call, no lock, no loop.
//
// Where it comes from:
//   - jeromykovatana (zve1-open-gate-test pull request 10, fx30-open-gate-test pull request 30): the first to publish where the camera writes the size
//     and the aspect ratio and chooses the level, and that the aspect ratio can be left out;
//   - Maximapple (xml3x2, in nine kits): the place in the XML's set-up, the clip's real size taken from the parameter row that the encoder step
//     changed, and an XML without an aspect ratio;
//   - lynchseattle (xmlmeta_a7r5_v1 and codeclevel_a7r5_v1, a7rv-open-gate-test pull request 9): the row of XAVC S-I beside that of XAVC S / HS, a
//     level for HEVC too, and the check that Sony's own sizes keep their level;
//   - Arcane Lantern: one form for every size and body, the level copied from the stream itself, and entries that change one call each.
//
// The builder (build_clipinfo.py) links this text at the body's free place and gives these names their addresses in the body's own libmpr.so:
//   sony_layout  writes width, lines and aspect ratio into the XML              (x2: the layout; see below)
//   sony_sps     copies an H.264 SPS into the avcC record                       (x1: the record, x2: the parameter set)
//   sony_nal     copies an HEVC parameter set into the hvcC record              (x2: its bytes, w3: how many)
//   row_long     the size in the parameter row of XAVC S 4K (row 0; XAVC HS 4K has the same after every step): width | lines << 16
//   row_intra    the size in the parameter row of XAVC S-I 4K (row 9)
//
// Two forms, by how much room the body's free place has:
//   BY_ROW       the level routines ask the parameter row whether the open gate is on (needs 224 bytes)
//   without it   they go by the track's lines alone (168 bytes: the ZV-E10 II; without WITH_NAL 88 bytes: the A7S III). The answer is the same for every
//                size these bodies have. The one size it would miss is 6912 x 2880 with a step that changes the encoder's rows and not the track's size.
// Without WITH_NAL there is no HEVC routine. The builder then changes three words of Sony's own level function instead (build_clipinfo.py, level_words). It
// knows 1080, 2160 and 4320 lines. With the three words it gives the answer for 4320 (6.0) from 2816 lines on, and the one for 2160 (5.0 up to 29.97p) for
// any other number it does not know. That is the stream's own level for 3840 x 2560 and for 4224 x 2816, and Sony's own sizes keep theirs.

        .text
        .arch   armv8-a
        .globl  layout, sps, end
        .globl  _start
_start:

// Goes to \out unless the track is one of the camera's 4K formats recorded with the open gate on. x10 = the track's sample entry: +0xe its width, +0x10
// its lines (16 bits each).
        .macro  open_gate_only out
#ifdef BY_ROW
        ldr     w9, row_long
        lsr     w11, w9, #16
        cmp     w11, #2160
        b.ls    \out                            // the parameter row is Sony's own: no open gate, nothing to do for any clip
        ldur    w11, [x10, #0xe]                // the track's width | lines << 16
        cmp     w11, w9
        b.eq    2f                              // the open gate size
        movz    w9, #3840
        movk    w9, #2160, lsl #16
        cmp     w11, w9                         // or 3840 x 2160: a step that leaves the track's size alone, and XAVC S-I where only that stays 4K
        b.ne    \out                            // HD, DCI 4K, 8K, the proxy clip: Sony's own sizes keep Sony's level
2:
#else
        ldrh    w9, [x10, #0x10]
        sub     w9, w9, #2161
        cmp     w9, #2159
        b.hs    \out                            // up to 2160 lines, or Sony's 8K (4320 and more): Sony's level stays
#endif
        .endm

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 1. The XML's size. Instead of `bl sony_layout` in the XML's set-up, which runs once, when a recording starts.
//    x2  = the layout: +0 width (32 bits), +4 lines (32 bits), +8 "there is an aspect ratio" (a byte, then three unused ones), +0xc which one
//    x20 = the recording's settings: +0x3c is 1 when every frame is a key frame (XAVC S-I)
//    A size Sony records itself is left as it is: other widths, and 3840 wide with 2160 lines in the parameter row.
//    For an open gate size the aspect ratio is left out. Sony's own XML reader knows five texts only (4:3, 16:9, 256:135, 512:389, mixed) and refuses a
//    file with any other one; it takes an XML without the text, and 3840 x 2560 says 3:2 by itself.
layout:
        ldr     w10, [x2]
        cmp     w10, #3840
        b.ne    sony_layout                     // HD, DCI 4K, 8K, the proxy clip: none of ours
        ldrb    w11, [x20, #0x3c]
        ldr     w9, row_long
        cbz     w11, 1f
        ldr     w9, row_intra
1:      lsr     w11, w9, #16                    // the lines the encoder was asked for
        cmp     w11, #2160
        b.ls    sony_layout                     // Sony's own 4K
        strh    w9, [x2]                        // the width (it was 3840, so the upper half is zero already)
        stp     w11, wzr, [x2, #4]              // the lines, and no aspect ratio
        b       sony_layout

// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 2. The level in the avcC record (H.264: XAVC S, XAVC S-I). Instead of `bl sony_sps` in the function that adds an SPS to a track.
//    x1 = the avcC record: +3 the level     x2 = the parameter set: +8 its bytes     [x29, #0x40] = the track's sample entry
//    Sony works the level out from the lines and has no answer for more than 2160 (it takes 4.0). The stream's own SPS has the right one: its fourth byte.
sps:
        ldr     x10, [x29, #0x40]
#ifdef WITH_NAL
        open_gate_only sony_sps
#else
        ldrh    w9, [x10, #0x10]                // H.264 has no 8K here: one instruction less
        cmp     w9, #2160
        b.ls    sony_sps
#endif
        ldr     x9, [x2, #8]
        cbz     x9, sony_sps
        ldrb    w9, [x9, #3]                    // 67, profile, flags, LEVEL
        strb    w9, [x1, #3]
        b       sony_sps

#ifdef WITH_NAL
// ---------------------------------------------------------------------------------------------------------------------------------------------------
// 3. The level in the hvcC record (HEVC: XAVC HS). Instead of `bl sony_nal` in the function that adds a VPS, SPS or PPS to a track.
//    x2 = the parameter set's bytes, w3 = how many     [x29, #0x40] = the track's sample entry: +0x58 the hvcC record (+0x10 its level)
//    The level stands behind the profile's flags. Their many zeros are broken up by filling bytes (03), so it is byte 16 in the camera's 4:2:2 streams and
//    byte 17 in its 4:2:0 streams, whose byte 16 is a zero. A value that is no level of a 4K or larger picture is not copied.
nal:
        ldr     x10, [x29, #0x40]
        open_gate_only sony_nal
        cmp     w3, #18
        b.lo    sony_nal
        ldrb    w9, [x2]
        cmp     w9, #0x42                       // only an SPS has it here
        b.ne    sony_nal
        ldrb    w9, [x2, #16]
        cbnz    w9, 1f
        ldrb    w9, [x2, #17]
1:      sub     w11, w9, #120                   // level 4.0 ...
        cmp     w11, #66                        // ... to 6.2
        b.hi    sony_nal
        ldr     x10, [x10, #0x58]
        strb    w9, [x10, #0x10]
        b       sony_nal
#endif
end:
