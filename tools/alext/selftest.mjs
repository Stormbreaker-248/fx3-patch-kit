// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

// alext selftest: the examples, the builder, packing, signing, the package reader and the checker's refusals, on files
// made in memory. Run by `npm run check` in apps/desktop. Writes no file.

import { createHash, createPrivateKey } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  BLOCK_BYTES,
  buildSource,
  CATALOGUE_SIG_FORMAT,
  catalogueMessage,
  catalogueProblem,
  checkExtension,
  CODES,
  FORMAT,
  forkFiles,
  keygen,
  listing,
  loadFolder,
  loadPackage,
  MANIFEST_KEYS,
  OP_KEYS,
  pack,
  PackageError,
  pretty,
  RELEASE_KEYS,
  scaffoldFiles,
  signCatalogue,
  signedMessage,
  signFiles,
  slotsFor,
  slotsFrom,
  coreForUse,
  BODY_SLOTS,
  CORE_SLOTS,
  TARGET_KEYS,
  verifyCatalogue,
  verifySignature,
} from "./lib.mjs";
import { parseCube, runTransform } from "./transforms.mjs";
import { crc32, writeZip } from "./zip.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "..", "..");
const LOOK = join(REPO, "extensions", "examples", "example.slide-look");
const FRAME = join(REPO, "extensions", "examples", "example.rec-frame-colour");

const results = [];
function test(name, fn) {
  try {
    fn();
    results.push({ name, ok: true });
  } catch (e) {
    results.push({ name, ok: false, why: e.message });
  }
}
function assert(cond, text) {
  if (!cond) throw new Error(text);
}
const codes = (report) => report.items.map((i) => i.code);
const has = (report, code) => assert(codes(report).includes(code), `expected ${code}, got ${codes(report).join(", ") || "nothing"}`);
const clean = (report) => assert(report.ok, `errors: ${report.errors.map((e) => `${e.code} ${e.where}: ${e.text}`).join("; ")}`);

/** An extension in memory, from the frame example with changes. */
function variant(change, base = FRAME) {
  const loaded = loadFolder(base);
  const files = new Map(loaded.files);
  const m = JSON.parse(files.get("extension.json").toString("utf8"));
  const targets = Object.fromEntries([...files].filter(([n]) => n.startsWith("targets/")).map(([n, b]) => [n, JSON.parse(b.toString("utf8"))]));
  change(m, targets, files);
  files.set("extension.json", Buffer.from(JSON.stringify(m)));
  for (const [n, t] of Object.entries(targets)) files.set(n, Buffer.from(JSON.stringify(t)));
  return { files, signature: null, skipped: [], from: "folder" };
}
const checked = (loaded) => checkExtension(loaded);

