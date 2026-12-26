// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
/*
 * al_keptlog.c: a READ-ONLY library of the Arcane Lantern Patch Kit app. It copies the log that the camera core keeps over a restart,
 * so that the app can say whether the camera restarted by itself, and why. It writes nothing but its own result file on the RAM disk.
 * It is not a part of the start-up loader and shares no file with it.
 *
 * How it runs: the camera's service mode loads the library inside the camera application (im.elf); its constructor runs once and
 * returns, and the app then deletes the library.
 *
 * What it reads: the camera core (the image processor's own computer) keeps a text log of 128 KB at 0xe0000 of its own memory. A crash
 * writes a record into it before the restart. The copy goes the way of the USB kits' own read of this log (their read library's
 * level 10): one 4 KB part at a time, through a buffer from the camera's own allocator, by the camera's own copy function, 32 copies
 * with direction 0 (camera core to buffer) and no other.
 *
 * What it calls: three functions of the camera's own libsencore.so, dmm_alloc, dmm_free and sen_dma_transfer, and the system calls
 * openat, close, read, write, geteuid, mmap and munmap. It makes no ioctl of its own. The buffer is mapped for reading only.
 *
 * What stops it, always with a line that says why, and always with its buffer given back:
 *   - its result file is there already: another run of it, or a report nobody has fetched yet. Then it does nothing at all, and leaves
 *     that file as it is;
 *   - /version.txt is not one of the cameras and firmware this was checked for (bodies.json);
 *   - one of the three functions is not found (they are weak symbols, so a missing one is seen here and does not stop the loading);
 *   - no buffer, or one whose address is not inside the camera's memory; /dev/mem cannot be opened or mapped;
 *   - the log's mark (GOLK) is not at its start: then the camera core keeps no log there, and nothing more is read;
 *   - a copy fails: then none of the log is handed on.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

/* Made by build.py from bodies.json: AK_KNOWN, the texts of /version.txt this library was checked for. */
#include "known.h"
#ifndef AK_VERSION
#define AK_VERSION "unset"
#endif
#ifndef AK_BUILD_ID
#define AK_BUILD_ID "unset"
#endif

#define RESULT "/tmp_wbshd/readcheck_result.txt"
#define LOG_AT 0xE0000u                 /* klog_addr and klog_size of every listed camera's own start-up configuration (recipe.py) */
#define LOG_BYTES 0x20000u
#define PART 4096u
#define RAM_LO 0x400000000UL            /* the main processor's memory: the buffer's address must lie inside it */
#define RAM_HI 0x500000000UL

#define NR_openat 56
#define NR_close 57
#define NR_read 63
#define NR_write 64
#define NR_geteuid 175
#define NR_munmap 215
#define NR_mmap 222
#define AT_FDCWD (-100)
#define O_RDONLY 0
#define O_WRONLY 1
#define O_CREAT 0100
#define O_EXCL 0200
#define O_SYNC 04010000
#define PROT_READ 1
#define MAP_SHARED 1

/* Always inline: every call site then holds its own constant system-call number, which build.py reads back from the built file. */
__attribute__((always_inline)) static inline i64 sc(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f)
{
    register i64 x8 __asm__("x8") = n;
    register i64 x0 __asm__("x0") = a;
    register i64 x1 __asm__("x1") = b;
    register i64 x2 __asm__("x2") = c;
    register i64 x3 __asm__("x3") = d;
    register i64 x4 __asm__("x4") = e;
    register i64 x5 __asm__("x5") = f;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}

/* The camera's own functions, from its libsencore.so, which the camera application holds already. Weak: one that is not there is 0 here. */
#define CAMERAS __attribute__((weak, visibility("default")))
extern CAMERAS u64 cam_dmm_alloc(u32 size, u32 *handle) __asm__("_Z9dmm_allocjPj");       /* the buffer's physical address, 0 = none */
extern CAMERAS u64 cam_dmm_free(u32 handle) __asm__("_Z8dmm_freej");
extern CAMERAS u32 cam_transfer(u32 dir, u64 src, u64 dst, u32 size) __asm__("sen_dma_transfer");     /* 0 = done */

/* The result, made here whole and written once at the end: a few lines, the log's 131,072 bytes, a few lines. */
static u8 out[LOG_BYTES + 4096u];
static u64 n;

static void byte(u8 b) { if (n < sizeof out) out[n++] = b; }
static void put(const char *s) { while (*s) byte((u8)*s++); }
static void putu(u64 v) { u8 t[20]; u32 k = 0; do t[k++] = (u8)('0' + v % 10); while (v /= 10); while (k) byte(t[--k]); }
static void putd(i64 v) { if (v < 0) { put("-"); putu((u64)-v); } else putu((u64)v); }

/* Whether /version.txt, whole, is one of the texts in AK_KNOWN. It goes into the result either way, so that the app knows the camera. */
static int known_camera(void)
{
    static const char known[][24] = AK_KNOWN;
    static u8 text[64];
    i64 fd = sc(NR_openat, AT_FDCWD, (i64) "/version.txt", O_RDONLY, 0, 0, 0), len = -1;
    if (fd >= 0) {
        len = sc(NR_read, fd, (i64)text, sizeof text, 0, 0, 0);
        sc(NR_close, fd, 0, 0, 0, 0, 0);
    }
    put("/version.txt: ");
    if (len < 0) { put("cannot be read ("); putd(fd < 0 ? fd : len); put(")\n"); }
    else {
        for (i64 i = 0; i < len; i++) byte(text[i] > ' ' && text[i] < 127 ? text[i] : '?');
        put("\n");
        for (u32 k = 0; k < sizeof known / sizeof known[0]; k++) {
            i64 i = 0;
            while (i < len && known[k][i] && (u8)known[k][i] == text[i]) i++;
            if (i == len && !known[k][i]) return 1;
        }
    }
    put("NOT DONE: this library was not checked for this camera's software; nothing was read\n");
    return 0;
}

