// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern> (the system-call layer and the result format it follows)
// Local change, not in Arcane Lantern's original: a read-only diagnosis library for the FX3 test build (2026-12-22).
/*
 * fx3diag.c: READS ONLY. Loaded inside the camera application by the kits' one-library step (/tmp/jiritsu/libJit.so); its constructor runs
 * once and returns. It writes nothing but its own result file, /tmp_wbshd/readcheck_result.txt (O_EXCL: if one is there it does nothing).
 * It reports:
 *   1. this process (pid, parent, name);
 *   2. the start-up loader on flash: /etc/ld.so.preload, /etc/alboot's files (sizes), facts, and the counters in /etc/alboot/ctr
 *      (try.1 / try.2 / nocard: the loader's Rules A and B);
 *   3. the RAM disk: the lock and claim files, the tails of the gate's report, the hook's log and a RAM-only gate's report;
 *   4. this process's own memory map: appFw.so, libmpr.so, the hook, and the anonymous code mappings;
 *   5. every Open Gate menu block found in the anonymous code mappings (its header: magic "OG..", version 1, base = appFw.so's start), its
 *      data page decoded (the last commit's error, the levels, the File Format, the wake word), and on the FX3 7.02 the File Format
 *      variable and the NTSC/PAL place.
 * Every read of memory is inside a mapping /proc/self/maps lists as readable, files and anonymous memory only (no device mapping).
 */
#include "al_sys.h"

#define NR_fstat 80
#define NR_geteuid 175
#define RESULT "/tmp_wbshd/readcheck_result.txt"

/* the FX3 7.02's places (catalogue/features/open-gate-menu/src/bodies/ILME-FX3-7.02.toml), read only when a block's magic is "OGX3" */
#define FX3_MAGIC 0x3358474fu
#define TWEAKS_MAGIC 0x33585754u   /* "TWX3" */
#define FX3_FILE_FORMAT 0x8319b68ull
#define FX3_NTSC_PAL 0x8209930ull
/* version 3 (2026-12-26): Sony's mode words and the steps' run pointers, from open-gate-menu/src/steps.py on the FX3 7.02's appFw.so */
#define FX3_MODE_ASKED 0x8226d90ull
#define FX3_MODE_IN 0x8226da4ull
#define FX3_RUN_MODE 0x46ea0b0ull
#define FX3_RUN_FORMAT 0x46f07b8ull
#define FX3_RUN_REC 0x46f0808ull

static i64 out_fd = -1;
static u64 out_total;
static u8 obuf[56 * 1024];                         /* the whole result, written in one go at the end (a full buffer is flushed early) */
static u64 olen;
static void flush(void) { u64 at = 0; while (out_fd >= 0 && at < olen) { i64 w = sys_write(out_fd, obuf + at, olen - at); if (w <= 0) break; at += (u64)w; } olen = 0; }
static void put(const char *s) { u64 n = slen(s); if (out_fd < 0) return; if (olen + n > sizeof obuf) flush(); for (u64 i = 0; i < n && olen < sizeof obuf; i++) obuf[olen++] = (u8)s[i]; out_total += n; }
static void putn(i64 v) { char t[24]; u64 k = 0; if (v < 0) { t[k++] = '-'; v = -v; } utoa((u64)v, t + k); put(t); }
static void putx(u64 v) { static const char d[] = "0123456789abcdef"; char t[19]; int n = 0; t[n++] = '0'; t[n++] = 'x'; int s = 60; while (s > 0 && !((v >> s) & 15)) s -= 4; for (; s >= 0; s -= 4) t[n++] = d[(v >> s) & 15]; t[n] = 0; put(t); }
static void puttext(const u8 *b, u64 n) { char t[2] = { 0, 0 }; for (u64 i = 0; i < n; i++) { t[0] = (b[i] == '\n' || (b[i] >= 32 && b[i] < 127)) ? (char)b[i] : '.'; put(t); } }

static u8 big[96 * 1024];

