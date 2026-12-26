# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Runs functions of a camera's own libmpr.so on the PC (Unicorn).

The library is loaded the way the camera's loader does it: its first segment readable and executable but not writable, its second segment readable and
writable, its own relocations applied. What it imports from other libraries (the C++ library, the C library, the XML parser, the file system) is
answered by small Python stand-ins, by name. A name without a stand-in stops the run, so nothing is skipped in silence.

Nothing here writes to a camera or to a file of the firmware.
"""
import bisect
import ctypes
import io
import mmap
import struct
from xml.parsers import expat

from elftools.elf.elffile import ELFFile
from unicorn import (UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_MEM_INVALID, UC_HOOK_MEM_WRITE, UC_MODE_ARM, UC_PROT_ALL, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE, Uc, UcError)
from unicorn import arm64_const as A
from unicorn.unicorn_py3.unicorn import uclib           # the plain C calls: the binding's own register access costs more than most stand-ins do

BASE = 0x40000000
STUBS = 0x70000000
NATIVE = 0x71000000
DATA = 0x72000000
HEAP = 0x80000000
HEAP_SIZE = 0x2000000
STACK = 0xA0000000
STACK_SIZE = 0x400000
X = [getattr(A, "UC_ARM64_REG_X%d" % n) for n in range(31)]
SP, PC = A.UC_ARM64_REG_SP, A.UC_ARM64_REG_PC
S = "_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE"
SK = "_ZNKSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE"
# the functions that are called tens of thousands of times per clip, as machine code: emu_native.S, which says what each one is
MACHINE = bytes.fromhex(
    "090100582a0140f90b7c00916bed7c924b010b8b2b0100f9e0030aaac0035fd600000072000000001f2003d51f2003d51f2003d51f2003d51f2003d51f2003d5"
    "40000058c0035fd6000000000000000040000058c0035fd60000000000000000c20100b41f0001eb08010054090080d22a6869380a682938290500913f0102eb"
    "81ffff54c0035fd6420400d12a6862380a682238a2ffffb5c0035fd61f2003d53f0002eba000005429144038091400383f0002eba1ffff54c0035fd61f2003d5"
    "3f0002eb40010054290040392a0501515f650071680000542981001129000039210400913f0002eb01ffff54e00302aac0035fd61f2003d51f2003d51f2003d5"
    "490001cb0a4100913f3d00f1280100540a2500a95f692938a90000b4290500d12b6869384b692938fcffff17c0035fd64900005820011fd60000000000000000")
AT = {"new": 0, "delete": 0x1C, "ctype": 0x40, "collate": 0x50, "copy": 0x60, "chars": 0xA0, "lower": 0xC0, "transform": 0x100, "transform, long": 0x138}
ASM = {n: NATIVE + AT[k] for k, names in {
    "new": ("_Znwm", "_Znam", "_ZnwmRKSt9nothrow_t", "_ZnamRKSt9nothrow_t", "malloc"),
    "delete": ("_ZdlPv", "_ZdlPvm", "_ZdaPv", "_ZdaPvm", "_ZdlPvRKSt9nothrow_t", "_ZdaPvRKSt9nothrow_t", "free", S + "10_M_disposeEv"),
    "ctype": ("_ZSt9use_facetISt5ctypeIcEERKT_RKSt6locale",),
    "collate": ("_ZSt9use_facetINSt7__cxx117collateIcEEERKT_RKSt6locale",),
    "copy": ("memcpy", "memmove"),
    "chars": (S + "13_S_copy_charsEPcPKcS7_", S + "13_S_copy_charsEPcS5_S5_"),
    "transform": ("_ZNKSt7__cxx117collateIcE9transformEPKcS3_",),
}.items() for n in names}


class Stop(Exception):
    """The run met something the stand-ins do not know."""


class Lib:
    """One libmpr.so in memory. `pokes` = [(file offset in the first segment, bytes)], laid over the file before the start."""

    def __init__(self, data, pokes=(), run_init=True):
        self.d = data
        self.e = ELFFile(io.BytesIO(data))
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        self._v = ctypes.c_uint64()
        self._r = ctypes.byref(self._v)
        self.at, self.mem = [], []                              # the memory's parts, by address: Python reads and writes them without a call
        # floating point registers are used for plain copies by the compiler
        uc.reg_write(A.UC_ARM64_REG_CPACR_EL1, 3 << 20)
        self.segs = [s for s in self.e.iter_segments() if s["p_type"] == "PT_LOAD"]
        for s in self.segs:
            lo = s["p_vaddr"] & ~0xFFF
            hi = (s["p_vaddr"] + s["p_memsz"] + 0xFFF) & ~0xFFF
            self._map(BASE + lo, hi - lo, UC_PROT_ALL)
            self.wr(BASE + s["p_vaddr"], data[s["p_offset"]:s["p_offset"] + s["p_filesz"]])
        t = self.segs[0]
        # the last page of the first segment holds the file's bytes up to the page end (zeros here, checked by the finder)
        end = (t["p_vaddr"] + t["p_memsz"] + 0xFFF) & ~0xFFF
        self.wr(BASE + t["p_vaddr"] + t["p_filesz"], data[t["p_offset"] + t["p_filesz"]:t["p_offset"] + (end - t["p_vaddr"])])
        for off, b in pokes:
            assert off + len(b) <= end
            self.wr(BASE + off, b)
        self.text_end = end
        uc.mem_map(STUBS, 0x200000, UC_PROT_READ | UC_PROT_EXEC)
        uc.mem_map(NATIVE, 0x1000, UC_PROT_READ | UC_PROT_EXEC)
        uc.mem_write(NATIVE, MACHINE)
        self._map(DATA, 0x400000, UC_PROT_READ | UC_PROT_WRITE)
        self._map(HEAP, HEAP_SIZE, UC_PROT_READ | UC_PROT_WRITE)
        self._map(STACK, STACK_SIZE, UC_PROT_READ | UC_PROT_WRITE)
        self.wr(HEAP, b"\xA5" * HEAP_SIZE)                      # not zero: a read of memory nobody wrote shows
        self.heap = HEAP
        self.data = DATA + 0x10                                 # the first word is the heap's next free place
        self.stub_of, self.name_at = {}, {}
        self.next_stub = STUBS + 0x1000
        self.exit = STUBS
        uc.mem_write(STUBS, struct.pack("<I", 0xD65F03C0) * 0x400)
        self.imports = {}
        self.missing = set()
        self.used = set()
        self.streams = {}
        self.fail = None
        self._link()
        uc.mem_protect(BASE + (t["p_vaddr"] & ~0xFFF), end - (t["p_vaddr"] & ~0xFFF), UC_PROT_READ | UC_PROT_EXEC)
        lo, hi = STUBS, STUBS + 0x200000
        uc.hook_add(UC_HOOK_CODE, self._stub, begin=lo, end=hi)
        uc.hook_add(UC_HOOK_MEM_INVALID, self._bad)
        self._runtime()
        self.last_bad = None
        self.init_failed = []
        self._registers()
        if run_init:
            self._init()

    # ---- the heap: one direction only; release() takes everything back that came after mark()
    @property
    def heap(self):
        return self.u64(DATA)

    @heap.setter
    def heap(self, a):
        self.w64(DATA, a)

    def mark(self):
        return self.heap

    def release(self, a):
        self.wr(a, b"\xA5" * (self.heap - a))
        self.heap = a

    # ---- loading
    def _symbol(self, sym):
        n = sym.name
        if sym["st_shndx"] != "SHN_UNDEF":
            return BASE + sym["st_value"]
        if n in ASM:
            return ASM[n]
        if n in self.stub_of:
            return self.stub_of[n]
        if sym["st_info"]["type"] == "STT_OBJECT" or n.startswith(("_ZTV", "_ZTT", "_ZTI", "_ZTS")):
            a = self.data
            self.data += max(0x400, (sym["st_size"] + 0xF) & ~0xF)
        else:
            a = self.next_stub
            self.next_stub += 16
            self.uc.mem_write(a, struct.pack("<I", 0xD65F03C0) * 4)
            self.name_at[a] = n
        self.stub_of[n] = a
        return a

    def _link(self):
        dyn = self.e.get_section_by_name(".dynsym")
        self.syms = {s.name: s["st_value"] for s in dyn.iter_symbols() if s["st_shndx"] != "SHN_UNDEF" and s.name}
        for sec in (".rela.dyn", ".rela.plt"):
            for r in self.e.get_section_by_name(sec).iter_relocations():
                t, off, add = r["r_info_type"], r["r_offset"], r["r_addend"]
                if t == 1027:                                  # RELATIVE
                    v = BASE + add
                elif t in (1025, 1026):                        # GLOB_DAT, JUMP_SLOT
                    v = self._symbol(dyn.get_symbol(r["r_info_sym"]))
                elif t == 257:                                 # ABS64
                    v = self._symbol(dyn.get_symbol(r["r_info_sym"])) + add
                else:
                    raise Stop("relocation type %d" % t)
                self.w64(BASE + off, v)

    def _init(self):
        """The library's own start-up functions (they fill its text tables)."""
        s = self.e.get_section_by_name(".init_array")
        for k in range(s["sh_size"] // 8):
            f = self.u64(BASE + s["sh_addr"] + 8 * k)
            try:
                self.call(f)
            except Stop as ex:
                self.init_failed.append((f - BASE, str(ex)))

    # ---- memory
    def _map(self, at, size, prot):
        m = mmap.mmap(-1, size)
        self.uc.mem_map_ptr(at, size, prot, ctypes.addressof(ctypes.c_char.from_buffer(m)))
        k = bisect.bisect(self.at, at)
        self.at.insert(k, at)
        self.mem.insert(k, (at, size, m))

    def _part(self, a, n):
        lo, size, m = self.mem[bisect.bisect(self.at, a) - 1]
        if not lo <= a <= a + n <= lo + size:
            raise Stop("no memory at %#x (%d bytes)" % (a, n))
        return m, a - lo

    def rd(self, a, n):
        m, o = self._part(a, n)
        return m[o:o + n]

    def wr(self, a, b):
        m, o = self._part(a, len(b))
        m[o:o + len(b)] = bytes(b)

    def code(self, off, b):
        """Changes instructions of the library (or the parameter table beside them) between two runs."""
        self.wr(BASE + off, b)
        self.uc.ctl_remove_cache(BASE + off, BASE + off + len(b))

    def u8(self, a):
        return self.rd(a, 1)[0]

    def u16(self, a):
        return struct.unpack("<H", self.rd(a, 2))[0]

    def u32(self, a):
        return struct.unpack("<I", self.rd(a, 4))[0]

    def u64(self, a):
        return struct.unpack("<Q", self.rd(a, 8))[0]

    def w8(self, a, v):
        self.wr(a, struct.pack("<B", v & 0xFF))

    def w16(self, a, v):
        self.wr(a, struct.pack("<H", v & 0xFFFF))

    def w32(self, a, v):
        self.wr(a, struct.pack("<I", v & 0xFFFFFFFF))

    def w64(self, a, v):
        self.wr(a, struct.pack("<Q", v & (1 << 64) - 1))

    def cstr(self, a):
        m, o = self._part(a, 1)
        k = m.find(b"\0", o)
        if k < 0:
            raise Stop("a text without an end at %#x" % a)
        return m[o:k]

    def alloc(self, n):
        a = self.heap                                           # at least 16 bytes between two blocks
        self.heap = a + ((n + 0x1F) & ~0xF)
        if self.heap > HEAP + HEAP_SIZE:
            raise Stop("heap full")
        return a

    def zalloc(self, n):
        a = self.alloc(n)
        self.wr(a, bytes(n))
        return a

    # ---- std::string (libstdc++, the new layout)
    def s_get(self, p):
        q, n = struct.unpack("<QQ", self.rd(p, 16))
        return self.rd(q, n) if n else b""

    def s_new(self, p, b):
        """Writes a fresh string object."""
        b = bytes(b)
        if len(b) < 16:
            self.wr(p, struct.pack("<QQ", p + 16, len(b)))
            self.wr(p + 16, b + b"\0")
        else:
            q = self.alloc(len(b) + 1)
            self.wr(q, b + b"\0")
            self.wr(p, struct.pack("<QQQ", q, len(b), len(b)))

    def s_set(self, p, b):
        """Assigns to an existing string object."""
        b = bytes(b)
        q = self.u64(p)
        cap = 15 if q == p + 16 else self.u64(p + 16)
        if len(b) <= cap:
            self.wr(q, b + b"\0")
            self.w64(p + 8, len(b))
        else:
            q = self.alloc(len(b) + 1)
            self.wr(q, b + b"\0")
            self.wr(p, struct.pack("<QQQ", q, len(b), len(b)))

    # ---- running
    def reg(self, n):
        uclib.uc_reg_read(self.uc._uch, X[n], self._r)
        return self._v.value

    def setreg(self, n, v):
        self._v.value = v & (1 << 64) - 1
        uclib.uc_reg_write(self.uc._uch, X[n], self._r)

    JUNK = {k: 0xDEAD0000DEAD0000 + k for k in range(31)}       # registers hold nothing useful at the start of a call

    def _registers(self):
        """The registers at the start of every call, kept in one piece."""
        for k in range(31):
            self.setreg(k, self.JUNK[k])
        self.setreg(29, 0)
        self.setreg(30, self.exit)
        self.uc.reg_write(SP, STACK + STACK_SIZE - 0x10000)
        self.start = self.uc.context_save()

    def call(self, addr, *args, x8=None):
        """Calls the function at the absolute address with the integer arguments; returns x0."""
        uc = self.uc
        self.fail = None
        self.last_bad = None
        uc.context_restore(self.start)
        for k, v in enumerate(args):
            self.setreg(k, v)
        if x8 is not None:
            self.setreg(8, x8)
        try:
            uc.emu_start(addr, self.exit)
        except UcError as ex:
            pc = uc.reg_read(PC)
            raise Stop("%s at %#x (libmpr %#x) %s" % (ex, pc, pc - BASE, self.last_bad or "")) from None
        if self.fail:
            raise Stop(self.fail)
        assert uc.reg_read(PC) == self.exit, "stopped at %#x" % uc.reg_read(PC)
        assert uc.reg_read(SP) == STACK + STACK_SIZE - 0x10000, "the stack pointer is not back"
        for k in range(19, 29):
            assert self.reg(k) == self.JUNK[k], "x%d is not what it was before the call" % k
        return self.reg(0)

    def trace(self):
        """The chain of callers, innermost first (libmpr addresses)."""
        out, fp = [self.uc.reg_read(X[30]) - BASE], self.uc.reg_read(X[29])
        while fp and len(out) < 12:
            try:
                fp, lr = struct.unpack("<QQ", self.rd(fp, 16))
            except UcError:
                break
            out.append(lr - BASE)
        return " < ".join("%#x" % a for a in out if 0 < a < 1 << 28)

    def _bad(self, uc, access, address, size, value, user):
        self.last_bad = "memory access %d at %#x size %d, lr %#x" % (access, address, size, uc.reg_read(X[30]) - BASE)
        return False

    def _stub(self, uc, address, size, user):
        if address == self.exit:
            return
        n = self.name_at.get(address)
        if n is None:
            if address in self.tramp:
                self.tramp[address]()
            return
        self.used.add(n)
        f = self.imports.get(n)
        if f is None:
            self.missing.add(n)
            self.fail = "no stand-in for %s (called from %s)" % (n, self.trace())
            uc.emu_stop()
            return
        try:
            r = f(*[self.reg(k) for k in range(f.nargs)])
        except (Stop, UcError) as ex:
            self.fail = "%s in %s (called from %#x)" % (ex, n, uc.reg_read(X[30]) - BASE)
            uc.emu_stop()
            return
        if r is not None:
            self.setreg(0, r)

    # ---- the stand-ins
    def on(self, name, nargs, f):
        def g(*a):
            return f(*a)
        g.nargs = nargs
        self.imports[name] = g

    def _runtime(self):
        on, uc = self.on, self.uc
        self.tramp = {}
        s32 = lambda v: (v & 0xFFFFFFFF) - ((v & 0x80000000) << 1)
        s64 = lambda v: v - ((v >> 63) << 64)

        # C library
        on("memset", 3, lambda d, c, n: (self.wr(d, bytes([c & 0xFF]) * n) if n else None, d)[1])

        def memcmp(a, b, n):
            x, y = (self.rd(a, n), self.rd(b, n)) if n else (b"", b"")
            return 0 if x == y else (1 if x > y else -1)
        on("memcmp", 3, memcmp)
        on("strlen", 1, lambda p: len(self.cstr(p)))

        def cmp(x, y):
            return 0 if x == y else (1 if x > y else -1)
        on("strcmp", 2, lambda a, b: cmp(self.cstr(a), self.cstr(b)))
        on("strncmp", 3, lambda a, b, n: cmp(self.cstr(a)[:n], self.cstr(b)[:n]))
        on("strchr", 2, lambda p, c: (lambda k: p + k if k >= 0 else 0)((self.cstr(p) + b"\0").find(bytes([c & 0xFF]))))
        on("strrchr", 2, lambda p, c: (lambda k: p + k if k >= 0 else 0)((self.cstr(p) + b"\0").rfind(bytes([c & 0xFF]))))
        on("strstr", 2, lambda p, q: (lambda k: p + k if k >= 0 else 0)(self.cstr(p).find(self.cstr(q))))
        on("memchr", 3, lambda p, c, n: (lambda k: p + k if k >= 0 else 0)(self.rd(p, n).find(bytes([c & 0xFF])) if n else -1))
        on("strcpy", 2, lambda d, s: (self.wr(d, self.cstr(s) + b"\0"), d)[1])
        on("strncpy", 3, lambda d, s, n: (self.wr(d, (self.cstr(s) + bytes(n))[:n]) if n else None, d)[1])
        on("strtol", 3, self._strtol)
        on("calloc", 2, lambda a, b: self.zalloc(a * b))
        on("printf", 1, lambda f: (self.printed.append(self.cstr(f)), 0)[1])
        self.printed = []
        on("snprintf", 8, self._snprintf)
        on("__cxa_atexit", 3, lambda a, b, c: 0)
        on("__cxa_guard_acquire", 1, lambda g: 0 if self.u8(g) else 1)
        on("__cxa_guard_release", 1, lambda g: (self.w8(g, 1), None)[1])
        on("_ZNSt8ios_base4InitC1Ev", 1, lambda p: None)
        for n in ("mutex_lock", "mutex_unlock", "mutex_init", "mutex_destroy", "cond_init", "cond_destroy", "rwlock_init", "rwlock_destroy", "mutexattr_init",
                  "mutexattr_settype", "mutexattr_setprotocol", "mutexattr_destroy", "condattr_init", "condattr_setclock", "condattr_destroy"):
            on("pthread_" + n, 1, lambda m: 0)

        # std::string
        on(S + "9_M_assignERKS4_", 2, lambda p, q: (self.s_set(p, self.s_get(q)) if p != q else None, None)[1])
        for c in ("C1", "C2"):
            on(S + c + "ERKS4_", 2, lambda p, q: (self.s_new(p, self.s_get(q)), None)[1])
            on(S + c + "EOS4_", 2, lambda p, q: (self.s_new(p, self.s_get(q)), self.s_set(q, b""), None)[2])
            on(S + c + "EPKcRKS3_", 2, lambda p, q: (self.s_new(p, self.cstr(q)), None)[1])

        def app(p, b):
            self.s_set(p, self.s_get(p) + b)
            return p
        on(S + "6appendEPKc", 2, lambda p, q: app(p, self.cstr(q)))
        on(S + "9_M_appendEPKcm", 3, lambda p, q, n: app(p, self.rd(q, n) if n else b""))
        on(S + "6appendEPKcm", 3, lambda p, q, n: app(p, self.rd(q, n) if n else b""))
        on(S + "6appendERKS4_", 2, lambda p, q: app(p, self.s_get(q)))
        on(S + "pLEPKc", 2, lambda p, q: app(p, self.cstr(q)))
        on(S + "pLERKS4_", 2, lambda p, q: app(p, self.s_get(q)))
        on(S + "pLEc", 2, lambda p, c: app(p, bytes([c & 0xFF])))
        on(S + "9push_backEc", 2, lambda p, c: (app(p, bytes([c & 0xFF])), None)[1])

        def asg(p, b):
            self.s_set(p, b)
            return p
        on(S + "6assignERKS4_", 2, lambda p, q: asg(p, self.s_get(q)))
        on(S + "6assignEOS4_", 2, lambda p, q: asg(p, self.s_get(q)))
        on(S + "6assignEPKc", 2, lambda p, q: asg(p, self.cstr(q)))
        on(S + "aSERKS4_", 2, lambda p, q: asg(p, self.s_get(q)))
        on(S + "aSEOS4_", 2, lambda p, q: asg(p, self.s_get(q)))
        on(S + "aSEPKc", 2, lambda p, q: asg(p, self.cstr(q)))
        on(S + "5clearEv", 1, lambda p: (self.s_set(p, b""), None)[1])

        def create(p, capref, old):
            n = self.u64(capref)
            if old < n < 2 * old:
                n = 2 * old
                self.w64(capref, n)
            return self.alloc(n + 1)
        on(S + "9_M_createERmm", 3, create)

        def construct_nc(p, n, c):
            self.s_new(p, bytes([c & 0xFF]) * n)
        on(S + "12_M_constructEmc", 3, construct_nc)

        def replace(p, pos, n1, q, n2):
            b = self.s_get(p)
            asg(p, b[:pos] + (self.rd(q, n2) if n2 else b"") + b[pos + n1:])
            return p
        on(S + "10_M_replaceEmmPKcm", 5, replace)
        on(S + "7replaceEmmPKcm", 5, replace)
        on(SK + "7compareERKS4_", 2, lambda p, q: cmp(self.s_get(p), self.s_get(q)))
        on(SK + "7compareEPKc", 2, lambda p, q: cmp(self.s_get(p), self.cstr(q)))

        NPOS = (1 << 64) - 1
        pos_ = lambda r: r if r >= 0 else NPOS
        on(SK + "4findEPKcmm", 4, lambda p, q, k, n: pos_(self.s_get(p).find(self.rd(q, n) if n else b"", k)))
        on(SK + "4findEPKcm", 3, lambda p, q, k: pos_(self.s_get(p).find(self.cstr(q), k)))
        on(SK + "4findERKS4_m", 3, lambda p, q, k: pos_(self.s_get(p).find(self.s_get(q), k)))
        on(SK + "4findEcm", 3, lambda p, c, k: pos_(self.s_get(p).find(bytes([c & 0xFF]), k)))
        on(SK + "5rfindEcm", 3, lambda p, c, k: pos_(self.s_get(p).rfind(bytes([c & 0xFF]), 0, k + 1 if k != NPOS else None)))
        on(SK + "5rfindEPKcm", 3, lambda p, q, k: pos_(self.s_get(p).rfind(self.cstr(q), 0, k + len(self.cstr(q)) if k != NPOS else None)))

        def at(p, k):
            if k >= self.u64(p + 8):
                raise Stop("string::at past the end")
            return self.u64(p) + k
        on(SK + "2atEm", 2, at)
        on(S + "2atEm", 2, at)

        def erase(p, k, n):
            b = self.s_get(p)
            if k > len(b):
                raise Stop("string::erase past the end")
            return asg(p, b[:k] + (b[k + n:] if n != NPOS else b""))
        on(S + "5eraseEmm", 3, erase)
        on(S + "6appendEmc", 3, lambda p, n, c: app(p, bytes([c & 0xFF]) * n))
        on(S + "6assignEmc", 3, lambda p, n, c: asg(p, bytes([c & 0xFF]) * n))
        on(S + "aSEc", 2, lambda p, c: asg(p, bytes([c & 0xFF])))
        on(S + "6insertEmPKc", 3, lambda p, k, q: asg(p, self.s_get(p)[:k] + self.cstr(q) + self.s_get(p)[k:]))
        on(S + "6insertEmRKS4_", 3, lambda p, k, q: asg(p, self.s_get(p)[:k] + self.s_get(q) + self.s_get(p)[k:]))

        def repl(p, k, n, b2):
            b = self.s_get(p)
            if k > len(b):
                raise Stop("string::replace past the end")
            return asg(p, b[:k] + b2 + b[min(len(b), k + n):])
        on(S + "7replaceEmmPKc", 4, lambda p, k, n, q: repl(p, k, n, self.cstr(q)))
        on(S + "7replaceEmmRKS4_", 4, lambda p, k, n, q: repl(p, k, n, self.s_get(q)))

        def reserve(p, n):
            b = self.s_get(p)
            q = self.u64(p)
            cap = 15 if q == p + 16 else self.u64(p + 16)
            if n > cap:
                q = self.alloc(n + 1)
                self.wr(q, b + b"\0")
                self.wr(p, struct.pack("<QQQ", q, len(b), n))
        on(S + "7reserveEm", 2, reserve)
        on(S + "D1Ev", 1, lambda p: None)

        def substr():
            p, pos, n = self.reg(0), self.reg(1), self.reg(2)
            self.s_new(self.reg(8), self.s_get(p)[pos:pos + n])
        on(SK + "6substrEmm", 0, substr)

        # std::map nodes: {colour, parent @8, left @0x10, right @0x18}; a plain search tree, no balancing (order and look-ups are the same)
        def ins(left, x, p, h):
            self.w64(x + 8, p)
            self.w64(x + 0x10, 0)
            self.w64(x + 0x18, 0)
            self.w32(x, 1)                                      # black; only the map's own header is red, as in the real library
            if left & 0xFF:
                self.w64(p + 0x10, x)
                if p == h:
                    self.w64(h + 8, x)
                    self.w64(h + 0x18, x)
                elif p == self.u64(h + 0x10):
                    self.w64(h + 0x10, x)
            else:
                self.w64(p + 0x18, x)
                if p == self.u64(h + 0x18):
                    self.w64(h + 0x18, x)
        on("_ZSt29_Rb_tree_insert_and_rebalancebPSt18_Rb_tree_node_baseS0_RS_", 4, ins)

        def inc(x):
            r = self.u64(x + 0x18)
            if r:
                x = r
                while self.u64(x + 0x10):
                    x = self.u64(x + 0x10)
                return x
            y = self.u64(x + 8)
            while x == self.u64(y + 0x18):
                x, y = y, self.u64(y + 8)
            return y if self.u64(x + 0x18) != y else x

        def dec(x):
            if self.u32(x) == 0 and self.u64(self.u64(x + 8) + 8) == x:         # the map's own header
                return self.u64(x + 0x18)
            left = self.u64(x + 0x10)
            if left:
                y = left
                while self.u64(y + 0x18):
                    y = self.u64(y + 0x18)
                return y
            y = self.u64(x + 8)
            while x == self.u64(y + 0x10):
                x, y = y, self.u64(y + 8)
            return y
        for n in ("_ZSt18_Rb_tree_incrementPSt18_Rb_tree_node_base", "_ZSt18_Rb_tree_incrementPKSt18_Rb_tree_node_base"):
            on(n, 1, inc)
        for n in ("_ZSt18_Rb_tree_decrementPSt18_Rb_tree_node_base", "_ZSt18_Rb_tree_decrementPKSt18_Rb_tree_node_base"):
            on(n, 1, dec)

        # std::stringstream: istream at +0, ostream at +0x10, its buffer at +0x18, the shared part (width +0x10, fill +0xE0) at +0x80
        SS = "_ZNSt7__cxx1118basic_stringstreamIcSt11char_traitsIcESaIcEE"
        self.vt = self.data
        self.data += 0x100
        self.wr(self.vt, struct.pack("<8Q", 0x80, 0, 0, 0, 0x70, 0, 0, 0))

        def ss_new(p, mode):
            self.w64(p, self.vt + 0x18)
            self.w64(p + 0x10, self.vt + 0x38)
            self.w64(p + 0x80 + 0x10, 0)
            self.w32(p + 0x80 + 0x18, 0x1002)
            self.w8(p + 0x80 + 0xE0, 0x20)
            self.streams[p] = b""
        for c in ("C1", "C2"):
            on(SS + c + "ESt13_Ios_Openmode", 2, ss_new)

        def ss_del(p):
            self.streams.pop(p, None)
        for c in ("D1", "D2"):
            on(SS + c + "Ev", 1, ss_del)

        def owner(o):
            for k in (o, o - 0x10, o - 0x18, o - 0x80):
                if k in self.streams:
                    return k
            raise Stop("a stream that nobody made: %#x" % o)

        def put(o, t):
            p = owner(o)
            io_ = p + 0x80
            w = self.u64(io_ + 0x10)
            if len(t) < w:
                fill = bytes([self.u8(io_ + 0xE0)]) * (w - len(t))
                left = (self.u32(io_ + 0x18) & 0xB0) == 0x20
                t = t + fill if left else fill + t
            self.w64(io_ + 0x10, 0)
            self.streams[p] += t
            return o

        def num(o, v):
            p = owner(o)
            base = self.u32(p + 0x80 + 0x18) & 0x4A
            up = self.u32(p + 0x80 + 0x18) & 0x4000
            t = b"%x" % v if base == 8 else (b"%o" % v if base == 0x40 else b"%d" % v)
            return put(o, t.upper() if up else t)
        on("_ZNSolsEj", 2, lambda o, v: num(o, v & 0xFFFFFFFF))
        on("_ZNSolsEi", 2, lambda o, v: num(o, s32(v)))
        on("_ZNSolsEm", 2, num)
        on("_ZNSolsEl", 2, lambda o, v: num(o, s64(v)))
        on("_ZNSolsEt", 2, lambda o, v: num(o, v & 0xFFFF))
        on("_ZNSolsEs", 2, lambda o, v: num(o, (v & 0xFFFF) - ((v & 0x8000) << 1)))
        on("_ZNSo9_M_insertImEERSoT_", 2, num)
        on("_ZNSo9_M_insertIlEERSoT_", 2, lambda o, v: num(o, s64(v)))
        CT = "_ZStlsISt11char_traitsIcEERSt13basic_ostreamIcT_ES5_"
        on(CT + "c", 2, lambda o, c: put(o, bytes([c & 0xFF])))
        on(CT + "PKc", 2, lambda o, q: put(o, self.cstr(q)))
        on("_ZStlsIcSt11char_traitsIcEERSt13basic_ostreamIT_T0_ES6_St8_SetfillIS3_E", 2, lambda o, c: (self.w8(owner(o) + 0x80 + 0xE0, c), o)[1])
        on("_ZStlsIcSt11char_traitsIcESaIcEERSt13basic_ostreamIT_T0_ES7_RKNSt7__cxx1112basic_stringIS4_S5_T1_EE", 2, lambda o, q: put(o, self.s_get(q)))
        on("_ZSt16__ostream_insertIcSt11char_traitsIcEERSt13basic_ostreamIT_T0_ES6_PKS3_l", 3, lambda o, q, n: put(o, self.rd(q, n) if n else b""))

        def bufstr():
            self.s_new(self.reg(8), self.streams[owner(self.reg(0))])
        on("_ZNKSt7__cxx1115basic_stringbufIcSt11char_traitsIcESaIcEE3strEv", 0, bufstr)
        on("_ZNKSt7__cxx1118basic_stringstreamIcSt11char_traitsIcESaIcEE3strEv", 0, bufstr)
        on("_ZNSt7__cxx1115basic_stringbufIcSt11char_traitsIcESaIcEE3strERKNS_12basic_stringIcS2_S3_EE", 2,
           lambda o, q: (self.streams.__setitem__(owner(o), self.s_get(q)), None)[1])

        # what the library's own text patterns (std::regex, compiled into libmpr itself) ask of the C++ library: the plain "C" character classes
        impl = self.data                                        # a locale points to {count, table of parts, their number}; part 0 = the classes
        self.data += 0x40
        self.wr(impl, struct.pack("<QQQQQ", 1, impl + 0x20, 1, 0, 0))
        on("_ZNSt6localeC1Ev", 1, lambda p: (self.w64(p, impl), None)[1])
        on("_ZNSt6localeD1Ev", 1, lambda p: None)
        on("_ZNSt6localeC1ERKS_", 2, lambda p, q: (self.w64(p, self.u64(q)), None)[1])
        on("_ZNSt6localeaSERKS_", 2, lambda p, q: (self.w64(p, self.u64(q)), p)[1])
        on("_ZNKSt6locale2id5_M_idEv", 1, lambda p: 0)
        mask = lambda c: ((0x100 if chr(c).isupper() else 0) | (0x200 if chr(c).islower() else 0) | (0x400 if chr(c).isalpha() else 0)
                          | (0x800 if chr(c).isdigit() else 0) | (0x1000 if chr(c) in "0123456789abcdefABCDEF" else 0)
                          | (0x2000 if chr(c) in " \t\n\v\f\r" else 0) | (0x4000 if 32 <= c < 127 else 0) | (0x8000 if 32 < c < 127 else 0)
                          | (1 if chr(c) in " \t" else 0) | (2 if c < 32 or c == 127 else 0) | (4 if 32 < c < 127 and not chr(c).isalnum() else 0)
                          | (8 if chr(c).isalnum() else 0)) if c < 128 else 0
        tab, ct, vt = self.data, self.data + 0x200, self.data + 0x480
        self.data += 0x600
        self.w64(impl + 0x20, ct)
        self.wr(tab, struct.pack("<256H", *[mask(c) for c in range(256)]))
        self.wr(ct, struct.pack("<QQQQQQQB", vt, 1, 0, 0, 0, 0, tab, 1) + bytes(range(256)) + bytes(range(256)) + b"\1")

        def own(name, nargs, f):
            a = self.next_stub
            self.next_stub += 16
            self.wr_stub(a)
            self.name_at[a] = name
            on(name, nargs, f)
            return a
        low = lambda c: c + 32 if 65 <= c & 0xFF <= 90 else c & 0xFF
        up = lambda c: c - 32 if 97 <= c & 0xFF <= 122 else c & 0xFF
        bad = own("ctype: a function nobody needed so far", 0, lambda: (_ for _ in ()).throw(Stop("ctype range function")))
        run = lambda f: lambda s, a, b: (self.wr(a, bytes(f(c) for c in self.rd(a, b - a))) if b > a else None, b)[1]
        self.wr(vt, struct.pack("<10Q", bad, bad, own("ctype toupper", 2, lambda s, c: up(c)), own("ctype toupper, many", 3, run(up)),
                                own("ctype tolower", 2, lambda s, c: low(c)), NATIVE + AT["lower"],
                                own("ctype widen", 2, lambda s, c: c & 0xFF), bad, own("ctype narrow", 3, lambda s, c, d: c & 0xFF), bad))
        co = self.data
        self.data += 0x40
        for n, v in (("ctype", ct), ("collate", co)):
            uc.mem_write(NATIVE + AT[n] + 8, struct.pack("<Q", v))
        on("_ZNKSt5ctypeIcE13_M_widen_initEv", 1, lambda p: None)

        def transform(s, a, b):
            self.s_new(self.reg(8), self.rd(a, b - a) if b > a else b"")
        uc.mem_write(NATIVE + AT["transform, long"], struct.pack("<Q", own("collate transform, long", 3, transform)))
        IS = "_ZNSt7__cxx1119basic_istringstreamIcSt11char_traitsIcESaIcEE"
        self.ins = {}

        def is_new(p, q, mode):
            self.w64(p, self.vt + 0x18 + 0x40)
            self.w32(p + 0x78 + 0x18, 0x1002)
            self.w32(p + 0x78 + 0x20, 0)
            self.ins[p] = self.s_get(q)
        self.wr(self.vt + 0x40, struct.pack("<Q", 0x78))
        on(IS + "C1ERKNS_12basic_stringIcS2_S3_EESt13_Ios_Openmode", 3, is_new)
        on(IS + "D1Ev", 1, lambda p: (self.ins.pop(p, None), None)[1])

        def is_long(p, q):
            t = self.ins[p]
            base = {8: 16, 0x40: 8}.get(self.u32(p + 0x78 + 0x18) & 0x4A, 10)
            self.w64(q, int(t, base))
            return p
        on("_ZNSirsERl", 2, is_long)
        on("atoi", 1, lambda p: self._strtol(p, 0, 10))

        # the card's file system: files in memory, by name
        self.files, self.handles = {}, {}

        def fopen(path, out):
            h = self.zalloc(16)
            self.handles[h] = [self.files.setdefault(self.cstr(path), bytearray()), 0]
            self.w64(out, h)
            return 0

        def fseek(h, off, whence, out):
            f = self.handles[h]
            pos = s64(off) + (0, f[1], len(f[0]))[whence & 3]
            if pos < 0:
                return 2
            f[1] = pos
            if out:
                self.w64(out, pos)
            return 0

        def fread(h, buf, n):
            f = self.handles[h]
            b = bytes(f[0][f[1]:f[1] + (n & 0xFFFFFFFF)])
            if b:
                self.wr(buf, b)
            f[1] += len(b)
            return len(b)

        def fwrite(h, buf, n):
            f = self.handles[h]
            n &= 0xFFFFFFFF
            if n:
                if len(f[0]) < f[1]:
                    f[0].extend(bytes(f[1] - len(f[0])))
                f[0][f[1]:f[1] + n] = self.rd(buf, n)
                f[1] += n
            return n
        on("Fsys_Open", 2, fopen)
        on("Fsys_Seek", 4, fseek)
        on("Fsys_Read", 3, fread)
        on("Fsys_Write", 3, fwrite)
        on("Fsys_WriteAndFlush", 3, fwrite)
        on("Fsys_Flush", 1, lambda h: 0)
        on("Fsys_Close", 1, lambda h: (self.handles.pop(h), 0)[1])
        on("osal_valloc_msg_wait", 4, lambda q, p, n, t: 0xFFFFFFFF)       # no memory for a log message: the camera then goes on without the message

        # the XML parser (expat): the text is read by Python's own expat, and every event is handed to the camera's handlers, one after the other
        self.parsers = {}
        self.xml_ret = self.next_stub
        self.next_stub += 16
        self.wr_stub(self.xml_ret)
        self.tramp[self.xml_ret] = self._xml_next

        def pcreate(enc):
            h = self.zalloc(64)
            self.parsers[h] = {}
            return h
        on("XML_ParserCreate", 1, pcreate)
        on("XML_SetUserData", 2, lambda h, u: (self.parsers[h].__setitem__("u", u), None)[1])
        on("XML_SetElementHandler", 3, lambda h, a, b: (self.parsers[h].update(start=a, end=b), None)[1])
        on("XML_SetCharacterDataHandler", 2, lambda h, c: (self.parsers[h].__setitem__("text", c), None)[1])
        on("XML_ParserFree", 1, lambda h: None)
        on("XML_StopParser", 2, lambda h, r: (self.parsers[h].__setitem__("stopped", True), 1)[1])
        on("XML_Parse", 4, self._xml_parse)

    def wr_stub(self, a):
        self.uc.mem_write(a, struct.pack("<I", 0xD65F03C0) * 4)

    def _xml_parse(self, h, s, n, final):
        ev = []
        q = expat.ParserCreate()
        q.ordered_attributes = True
        q.StartElementHandler = lambda name, at: ev.append(("start", name, at))
        q.EndElementHandler = lambda name: ev.append(("end", name, None))
        q.CharacterDataHandler = lambda t: ev.append(("text", t, None))
        ok = 1
        try:
            q.Parse(self.rd(s, n & 0xFFFFFFFF), True)
        except expat.ExpatError:
            ok = 0
        self.xml = {"h": h, "ev": ev, "ret": self.reg(30), "ok": ok}
        self._xml_next()

    def _xml_next(self):
        st = self.xml
        p = self.parsers[st["h"]]
        uc = self.uc
        if p.get("stopped"):
            st["ev"], st["ok"] = [], 0
        while st["ev"]:
            kind, name, at = st["ev"].pop(0)
            if not p.get(kind):
                continue
            b = name.encode("utf-8")
            q = self.alloc(len(b) + 1)
            self.wr(q, b + b"\0")
            uc.reg_write(X[0], p["u"])
            uc.reg_write(X[1], q)
            if kind == "start":
                ptrs = []
                for v in at:
                    w = v.encode("utf-8")
                    r = self.alloc(len(w) + 1)
                    self.wr(r, w + b"\0")
                    ptrs.append(r)
                v = self.alloc(8 * len(ptrs) + 8)
                self.wr(v, struct.pack("<%dQ" % (len(ptrs) + 1), *ptrs, 0))
                uc.reg_write(X[2], v)
            elif kind == "text":
                uc.reg_write(X[2], len(b))
            uc.reg_write(X[30], self.xml_ret)
            uc.reg_write(PC, p[kind])
            return
        uc.reg_write(X[0], st["ok"])
        uc.reg_write(X[30], st["ret"])
        uc.reg_write(PC, st["ret"])

    def _strtol(self, p, endp, base):
        t = self.cstr(p)
        k = 0
        while k < len(t) and t[k:k + 1].isspace():
            k += 1
        j = k + (t[k:k + 1] in (b"+", b"-"))
        dig = b"0123456789abcdefghijklmnopqrstuvwxyz"[:base & 0xFF]
        m = j
        while m < len(t) and t[m:m + 1].lower() in [dig[i:i + 1] for i in range(len(dig))]:
            m += 1
        if endp:
            self.w64(endp, p + (m if m > j else 0))
        return int(t[k:m], base & 0xFF) if m > j else 0

    def _snprintf(self, buf, n, fmt, *a):
        f = self.cstr(fmt).decode("latin-1")
        out, args, k = "", list(a), 0
        while k < len(f):
            if f[k] != "%":
                out += f[k]
                k += 1
                continue
            j = k + 1
            while f[j] in "0123456789.-+# lhz":
                j += 1
            spec, conv = f[k + 1:j].replace("l", "").replace("h", "").replace("z", ""), f[j]
            k = j + 1
            if conv == "%":
                out += "%"
                continue
            if not args:
                raise Stop("snprintf with more values than the stand-in takes: %r" % f)
            v = args.pop(0)
            if conv in "di":
                v = v - ((v >> 63) << 64) if "l" in f[k - 4:k] else (v & 0xFFFFFFFF) - ((v & 0x80000000) << 1)
                out += ("%" + spec + "d") % v
            elif conv in "uxX":
                out += ("%" + spec + conv.replace("u", "d")) % (v if "l" in f[k - 4:k] else v & 0xFFFFFFFF)
            elif conv == "s":
                out += ("%" + spec + "s") % self.cstr(v).decode("latin-1")
            elif conv == "c":
                out += chr(v & 0xFF)
            else:
                raise Stop("snprintf %%%s" % conv)
        b = out.encode("latin-1")
        if n:
            self.wr(buf, b[:n - 1] + b"\0")
        return len(b)


if __name__ == "__main__":
    import os
    import subprocess
    import sys
    import tempfile
    from pathlib import Path
    here = Path(__file__).resolve().parent                      # the machine code above is what emu_native.S gives (needs zig, see build_clipinfo.py)
    text = next(x for x in (here / "emu_native.S", here / "src" / "emu_native.S") if x.is_file())
    with tempfile.TemporaryDirectory() as td:
        o = Path(td) / "n.o"
        subprocess.run([os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", "cc", "-target", "aarch64-linux-gnu", "-c", str(text), "-o", str(o)], check=True)
        with open(o, "rb") as f:
            same = ELFFile(f).get_section_by_name(".text").data() == MACHINE
    print("the machine code is %s" % ("the source's" if same else "NOT the source's"))
    sys.exit(0 if same else 1)