export function selftest({ quiet = false } = {}) {
  const look = checked(loadFolder(LOOK));
  const frame = checked(loadFolder(FRAME));

  test("both examples check with no errors", () => {
    clean(look.report);
    clean(frame.report);
    has(look.report, "W_STATUS");
  });

  test("build: both examples, two cameras", () => {
    const { source, report, estimate } = buildSource([look.ext, frame.ext], {
      targets: [{ model: "EXAMPLE-0", firmware: "1.00" }, { model: "EXAMPLE-1", firmware: "2.00" }],
      options: {},
    });
    clean(report);
    has(report, "W_TARGET");
    assert(source.targets.length === 2, "two targets");
    const [t0, t1] = source.targets;
    assert(t0.firmware === "EXAMPLE0_1.00" && t0.core_api_min === 1 && t1.core_api_min === 2, "version_txt and core API");
    const lookMod = t0.modules[0];
    assert(lookMod.name === "slide_look" && lookMod.version === 0x000100, "module name and version 0.1.0 = 256");
    const writes = lookMod.ops.filter((o) => o.op === "write");
    assert(writes.length === 4 && writes[3].addr === "0x3000" && writes[3].new.length === (14739 - 3 * 4096) * 2, "14,739-byte table split at 4,096");
    assert(writes.every((w) => w.file === ".data" && /^0+$/.test(w.old)), "alloc writes go to .data over zeros");
    const ptr = lookMod.ops.find((o) => o.op === "ptr");
    assert(ptr.new.file === ".data" && ptr.new.off === 0 && ptr.old.file === "appFw.so" && ptr.old.off === 0x512040, "pointer swap");
    assert(t1.modules.every((m) => m.ops[0].op === "when" && m.ops[0].choice === 1), "one choice group, numbered 1");
    assert(estimate === 57344, `size estimate ${estimate}`);
  });

  test("options: soft mix and the red choice", () => {
    const full = buildSource([look.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} }).source;
    const soft = buildSource([look.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: { "example.slide-look": { strength: "soft" } } }).source;
    assert(JSON.stringify(full) !== JSON.stringify(soft), "soft differs from full");
    const red = buildSource([frame.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: { "example.rec-frame-colour": { colour: "red" } } });
    has(red.report, "E_TARGET");
    const bad = buildSource([frame.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: { "example.rec-frame-colour": { colour: "blue" } } });
    has(bad.report, "E_OPTION");
  });

  test("same input, same output (build and pack)", () => {
    const req = { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} };
    assert(JSON.stringify(buildSource([look.ext, frame.ext], req).source) === JSON.stringify(buildSource([look.ext, frame.ext], req).source), "build");
    const f = loadFolder(LOOK).files;
    assert(pack(f).equals(pack(f)), "pack");
  });

  test("pack, read back, sign, verify; a changed byte is refused", () => {
    const files = loadFolder(LOOK).files;
    const k = keygen();
    const signed = pack(files, signFiles(files, k.pem));
    const back = loadPackage(signed);
    assert(listing(back.files).equals(listing(files)), "same files after a round trip");
    const c = checkExtension(back);
    clean(c.report);
    assert(c.ext.signer === k.pub, "signer is the key");
    const other = keygen();
    assert(verifySignature(back.files, back.signature).key !== other.pub, "another key is told apart");
    const tampered = new Map(back.files);
    const cube = Buffer.from(tampered.get("resources/slide.cube"));
    cube[cube.length - 3] ^= 1;
    tampered.set("resources/slide.cube", cube);
    const t = checkExtension(loadPackage(pack(tampered, back.signature)));
    has(t.report, "E_SIGNATURE");
    has(t.report, "E_HASH");
    const unsigned = checkExtension(loadPackage(pack(files)));
    has(unsigned.report, "W_UNSIGNED");
  });

  test("the arcanelantern name needs a listed release key", () => {
    // RELEASE_KEYS holds public keys only (64 hex digits, lower case), on one line: the core's test reads that line.
    assert(RELEASE_KEYS.every((k) => /^[0-9a-f]{64}$/.test(k)), "each release key is 64 lower-case hex digits");
    const own = variant((m) => (m.id = "arcanelantern.rec-frame-colour"));
    has(checked(own).report, "E_ID");
    const k = keygen();
    const signed = loadPackage(pack(own.files, signFiles(own.files, k.pem)));
    const byAnyone = checkExtension(signed);
    assert(byAnyone.ext.signer === k.pub, "it is signed, by a key that is not a release key");
    has(byAnyone.report, "E_ID");
    has(checkExtension(signed, { releaseKeys: [keygen().pub] }).report, "E_ID");
    clean(checkExtension(signed, { releaseKeys: [k.pub] }).report);
    clean(checkExtension(loadPackage(pack(loadFolder(FRAME).files, signFiles(loadFolder(FRAME).files, k.pem)))).report);
  });

  test("signature test vector (FORMAT.md section 7)", () => {
    // RFC 8032 section 7.1 TEST 1 secret key; Ed25519 is deterministic, so the signature is fixed.
    const seed = Buffer.from("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60", "hex");
    const der = Buffer.concat([Buffer.from("302e020100300506032b657004220420", "hex"), seed]);
    const pem = createPrivateKey({ key: der, format: "der", type: "pkcs8" }).export({ type: "pkcs8", format: "pem" });
    const files = new Map([
      ["extension.json", Buffer.from("{}\n")],
      ["resources/a.bin", Buffer.from([0, 1, 2, 3])],
    ]);
    assert(
      signedMessage(files).toString("hex") === "4e8968007d92bf63b1a96c95df44fc354a848ef2a8283039e025d333b8fed481abb5cadf6f1e8d7b18cf5f10fccd50b4",
      "signed message",
    );
    const sig = JSON.parse(signFiles(files, pem).toString("utf8"));
    assert(sig.format === "alext-sig/1" && sig.key === "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "RFC 8032 TEST 1 public key");
    assert(
      sig.signature === "dac7379e85d39748083c836fd2e5e46aa131abc183270b650e43f080a94c79d71f472470c98686a10adb2e1dd2f80f8ac15f15b21eb5f01ca1b7fba11595710c",
      "signature",
    );
  });

  test("the catalogue file: signed, verified, its own domain, and a test vector the app's core checks too", () => {
    const seed = Buffer.from("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60", "hex");
    const der = Buffer.concat([Buffer.from("302e020100300506032b657004220420", "hex"), seed]);
    const pem = createPrivateKey({ key: der, format: "der", type: "pkcs8" }).export({ type: "pkcs8", format: "pem" });
    const bytes = Buffer.from('{"format":"alcatalogue/1","features":[],"cameras":[],"content":"0000000000000000"}\n');
    assert(catalogueProblem(bytes) === null, "a sound catalogue file");
    for (const bad of ["{}", "[]", "x", '{"format":"alsites/1","features":[],"cameras":[],"content":"x"}'])
      assert(catalogueProblem(Buffer.from(bad)) !== null, `refused: ${bad}`);
    assert(
      catalogueMessage(bytes).toString("hex") === "fc50b79998879fac9fb9f56f296f7f5bd51eaf35b28d0d1aad8c4ceb3ac28b0ea51c48abef74ae66bac3f82efac81b46",
      "signed message",
    );
    const sigBuf = signCatalogue(bytes, pem);
    const sig = JSON.parse(sigBuf.toString("utf8"));
    assert(sig.format === CATALOGUE_SIG_FORMAT && sig.key === "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "RFC 8032 TEST 1 public key");
    assert(
      sig.signature === "5e057833e1296aa2241091bc4285ef5b904c5c183ed105ed7ddc38fe5c6d5f2d203c793484f8b8a6f16ab6071290d4b999092f5fc6b53a0d68673d90bdfa5208",
      "signature (apps/desktop/src-tauri/src/catalogue.rs checks the same vector)",
    );
    const v = verifyCatalogue(bytes, sigBuf);
    assert(v.ok && !v.release, "sound, and not a release key");
    assert(verifyCatalogue(bytes, sigBuf, { releaseKeys: [sig.key] }).release, "a listed key is a release key");
    const changed = Buffer.from(bytes);
    changed[changed.length - 3] ^= 1;
    assert(!verifyCatalogue(changed, sigBuf).ok, "a changed byte is refused");
    const forged = Buffer.from(JSON.stringify({ ...sig, sha256: createHash("sha256").update(changed).digest("hex") }));
    assert(verifyCatalogue(changed, forged).problem === "the signature doesn't match this file", "a sig file with the new hash still fails");
    // An extension's signature over the same bytes cannot pass as the catalogue's: the domains differ.
    const asExt = JSON.parse(signFiles(new Map([["catalogue.json", bytes]]), pem).toString("utf8"));
    assert(!verifyCatalogue(bytes, Buffer.from(JSON.stringify({ ...sig, signature: asExt.signature }))).ok, "an extension signature is refused");
    assert(!verifyCatalogue(bytes, Buffer.from(JSON.stringify({ ...sig, extra: 1 }))).ok, "a field too many is refused");
  });

  test("the package reader refuses hostile files", () => {
    const ok = new Map([["extension.json", Buffer.from("{}")]]);
    const refuse = (buf, what) => {
      try {
        loadPackage(buf);
      } catch (e) {
        if (e instanceof PackageError) return;
        throw e;
      }
      throw new Error(`accepted ${what}`);
    };
    refuse(writeZip(new Map([["../evil", Buffer.from("x")]])), "a path out of the folder");
    refuse(writeZip(new Map([["targets/.hidden", Buffer.from("x")]])), "a dot file");
    refuse(writeZip(new Map([["C:/x", Buffer.from("x")]])), "a drive letter");
    const zip = writeZip(ok);
    refuse(Buffer.concat([zip, Buffer.from("comment")]), "trailing bytes");
    const twice = Buffer.from(writeZip(new Map([["a.json", Buffer.from("1")], ["b.json", Buffer.from("2")]])));
    const at = twice.indexOf("b.json", twice.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02])));
    twice.write("a", at);
    refuse(twice, "a name twice (and a local header that differs)");
    const crc = Buffer.from(zip);
    crc.writeUInt32LE((crc32(Buffer.from("{}")) ^ 1) >>> 0, 14);
    crc.writeUInt32LE((crc32(Buffer.from("{}")) ^ 1) >>> 0, crc.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02])) + 16);
    refuse(crc, "a wrong CRC");
    const enc = Buffer.from(zip);
    enc.writeUInt16LE(0x0801, enc.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02])) + 8);
    refuse(enc, "encryption");
    refuse(Buffer.from("not a zip at all, but long enough to have an end"), "not a ZIP");
  });

  test("the checker's refusals", () => {
    const cases = [
      ["E_ID", (m) => (m.id = "Example")],
      ["E_ID", (m) => (m.id = "arcanelantern.fake")],
      ["E_FORMAT", (m) => (m.format = "alext/2")],
      ["E_VERSION", (m) => (m.version = "1.0")],
      ["E_VERSION", (m) => (m.version = "1.256.0")],
      ["E_CREDIT", (m) => (m.authors = [])],
      ["E_CREDIT", (m) => (m.based_on = [{ what: "x", by: "y", licence: "MIT" }])],
      ["E_MANIFEST", (m) => (m.colour = "red")],
      ["E_MANIFEST", (m) => (m.routes = ["usb"])],
      ["E_STATUS", (m) => (m.targets[0].status = "works")],
      ["E_TARGET", (m) => (m.targets[1].model = "EXAMPLE-0") && (m.targets[1].firmware = "1.00")],
      ["E_OPTION", (m, t) => delete t["targets/EXAMPLE-0_1.00.json"].values.colour.green],
      ["E_OPTION", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].modules[0].if = { option: "colour", not: "blue" })],
      ["E_OP", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].modules[0].ops[0].op = "poke")],
      ["E_OP", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].modules[0].ops[1].old = "e826")],
      ["E_OP", (m, t) => delete t["targets/EXAMPLE-0_1.00.json"].modules[0].ops[1].old],
      ["E_OP", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].modules[0].ops[0].bytes = "52454346524X")],
      ["E_OP", (m, t) => t["targets/EXAMPLE-1_2.00.json"].modules[0].ops.reverse()],
      ["E_OP", (m, t) => t["targets/EXAMPLE-0_1.00.json"].modules[0].ops.push({ op: "wait", ms: 5000 })],
      ["E_LIMIT", (m, t) => (t["targets/EXAMPLE-1_2.00.json"].modules[0].ops[0].bytes = "00".repeat(65))],
      ["E_SPACE", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].modules[0].ops[1].file = ".data")],
      ["E_SPACE", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].modules[0].ops[1].reg = 0)],
      ["E_CLASS", (m, t) => t["targets/EXAMPLE-0_1.00.json"].modules[0].ops.push({ op: "load", space: "vcd", addr: "0x0", blob: "00" })],
      ["E_CLASS", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].allocs = [{ name: "c", slot: "code", bytes: 16 }])],
      ["E_NAME", (m, t) => (t["targets/EXAMPLE-1_2.00.json"].modules[1].name = "rec_frame_colour_ntsc")],
      ["E_NAME", (m, t) => (t["targets/EXAMPLE-0_1.00.json"].modules[0].name = "a name with spaces")],
      ["E_FILES", (m, t, f) => f.delete("README.md")],
      ["E_FILES", (m, t, f) => f.set("targets/extra.json", Buffer.from("{}"))],
      ["E_FILES", (m, t, f) => f.set("payload.bin", Buffer.from("x"))],
      ["W_LICENCE", (m) => (m.based_on = [{ what: "a look", by: "Arcane Lantern", licence: "GPL-3.0-only", changes: "ported" }]) && (m.licence = "MIT")],
      ["W_TODO", (m) => (m.based_on = [{ what: "a look", by: "someone", licence: "MIT", changes: "TODO: say" }])],
      ["W_GUARD", (m, t) => t["targets/EXAMPLE-0_1.00.json"].modules[0].ops.shift()],
      ["W_CODE", (m) => (m.class = "code")],
      ["W_SPACE", (m, t) => t["targets/EXAMPLE-0_1.00.json"].modules[0].ops.push({ op: "guard", space: "cp", addr: "0x108000", bytes: "00" })],
      ["W_WAKE", (m, t) => (m.when = ["session"]) && t["targets/EXAMPLE-0_1.00.json"].modules[0].ops.push({ op: "write", space: "cp", addr: "0x108000", old: "00", new: "01" })],
    ];
    cases.forEach(([code, change], i) => {
      const { report } = checked(variant(change));
      try {
        has(report, code);
      } catch (e) {
        throw new Error(`case ${i + 1}: ${e.message}`);
      }
    });
  });

  test("transforms: a bad setting, a 1D file, and the reserved wasm", () => {
    const cases = [
      (t) => (t.modules[0].ops[1].new.params.grid = 1),
      (t) => (t.modules[0].ops[1].new.params.bits = 11),
      (t) => (t.modules[0].ops[1].new.params.bits = 12),
      (t) => (t.modules[0].ops[1].new.params.colour = 1),
      (t) => (t.modules[0].ops[1].new.transform = "wasm"),
      (t) => (t.modules[0].ops[1].new.params.mix.map = { full: 1 }),
      (t) => (t.modules[0].ops[1].new.len = 999999),
    ];
    cases.forEach((change, i) => {
      const { report } = checked(variant((m, t) => change(t["targets/EXAMPLE-0_1.00.json"]), LOOK));
      assert(codes(report).some((c) => c === "E_TRANSFORM" || c === "E_OP"), `case ${i + 1}: ${codes(report).join(", ")}`);
    });
    let refused = false;
    try {
      parseCube("LUT_1D_SIZE 2\n0 0 0\n1 1 1\n");
    } catch {
      refused = true;
    }
    assert(refused, "1D cube refused");
  });

  test("cube: identity, resampling, mix, order", () => {
    const id2 = Buffer.from("LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n");
    const t = runTransform("cube", "cube", id2, { grid: 3, bits: 16, pack: "u16le" });
    assert(t.length === 27 * 3 * 2, "27 entries");
    const at = (buf, i, c) => buf.readUInt16LE((i * 3 + c) * 2);
    assert(at(t, 1, 0) === 32768 && at(t, 1, 1) === 0 && at(t, 26, 2) === 65535, "identity resampled 2 -> 3");
    const inv = Buffer.from(`LUT_3D_SIZE 2\n${["1 1 1", "0 1 1", "1 0 1", "0 0 1", "1 1 0", "0 1 0", "1 0 0", "0 0 0"].join("\n")}\n`);
    const half = runTransform("cube", "cube", inv, { grid: 2, bits: 8, pack: "u8", mix: 0.5 });
    assert(half.every((b) => b === 128), "an inverting LUT mixed half-way is mid grey");
    const none = runTransform("cube", "cube", inv, { grid: 2, bits: 8, pack: "u8", mix: 0 });
    assert(none.equals(runTransform("cube", "cube", id2, { grid: 2, bits: 8, pack: "u8" })), "mix 0 is no change");
    const rgb = runTransform("cube", "cube", id2, { grid: 2, bits: 8, pack: "u8" });
    const bgr = runTransform("cube", "cube", id2, { grid: 2, bits: 8, pack: "u8", order: "bgr", fastest: "b" });
    assert(rgb[3] === 255 && rgb[4] === 0 && bgr[3] === 255 && bgr[5] === 0, "entry 1 is red with r fastest, blue with b fastest");
  });

  test("conflicts, order and slots", () => {
    const twin = checked(variant((m) => (m.id = "example.rec-frame-twin")));
    clean(twin.report);
    const r1 = buildSource([frame.ext, twin.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} }).report;
    has(r1, "E_CONFLICT");
    const ex = checked(variant((m) => (m.id = "example.rec-frame-alt") && (m.conflicts = ["example.slide-look"])));
    has(buildSource([look.ext, ex.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} }).report, "E_CONFLICT");
    const a = checked(variant((m) => (m.id = "example.a") && (m.after = ["example.b"])));
    const b = checked(variant((m) => (m.id = "example.b") && (m.after = ["example.a"])));
    has(buildSource([a.ext, b.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} }).report, "E_ORDER");
    const after = checked(variant((m, t) => (m.id = "example.after-look") && (m.after = ["example.slide-look"]) && (t["targets/EXAMPLE-0_1.00.json"].modules[0].name = "frame2"), FRAME));
    const built = buildSource([after.ext, look.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} });
    clean(built.report);
    assert(built.source.targets[0].modules[0].name === "slide_look", "after puts the look first");
    has(buildSource([look.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {}, slots: { data: 8192, code: 0 } }).report, "E_SLOT");
    const real = checked(variant((m, t, f) => {
      m.targets[0].model = "ILCE-7M4";
      m.targets[0].firmware = "6.02";
      m.targets[0].file = "targets/ILCE-7M4_6.02.json";
      const tj = t["targets/EXAMPLE-0_1.00.json"];
      tj.model = "ILCE-7M4";
      tj.firmware = "6.02";
      t["targets/ILCE-7M4_6.02.json"] = tj;
      delete t["targets/EXAMPLE-0_1.00.json"];
      f.delete("targets/EXAMPLE-0_1.00.json");
    }, LOOK));
    clean(real.report);
    has(buildSource([real.ext], { targets: [{ model: "ILCE-7M4", firmware: "6.02" }], options: {} }).report, "E_SLOT");
  });

  test("real slots: the Alpha 7 IV's loader, its cores, and the kit's share", () => {
    const VT = "30181_18.2026041801";
    const a7iv = slotsFor("ILCE-7M4", VT, 2);
    assert(a7iv && a7iv.code === 65536 && a7iv.data === 16384, "A7 IV 6.02, core API 2: 64 KiB code, 16 KiB data");
    const api3 = slotsFor("ILCE-7M4", VT, 3);
    assert(api3.code === 65536 && api3.data === 1048576, "core API 3: 64 KiB code, 1 MiB data");
    const newest = slotsFor("ILCE-7M4", VT);
    assert(newest.code === 61440 && newest.data === 1044480 && JSON.stringify(slotsFor("ILCE-7M4", VT, 4)) === JSON.stringify(newest),
      "core API 4 (the newest): the loader keeps the last 4 KiB of each slot");
    const rows = JSON.parse(readFileSync(join(REPO, "catalogue", "platform", "core_api.json"), "utf8")).slots;
    assert(JSON.stringify(CORE_SLOTS) === JSON.stringify(rows) && BODY_SLOTS.some((b) => b.model === "ILCE-7M4" && b.firmware === "6.02" && b.version_txt === VT && b.cores === CORE_SLOTS),
      "the slot sizes and the bodies with a loader are the catalogue's (platform/core_api.json, each platform.json)");
    assert(coreForUse("ILCE-7M4", VT, { code: 8192, data: 16384 }) === 1 && coreForUse("ILCE-7M4", VT, { code: 8192, data: 16384 }, 2) === 2
      && coreForUse("ILCE-7M4", VT, { code: 0, data: 16385 }) === 3 && coreForUse("ILCE-7M4", VT, { code: 0, data: 16385 }, 4) === 4
      && coreForUse("ILCE-7M4", VT, { code: 0, data: 1048577 }) === null && coreForUse("ILCE-7M4", VT, { code: 65537, data: 0 }) === null,
      "the oldest core that holds the blocks");
    // What core API 3 would hold but core API 4 doesn't fits no card: a camera may carry the newer loader.
    assert(coreForUse("ILCE-7M4", VT, { code: 0, data: 1044481 }) === null && coreForUse("ILCE-7M4", VT, { code: 61441, data: 0 }) === null
      && coreForUse("ILCE-7M4", VT, { code: 61440, data: 1044480 }, 3) === 3, "blocks must fit every core from the one asked for on");
    assert(JSON.stringify(slotsFrom("ILCE-7M4", VT, 1)) === JSON.stringify({ code: 61440, data: 16384 })
      && JSON.stringify(slotsFrom("ILCE-7M4", VT, 3)) === JSON.stringify({ code: 61440, data: 1044480 }) && slotsFrom("ILME-FX3", "anything") === null,
      "what a card can count on: the least that the core asked for and every newer one lend");
    assert(slotsFor("ILCE-7M4", "30181_18.2026010101") === null && slotsFor("ILME-FX3", "anything") === null, "other firmware or bodies: no loader known");
    const toA7iv = (bytes) =>
      checked(
        variant((m, t, f) => {
          Object.assign(m.targets[0], { model: "ILCE-7M4", firmware: "6.02", file: "targets/ILCE-7M4_6.02.json" });
          const tj = t["targets/EXAMPLE-0_1.00.json"];
          Object.assign(tj, { model: "ILCE-7M4", firmware: "6.02", version_txt: "30181_18.2026041801" });
          if (bytes) tj.allocs[0].bytes = bytes;
          t["targets/ILCE-7M4_6.02.json"] = tj;
          delete t["targets/EXAMPLE-0_1.00.json"];
          f.delete("targets/EXAMPLE-0_1.00.json");
        }, LOOK),
      );
    const fits = toA7iv();
    clean(fits.report);
    const req = { targets: [{ model: "ILCE-7M4", firmware: "6.02" }], options: {} };
    const alone = buildSource([fits.ext], req);
    clean(alone.report);
    const d = alone.plan[0].slots.data;
    assert(d.size === 16384 && d.kit === 0 && d.extensions === 14739 && d.free === 16384 - 14739, `data slot plan ${JSON.stringify(d)}`);
    assert(alone.source.targets[0].core_api_min === 1 && alone.plan[0].core_api_why.length === 0, "it fits the oldest core's slots: core API 1");
    // The kit's De-Squeeze menu takes two code pages and one data page: beside it, the 14,739-byte table needs the 1 MiB data slot.
    const beside = buildSource([fits.ext], { ...req, kitUses: { code: 8192, data: 4096 } });
    clean(beside.report);
    const bd = beside.plan[0].slots.data;
    assert(beside.source.targets[0].core_api_min === 3 && beside.plan[0].core_api_why.some((w) => w.includes("1 MiB data slot"))
      && bd.size === 1044480 && bd.kit === 4096 && bd.free === 1044480 - 4096 - 14739, `beside the kit: core API 3 ${JSON.stringify(beside.plan[0])}`);
    // A 33-point 16-bit table fits core API 3's data slot; one byte past what the newest core lends fits no loader.
    const big = toA7iv(215622);
    clean(big.report);
    assert(buildSource([big.ext], req).source.targets[0].core_api_min === 3, "a 33-point 16-bit table: core API 3");
    has(toA7iv(1048577).report, "E_SLOT");
    has(toA7iv(1044481).report, "E_SLOT");
    clean(toA7iv(1044480).report);
    // Slot sizes given by hand raise nothing.
    assert(buildSource([big.ext], { ...req, slots: { code: 65536, data: 1048576 } }).source.targets[0].core_api_min === 1, "--slots: no core raised");
  });

  test("check: a compiled check, and core API 4", () => {
    const T = "targets/EXAMPLE-0_1.00.json";
    const req = { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} };
    const withOp = (op) => checked(variant((m, t) => t[T].modules[0].ops.push(op)));
    const good = withOp({ op: "check", space: "cp", check: "dmm_units_free", bytes: "3e0400003e040000b8040000" });
    clean(good.report);
    has(good.report, "W_SPACE");
    const built = buildSource([good.ext], req);
    clean(built.report);
    const t0 = built.source.targets[0];
    const rec = t0.modules.flatMap((m) => m.ops).filter((o) => o.op === "check");
    assert(rec.length === 1 && JSON.stringify(rec[0]) === JSON.stringify({ op: "check", space: "cp", check: "dmm_units_free", bytes: "3e0400003e040000b8040000" }),
      `the record as the card builder takes it: ${JSON.stringify(rec)}`);
    assert(t0.core_api_min === 4 && built.plan[0].core_api_why.some((w) => w.includes("check")), "a check asks for core API 4");
    const plain = buildSource([frame.ext], req);
    assert(plain.source.targets[0].core_api_min < 4, "without one, no core API 4");
    const cp = buildSource([withOp({ op: "guard", space: "cp", addr: "0x108000", bytes: "00" }).ext], req);
    clean(cp.report);
    assert(cp.source.targets[0].core_api_min === 4, "a record in the coprocessor space asks for core API 4 too");
    has(withOp({ op: "check", space: "app", check: "dmm_units_free", bytes: "00000000" }).report, "E_SPACE");
    has(withOp({ op: "check", space: "cp", check: "something_else", bytes: "00000000" }).report, "E_OP");
    has(withOp({ op: "check", space: "cp", check: "dmm_units_free", bytes: "000000" }).report, "E_LIMIT");
    has(withOp({ op: "check", space: "cp", check: "dmm_units_free", bytes: "00".repeat(260) }).report, "E_LIMIT");
    has(withOp({ op: "check", space: "cp", check: "dmm_units_free", addr: "0x0", bytes: "00000000" }).report, "E_OP");
  });

  test("routes: the card, and a try in RAM", () => {
    const req = { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {} };
    const ram = buildSource([look.ext, frame.ext], { ...req, route: "ram" });
    clean(ram.report);
    assert(ram.plan[0].route === "ram", "the plan says ram");
    const card = buildSource([look.ext, frame.ext], req).source;
    assert(JSON.stringify(ram.source.targets.map((t) => t.modules)) === JSON.stringify(card.targets.map((t) => t.modules)), "the same modules and records for both routes");
    assert(ram.source.try === true && card.try === false, "the ram route's bundle carries the try-out flag; the card's doesn't");
    assert(ram.source.targets.every((t) => t.core_api_min === 3) && card.targets.every((t) => t.core_api_min < 3) && ram.plan[0].core_api_why.includes("a try-out"),
      "a try-out asks for core API 3 (the core that knows the flag)");
    const cardOnly = checked(variant((m) => (m.routes = ["card"])));
    clean(cardOnly.report);
    has(buildSource([cardOnly.ext], { ...req, route: "ram" }).report, "E_ROUTE");
    has(checked(variant((m) => (m.routes = ["card", "usb"]))).report, "E_MANIFEST");
    has(checked(variant((m) => (m.routes = ["ram", "ram"]))).report, "E_MANIFEST");
  });

  test("new: the look, patch and code templates", () => {
    for (const kind of ["look", "patch", "code"]) {
      const c = checked({ files: scaffoldFiles({ kind, id: "jane.thing", author: "Jane", licenceText: "GPL text" }), signature: null, skipped: [], from: "folder" });
      has(c.report, "W_TODO");
      assert(!c.report.ok, `${kind}: a fresh template is refused until its places are filled in`);
    }
    // The code template, filled in as an author would: it checks clean and builds after the kit's own pages.
    const files = scaffoldFiles({ kind: "code", id: "jane.feature", author: "Jane", licenceText: "GPL text" });
    const fill = (name, fn) => files.set(name, Buffer.from(fn(files.get(name).toString("utf8"))));
    const places = ["0x512000", "0x1234560", "0x512008", "0x1234560"]; // guard, the replaced function, the hooked pointer, its stock value
    fill("targets/EXAMPLE-0_1.00.json", (s) =>
      s
        .replace('"version_txt": "TODO"', '"version_txt": "EXAMPLE0_1.00"')
        .replace(/"bytes": "TODO[^"]*"/, '"bytes": "4c55543137000000"')
        .replace(/0xTODO/g, () => places.shift()),
    );
    fill("extension.json", (s) => s.replace("TODO: one line on what it does", "Shows a test pattern"));
    fill("README.md", (s) => s.replace(/TODO/g, "Done"));
    const c = checked({ files, signature: null, skipped: [], from: "folder" });
    clean(c.report);
    has(c.report, "W_CODE");
    assert(!codes(c.report).includes("W_SOURCE"), "the source is in src/");
    const b = buildSource([c.ext], { targets: [{ model: "EXAMPLE-0", firmware: "1.00" }], options: {}, kitUses: { code: 8192, data: 4096 } });
    clean(b.report);
    const ops = b.source.targets[0].modules[0].ops;
    const w = ops.find((o) => o.op === "write");
    assert(w.file === ".code" && w.addr === "0x2000" && w.new === BLOCK_BYTES.toString("hex") && /^0+$/.test(w.old), "the block goes after the kit's two code pages, over zeros");
    const links = ops.filter((o) => o.op === "ptr" && o.file === ".code");
    assert(links.length === 3 && links[0].addr === "0x2008" && links[1].new.file === ".data" && links[1].new.off === 4096 && links[2].new.off === 0x1234560, "link words");
    const hook = ops.at(-1);
    assert(hook.op === "ptr" && hook.file === "appFw.so" && hook.new.file === ".code" && hook.new.off === 0x2020, "the hook enters at +0x20 and is set last");
    assert(b.plan[0].slots.code.extensions === 4096 && b.plan[0].slots.data.extensions === 4096, "one page of each slot");
    const noSource = checked({ files: new Map([...files].filter(([n]) => !n.startsWith("src/"))), signature: null, skipped: [], from: "folder" });
    has(noSource.report, "W_SOURCE");
  });

  test("fork keeps the credit", () => {
    const files = forkFiles(look.ext, { id: "jane.slide-look", author: "Jane" });
    const f = checked({ files, signature: null, skipped: [], from: "folder" });
    clean(f.report);
    has(f.report, "W_TODO");
    const m = f.ext.manifest;
    assert(m.id === "jane.slide-look" && m.authors[0].name === "Jane", "new id and author");
    assert(m.based_on.at(-1).by === "Arcane Lantern" && m.based_on.at(-1).url === "https://github.com/ArcaneLantern" && m.based_on.at(-1).licence === "GPL-3.0-only", "original credited");
    assert(m.licence === "GPL-3.0-only", "licence kept");
  });

  test("schemas know every field the checker knows", () => {
    const schema = (n) => JSON.parse(readFileSync(join(REPO, "schemas", n), "utf8"));
    const man = schema("alext-manifest.schema.json");
    const tgt = schema("alext-target.schema.json");
    const same = (a, b, what) => assert(JSON.stringify([...a].sort()) === JSON.stringify([...b].sort()), `${what}: ${[...a].sort()} vs ${[...b].sort()}`);
    same(Object.keys(man.properties), MANIFEST_KEYS, "manifest fields");
    same(Object.keys(tgt.properties), TARGET_KEYS, "target fields");
    for (const [op, keys] of Object.entries(OP_KEYS)) same(Object.keys(tgt.$defs[`op_${op}`].properties), keys, `${op} fields`);
    assert(man.properties.format.const === FORMAT, "format");
  });

  test("alloc validation rejects hex zero, non-powers, negative, NaN and overflow; cp load warns W_WAKE", () => {
    for (const bad of ["0x0", "0x00", 0, -1, 1.5, Number.NaN, "0xffffffffffffffff", "0x1000001"]) {
      const v = variant((_, ts) => {
        const t = Object.values(ts)[0];
        t.allocs = [{ name: "buf", slot: "data", bytes: bad }];
      });
      has(checked(v).report, "E_SPACE");
    }
    for (const bad of ["0x0", 0, -16, 3, "0x3", 8192, "0x2000", "0x100000000", Number.NaN]) {
      const v = variant((_, ts) => {
        const t = Object.values(ts)[0];
        t.allocs = [{ name: "buf", slot: "data", bytes: 16, align: bad }];
      });
      has(checked(v).report, "E_SPACE");
    }
    // Valid hex bytes and align parse as numbers and build cleanly without NaN.
    const okAlloc = checked(
      variant((_, ts) => {
        const t = Object.values(ts)[0];
        t.allocs = [{ name: "buf", slot: "data", bytes: "0x20", align: "0x20" }];
      }),
    );
    clean(okAlloc.report);
    const cpLoadNoWake = checked(
      variant((m, ts) => {
        m.when = ["session"];
        m.class = "code";
        const t = Object.values(ts)[0];
        t.modules[0].ops = [{ op: "load", space: "cp", addr: "0x108000", bytes: "00112233" }];
      }),
    );
    has(cpLoadNoWake.report, "W_WAKE");
    const cpLoadWake = checked(
      variant((m, ts) => {
        m.when = ["session", "wake"];
        m.class = "code";
        const t = Object.values(ts)[0];
        t.modules[0].ops = [{ op: "load", space: "cp", addr: "0x108000", bytes: "00112233" }];
      }),
    );
    assert(!codes(cpLoadWake.report).includes("W_WAKE"), "W_WAKE must not fire when manifest.when includes wake");
  });

  test("every answer has a text; pretty JSON parses back", () => {
    for (const [k, v] of Object.entries(CODES)) assert(/^[EW]_[A-Z]+$/.test(k) && v.length > 10, k);
    const m = JSON.parse(readFileSync(join(LOOK, "extension.json"), "utf8"));
    assert(JSON.stringify(JSON.parse(pretty(m))) === JSON.stringify(m), "round trip");
  });

  const failed = results.filter((r) => !r.ok);
  if (!quiet || failed.length) for (const r of results) console.log(`  ${r.ok ? "pass" : "FAIL"}  ${r.name}${r.ok ? "" : `: ${r.why}`}`);
  console.log(`alext selftest: ${results.length - failed.length}/${results.length} passed`);
  return failed.length ? 1 : 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = selftest();
}