/* the whole file into big (at most cap bytes kept: the LAST cap bytes); returns its length or -1 */
static i64 slurp_tail(const char *path, u64 cap, u64 *kept_from)
{
    static u8 ring[sizeof big];
    i64 fd = sys_open(path, O_RDONLY, 0), r;
    u64 total = 0;
    if (cap > sizeof big) cap = sizeof big;
    *kept_from = 0;
    if (fd < 0) return -1;
    for (;;) {                                         /* a ring of cap bytes: total counts every byte read */
        u64 at = total % cap, room = cap - at;
        r = sys_read(fd, ring + at, room);
        if (r <= 0) break;
        total += (u64)r;
    }
    sys_close(fd);
    if (r < 0) return -1;
    u64 have = total < cap ? total : cap, start = total < cap ? 0 : total % cap;
    for (u64 i = 0; i < have; i++) big[i] = ring[(start + i) % cap];
    *kept_from = total - have;
    return (i64)have;
}

static void show_file(const char *path, u64 cap)
{
    u64 from;
    i64 n = slurp_tail(path, cap, &from);
    put("--- "); put(path);
    if (n < 0) { put(": not there\n"); return; }
    put(": "); putn(n + (i64)from); put(" bytes");
    if (from) { put(", the last "); putn(n); put(" shown"); }
    put("\n");
    puttext(big, (u64)n);
    if (n && big[n - 1] != '\n') put("\n");
    put("--- end of "); put(path); put("\n");
}

static i64 file_size(const char *path)
{
    u8 st[128];
    i64 fd = sys_open(path, O_RDONLY, 0), r;
    if (fd < 0) return -1;
    r = sc(NR_fstat, fd, (i64)st, 0, 0, 0, 0);
    sys_close(fd);
    return r < 0 ? -2 : *(i64 *)(st + 48);
}

static void list_dir(const char *path)
{
    static u8 ents[2048];
    i64 fd = sys_open(path, O_RDONLY | O_DIRECTORY, 0), n;
    put(path); put(":");
    if (fd < 0) { put(" not there\n"); return; }
    while ((n = sc(NR_getdents64, fd, (i64)ents, sizeof ents, 0, 0, 0)) > 0)
        for (i64 o = 0; o < n;) {
            const char *nm = (const char *)ents + o + 19;
            o += (u32)ents[o + 16] | ((u32)ents[o + 17] << 8);
            if (streq(nm, ".") || streq(nm, "..")) continue;
            put(" "); put(nm);
        }
    sys_close(fd);
    put("\n");
}

/* ---- Sony's own logs (version 2): /log on flash keeps them over a restart. Every entry by newfstatat first (no FIFO or device is ever
 * opened: regular files only); the newest regular files' tails are shown. ---- */
#define NR_newfstatat 79
#define AT_SYMLINK_NOFOLLOW 0x100
#define S_IFMT 0170000
#define S_IFREG 0100000
#define S_IFDIR 0040000
struct logf { char path[96]; i64 mtime, size; };
#define NLOGF 256
static struct logf logs[NLOGF];
static u32 nlogs;

static void log_dir(const char *dir, int depth)
{
    static u8 ents[2][4096];
    u8 st[128];
    char path[96];
    i64 fd = sys_open(dir, O_RDONLY | O_DIRECTORY, 0), n;
    if (fd < 0) { put(dir); put(": not there\n"); return; }
    while ((n = sc(NR_getdents64, fd, (i64)ents[depth], sizeof ents[depth], 0, 0, 0)) > 0)
        for (i64 o = 0; o < n;) {
            const char *nm = (const char *)ents[depth] + o + 19;
            o += (u32)ents[depth][o + 16] | ((u32)ents[depth][o + 17] << 8);
            if (streq(nm, ".") || streq(nm, "..") || !join(path, sizeof path, dir, "/") || !join(path, sizeof path, path, nm)) continue;
            if (sc(NR_newfstatat, AT_FDCWD, (i64)path, (i64)st, AT_SYMLINK_NOFOLLOW, 0, 0) < 0) continue;
            u32 mode = *(u32 *)(st + 16);
            i64 size = *(i64 *)(st + 48), mtime = *(i64 *)(st + 88);
            put("  "); put(path); put((mode & S_IFMT) == S_IFDIR ? "/" : ""); put("  "); putn(size); put(" bytes, mtime "); putn(mtime); put("\n");
            if ((mode & S_IFMT) == S_IFDIR && depth == 0) log_dir(path, 1);
            else if ((mode & S_IFMT) == S_IFREG && size > 0 && nlogs < NLOGF) {
                join(logs[nlogs].path, sizeof logs[nlogs].path, path, "");
                logs[nlogs].mtime = mtime; logs[nlogs].size = size; nlogs++;
            }
        }
    sys_close(fd);
}