/* The copies: part after part into the buffer, and from there into the result. 0 = every part; else the line that says why not is put. */
static void copy_parts(u64 phys, const volatile u64 *buffer)
{
    u64 before = n;
    put("== camera core log "); putu(LOG_BYTES); put(" bytes follow\n");
    for (u32 at = 0; at < LOG_BYTES; at += PART) {
        /* THE ONLY COPY THIS LIBRARY ASKS FOR: one part of the log, direction 0, from the camera core into the buffer */
        u32 r = cam_transfer(0, (u64)LOG_AT + at, phys, PART);
        if (r) {
            n = before;                                    /* no part of the log is handed on */
            put("NOT DONE: the camera's copy function failed ("); putd((i64)(int)r); put(") at part "); putu(at / PART + 1); put(" of ");
            putu(LOG_BYTES / PART); put("; the log was not read\n");
            return;
        }
        if (!at && (u32)buffer[0] != 0x4b4c4f47u) {        /* "GOLK": the camera core keeps the log only while this mark is whole */
            u64 w = buffer[0];
            n = before;
            put("NO LOG: the camera core keeps no log there (it starts with");
            for (u32 k = 0; k < 8; k++, w >>= 8) { put(" "); byte((u8)"0123456789abcdef"[(w >> 4) & 15]); byte((u8)"0123456789abcdef"[w & 15]); }
            put(")\n");
            return;
        }
        for (u32 i = 0; i < PART / 8; i++) {
            u64 w = buffer[i];                             /* the buffer is read in whole words: it is mapped without a cache */
            for (u32 k = 0; k < 8; k++, w >>= 8) byte((u8)w);
        }
    }
    put("\n== camera core log end\nDONE: the camera core's log was read; nothing was written but this file\n");
}

static void read_log(void)
{
    u32 handle = 0;
    u64 phys, lead, span;
    i64 fd, m;
    if (!known_camera()) return;
    if (!cam_dmm_alloc || !cam_dmm_free || !cam_transfer) {
        put("NOT DONE: the camera application has no");
        if (!cam_dmm_alloc) put(" dmm_alloc");
        if (!cam_dmm_free) put(" dmm_free");
        if (!cam_transfer) put(" sen_dma_transfer");
        put("; nothing was read\n");
        return;
    }
    phys = cam_dmm_alloc(PART, &handle);
    if (!phys) { put("NOT DONE: the camera gave no buffer; nothing was read\n"); return; }
    if ((phys & 63) || phys < RAM_LO || phys > RAM_HI - PART) {
        put("NOT DONE: the buffer's address is not one this can use; nothing was read\n");
        cam_dmm_free(handle);
        return;
    }
    fd = sc(NR_openat, AT_FDCWD, (i64) "/dev/mem", O_RDONLY | O_SYNC, 0, 0, 0);       /* read-only: it cannot be mapped for writing */
    if (fd < 0) {
        put("NOT DONE: /dev/mem cannot be opened ("); putd(fd); put("); nothing was read\n");
        cam_dmm_free(handle);
        return;
    }
    lead = phys & 4095;
    span = (lead + PART + 4095) & ~4095UL;
    m = sc(NR_mmap, 0, (i64)span, PROT_READ, MAP_SHARED, fd, (i64)(phys - lead));
    if (m < 0 && m > -4096) {
        put("NOT DONE: the buffer cannot be mapped ("); putd(m); put("); nothing was read\n");
    } else {
        copy_parts(phys, (const volatile u64 *)(m + (i64)lead));
        sc(NR_munmap, m, (i64)span, 0, 0, 0, 0);
    }
    sc(NR_close, fd, 0, 0, 0, 0, 0);
    cam_dmm_free(handle);
}

__attribute__((constructor)) static void al_keptlog(void)
{
    /* O_EXCL is the lock too: while a result is there, no second run gets past this line. */
    i64 fd = sc(NR_openat, AT_FDCWD, (i64)RESULT, O_WRONLY | O_CREAT | O_EXCL, 0600, 0, 0), r;
    if (fd < 0) return;
    put("readcheck 1 level 1\neuid "); putd(sc(NR_geteuid, 0, 0, 0, 0, 0, 0));
    put("\nalkeptlog " AK_VERSION " build " AK_BUILD_ID ": READ-ONLY copy of the log the camera core keeps; writes nothing but this file\n");
    read_log();
    put("== done, bytes written before this line: ");
    putu(n);                                               /* the app's rule: where this number itself starts */
    put("\n");
    for (u64 at = 0; at < n; at += (u64)r) {               /* cut short (no room): the last line is missing, and the app says so */
        r = sc(NR_write, fd, (i64)(out + at), (i64)(n - at), 0, 0, 0);
        if (r <= 0) break;
    }
    sc(NR_close, fd, 0, 0, 0, 0, 0);
}