static void show_logs(void)
{
    nlogs = 0;
    put("files under /log (path, size, modification time in seconds since 1970):\n");
    log_dir("/log", 0);
    static u8 shown[NLOGF];                                            /* the six newest, newest first (no struct copies: no memcpy) */
    for (u32 i = 0; i < nlogs; i++) shown[i] = 0;
    for (u32 k = 0; k < 6 && k < nlogs; k++) {
        u32 best = NLOGF;
        for (u32 i = 0; i < nlogs; i++) if (!shown[i] && (best == NLOGF || logs[i].mtime > logs[best].mtime)) best = i;
        if (best == NLOGF) break;
        shown[best] = 1;
        show_file(logs[best].path, 3 * 1024);
    }
}

/* ---- this process's memory map ---- */
struct map { u64 lo, hi, off; u8 r, w, x, anon; char name[48]; };
#define NMAP 3072
static struct map maps[NMAP];
static u32 nmaps;
static u8 mapsbuf[384 * 1024];

static u64 hexnum(const u8 **p)
{
    u64 v = 0;
    for (;;) {
        u8 c = **p;
        if (c >= '0' && c <= '9') v = v * 16 + (c - '0');
        else if (c >= 'a' && c <= 'f') v = v * 16 + (c - 'a' + 10);
        else break;
        (*p)++;
    }
    return v;
}

static void read_maps(void)
{
    i64 fd = sys_open("/proc/self/maps", O_RDONLY, 0), r;
    u64 n = 0;
    nmaps = 0;
    if (fd < 0) return;
    while (n < sizeof mapsbuf - 1 && (r = sys_read(fd, mapsbuf + n, sizeof mapsbuf - 1 - n)) > 0) n += (u64)r;
    sys_close(fd);
    mapsbuf[n] = 0;
    const u8 *p = mapsbuf, *end = mapsbuf + n;
    while (p < end && nmaps < NMAP) {
        struct map *m = &maps[nmaps];
        const u8 *eol = p;
        while (eol < end && *eol != '\n') eol++;
        m->lo = hexnum(&p); if (*p == '-') p++;
        m->hi = hexnum(&p); if (*p == ' ') p++;
        m->r = p[0] == 'r'; m->w = p[1] == 'w'; m->x = p[2] == 'x';
        p += 5;
        m->off = hexnum(&p);
        for (int f = 0; f < 2 && p < eol; f++) { while (p < eol && *p == ' ') p++; while (p < eol && *p != ' ') p++; }   /* dev, inode */
        while (p < eol && *p == ' ') p++;
        m->anon = p == eol;
        u64 k = 0, len = (u64)(eol - p);
        const u8 *s = len > sizeof m->name - 1 ? eol - (sizeof m->name - 1) : p;   /* the end of a long path */
        while (s < eol && k < sizeof m->name - 1) m->name[k++] = (char)*s++;
        m->name[k] = 0;
        p = eol + 1;
        nmaps++;
    }
}

static int ends_with(const char *s, const char *t) { u64 a = slen(s), b = slen(t); return a >= b && streq(s + a - b, t); }
static int is_device(const struct map *m) { return m->name[0] == '/' && m->name[1] == 'd' && m->name[2] == 'e' && m->name[3] == 'v' && m->name[4] == '/'; }

/* 1 when [a, a+n) lies in ONE readable mapping that is not a device's */
static int readable(u64 a, u64 n)
{
    for (u32 i = 0; i < nmaps; i++)
        if (a >= maps[i].lo && a + n <= maps[i].hi && a + n >= a) return maps[i].r && !is_device(&maps[i]);
    return 0;
}

static void show_map(const struct map *m)
{
    put("  "); putx(m->lo); put("-"); putx(m->hi); put(" "); put(m->r ? "r" : "-"); put(m->w ? "w" : "-"); put(m->x ? "x" : "-");
    put(" off "); putx(m->off); put(" "); put(m->anon ? "(anonymous)" : m->name); put("\n");
}

static u64 appfw_base(void)
{
    for (u32 i = 0; i < nmaps; i++) if (!maps[i].anon && maps[i].off == 0 && ends_with(maps[i].name, "/appFw.so")) return maps[i].lo;
    return 0;
}

static const char *const E_NAMES[] = { "OK", "MODE (not stills or movie, or Sony's Rec Frame Rate item greyed)", "ALIAS (not a row of the item)",
    "FORMAT (the File Format does not allow the state)", "DMM (the raw write buffer's words could not be put)", "UNKNOWN (a level in no known state)",
    "GUARD (a guard not as in the files)", "SETUP", "RECORD (a drive-parameter record not found)", "MEM", "WRITE (a write did not read back)",
    "UNDO (putting back failed)", "LIBMPR" };
static void put_err(u32 e) { putn(e); put(" "); put(e < sizeof E_NAMES / sizeof E_NAMES[0] ? E_NAMES[e] : "?"); }
static void put_lv(u32 v) { if ((v & 0xff) == 0xff || v == 0xf) put("none"); else putn(v); }

static void show_block(u64 at)
{
    const volatile u32 *h = (const volatile u32 *)at;
    u64 base = *(const volatile u64 *)(at + 8), data = *(const volatile u64 *)(at + 16);
    char mg[5] = { (char)(h[0] & 0xff), (char)((h[0] >> 8) & 0xff), (char)((h[0] >> 16) & 0xff), (char)(h[0] >> 24), 0 };
    put("BLOCK at "); putx(at); put(": magic "); putx(h[0]); put(" \""); puttext((const u8 *)mg, 4); put("\" version "); putn(h[1]);
    put(" base "); putx(base); put(base && base == appfw_base() ? " (= appFw.so)" : " (NOT appFw.so's start)"); put(" data "); putx(data); put("\n");
    put("  entries avail cond get set commit vis: ");
    for (int i = 6; i < 12; i++) { putx(h[i]); put(" "); }
    put("\n");
    if (!data || !readable(data, 0x400)) { put("  the data page is not readable here: not read\n"); return; }
    const volatile u32 *d = (const volatile u32 *)data;
    u32 dbg = d[5];
    put("  staged "); putn(d[0]); put(", gets "); putn(d[1]); put(", commits "); putn(d[2] & 0xffff); put(" (last option "); putn(d[2] >> 16);
    put("), last state read "); putn(d[3]); put("\n");
    put("  label (install) "); putn(d[4]); put(d[4] == 1 ? " = registered and listed" : d[4] == 0 ? " = not tried" : d[4] == 9 ? " = in progress" : " = a failure (see menu.c)");
    put(", vis calls "); putn(d[14]); put(", inst "); putn(d[15]); put(", tid "); putx(d[16]); put(", getter error "); putn(d[17]); put("\n");
    put("  levels 19/16/5: "); put_lv(d[6]); put(" / "); put_lv(d[7]); put(" / "); put_lv(d[8]); put("\n");
    put("  last commit: err "); put_err(d[9]); put(", spans written "); putn(d[10]); put(", undo failed "); putn(d[11]);
    put(", File Format then "); putn(d[12]); put(", pad (10 + screen) "); putn(d[13]); put("\n");
    put("  dbg "); putx(dbg); put(": err "); put_err(dbg & 0xff); put("; level 5 "); put_lv((dbg >> 8) & 0xf); put(", 16 "); put_lv((dbg >> 12) & 0xf);
    put(", 19 "); put_lv((dbg >> 16) & 0xf); put("; File Format "); putn((dbg >> 20) & 0x3f); put("; target "); put_lv((dbg >> 26) & 0xf);
    put("; system mode "); putn((dbg >> 30) + 1); put(" (2 stills, 3 movie)\n");
    put("  wake "); putx(d[0x3f0 / 4]); put(" (count << 8 | last: 1 state again, 2 Off, 3 guard, 4 write failed, 5 words not put), busy "); putn(d[0x3f4 / 4]);
    put(", wake tries "); putn(d[0x3f8 / 4]); put(", dmmput "); putx(d[0x3fc / 4]); put(" (count << 8 | last answer)\n");
    put("  0.3.2: came "); putn(d[0x3e8 / 4]); put(", seen "); putx(d[0x3ec / 4]); put("; last asked by "); putn((d[0x3f0 / 4] >> 4) & 0xf);
    put(" (1 enter, 2 format, 3 rec, 4 crop, 5 leave, 6 get), its first error "); putn(d[0x3f0 / 4] & 0xf); put(", changes "); putn(d[0x3f0 / 4] >> 8); put("\n");
    put("  data page words 0..31:");
    for (int i = 0; i < 32; i++) { if (!(i & 7)) put("\n   "); put(" "); putx(d[i]); }
    put("\n  v7n: stage "); putn(d[0x3e4 / 4]); put("; the last eight choices, at place commits & 7 (menu.c, CHOICES):");
    for (int i = 0; i < 8; i++) { put(" "); putx(d[0x3c4 / 4 + i]); }
    put("\n");
    if (h[0] == FX3_MAGIC && base == appfw_base() && base) {
        if (readable(base + FX3_MODE_ASKED, 4) && readable(base + FX3_MODE_IN, 4)) {
            put("  FX3: mode asked for "); putn(*(const volatile u32 *)(base + FX3_MODE_ASKED)); put(", mode in "); putn(*(const volatile u32 *)(base + FX3_MODE_IN));
            put(" (0 init, 1 boot, 2 stills, 3 movie, 4 play still, 5 play movie, 6 thumbnail)\n");
        }
        static const u64 runs[] = { FX3_RUN_MODE, FX3_RUN_FORMAT, FX3_RUN_REC };
        put("  FX3: run pointers mode/format/rec, from the block's start:");
        for (int i = 0; i < 3; i++) { put(" "); if (readable(base + runs[i], 8)) putx(*(const volatile u64 *)(base + runs[i]) - at); else put("unreadable"); }
        put(" (0.3.2: 0x10f8 0x12d4 0x1344)\n");
        if (readable(base + FX3_FILE_FORMAT, 4)) { put("  FX3: File Format variable now "); putn(*(const volatile u32 *)(base + FX3_FILE_FORMAT)); put(" (6 XAVC HS 4K, 7 XAVC S 4K)\n"); }
        if (readable(base + FX3_NTSC_PAL, 16)) {
            const volatile u32 *q = (const volatile u32 *)(base + FX3_NTSC_PAL);
            put("  FX3: NTSC/PAL place:"); for (int i = 0; i < 4; i++) { put(" "); putn(q[i]); }
            put(q[0] == 91 && q[2] == 3458 ? " (NTSC)\n" : q[0] == 91 && q[2] == 3459 ? " (PAL)\n" : " (not as expected)\n");
        }
    }
}

/* the Tweaks page's block (catalogue/features/tweaks-menu/src/tweaks.c): its state words, the count on Sensor, three of the switch's places */
static void show_tweaks(u64 at)
{
    static const char *const names[] = { "install", "menu asked", "Open Gate moved", "staged", "commits", "error", "written", "undo failed" };
    static const u64 sites[] = { 0x1734948, 0x1d29664, 0x2324f24 };
    u64 base = *(const volatile u64 *)(at + 8), data = *(const volatile u64 *)(at + 16);
    put("TWEAKS PAGE at "); putx(at); put(base == appfw_base() ? " (= appFw.so)" : " (NOT appFw.so's start)"); put(" data "); putx(data); put("\n");
    if (!data || !readable(data, 0x1000)) { put("  the data page is not readable here: not read\n"); return; }
    const volatile u32 *d = (const volatile u32 *)data;
    put(" ");
    for (int i = 0; i < 8; i++) { put(" "); put(names[i]); put(" "); putn(d[i]); put(i < 7 ? "," : "\n"); }
    put("  (install 1 = listed; Open Gate moved 1 = on Sensor, 2 = no such item; error 0 = none, 4 = a write, 5 = undo)\n");
    put("  entries on Sensor "); putn(d[(0x380 + 0x44) / 4]); put("; the switch's places now:");
    for (int i = 0; i < 3; i++) { put(" "); if (readable(base + sites[i], 4)) putx(*(const volatile u32 *)(base + sites[i])); else put("unreadable"); }
    put("\n");
}

static void scan_blocks(void)
{
    u32 found = 0;
    for (u32 i = 0; i < nmaps; i++) {
        const struct map *m = &maps[i];
        if (!m->anon || !m->r || !m->x || m->hi - m->lo > (4u << 20)) continue;
        for (u64 a = m->lo; a + 72 <= m->hi; a += 4) {
            u32 w = *(const volatile u32 *)a;
            if (w == TWEAKS_MAGIC && *(const volatile u32 *)(a + 4) == 1 && *(const volatile u64 *)(a + 8) == appfw_base() && appfw_base()) { show_tweaks(a); continue; }
            if ((w & 0xffff) != 0x474f || *(const volatile u32 *)(a + 4) != 1) continue;   /* "OG" and version 1 */
            u64 base = *(const volatile u64 *)(a + 8);
            if (!base || (base & 0xfff)) continue;
            show_block(a);
            if (++found >= 4) return;
        }
    }
    if (!found) put("no Open Gate menu block in this process's anonymous code mappings\n");
}

static void run(void)
{
    char t[64];
    out_fd = sys_open(RESULT, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (out_fd < 0) return;
    put("readcheck 1 level 1\neuid "); putn(sc(NR_geteuid, 0, 0, 0, 0, 0, 0)); put("\n");
    put("fx3diag 4 (local, reads only): the loader, the card's modules and the Open Gate menu block\n");
    put("pid "); putn(sc(NR_getpid, 0, 0, 0, 0, 0, 0)); put(", parent "); putn(sc(NR_getppid, 0, 0, 0, 0, 0, 0)); put(", name ");
    { i64 fd = sys_open("/proc/self/comm", O_RDONLY, 0), n = fd >= 0 ? sys_read(fd, t, sizeof t - 1) : -1; if (fd >= 0) sys_close(fd); if (n > 0) puttext((const u8 *)t, (u64)n); else put("?\n"); }
    show_file("/version.txt", 256);

    put("== 1. the loader on flash\n");
    show_file("/etc/ld.so.preload", 256);
    static const char *const files[] = { "/etc/alboot/algate", "/etc/alboot/owner.pub", "/etc/alboot/facts", "/etc/alboot/alhook.so" };
    for (u32 i = 0; i < 4; i++) { put(files[i]); put(": "); i64 s = file_size(files[i]); if (s < 0) put("not there"); else { putn(s); put(" bytes"); } put("\n"); }
    show_file("/etc/alboot/facts", 512);
    list_dir("/etc/alboot");
    list_dir("/etc/alboot/ctr");

    put("== 2. the RAM disk\n");
    static const char *const marks[] = { "/tmp_wbshd/al.claim", "/tmp_wbshd/al.lock", "/tmp_wbshd/al_ram.lock" };
    for (u32 i = 0; i < 3; i++) { put(marks[i]); put(sys_exists(marks[i]) ? ": there\n" : ": not there\n"); }
    show_file("/tmp_wbshd/al_report.txt", 14 * 1024);
    show_file("/tmp_wbshd/al.log", 6 * 1024);
    show_file("/tmp_wbshd/al_ram_report.txt", 6 * 1024);

    put("== 2b. the system since its start, and Sony's own logs\n");
    show_file("/proc/uptime", 128);
    show_file("/proc/udm/upm_bootmode", 128);
    show_logs();

    put("== 3. this process's memory\n");
    read_maps();
    put("mappings: "); putn(nmaps); put("\n");
    u32 anon_x = 0;
    for (u32 i = 0; i < nmaps; i++) {
        const struct map *m = &maps[i];
        if (!m->anon && (ends_with(m->name, "/appFw.so") || ends_with(m->name, "/libmpr.so") || ends_with(m->name, "alhook.so"))) show_map(m);
        else if (m->anon && m->x) { anon_x++; if (anon_x <= 24) show_map(m); }
    }
    put("anonymous code mappings: "); putn(anon_x); put("\n");

    put("== 4. the Open Gate menu block\n");
    scan_blocks();

    put("DONE: read; nothing is written but this result\n");
    put("== done, bytes written before this line: ");
    putn((i64)out_total);
    put("\n");
    flush();
    sys_close(out_fd);
    out_fd = -1;
}

__attribute__((constructor)) static void fx3diag(void) { run(); }
