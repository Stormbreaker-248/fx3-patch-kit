// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

/*
 * alext/1: extensions for the Arcane Lantern Patch Kit.
 *
 * An extension is a folder, or a packed .alext file, holding a manifest (extension.json), one target file per camera body and
 * firmware, and the resources its targets use. This library reads one, checks it, packs, signs and verifies it, and turns one
 * or more extensions into the source of a card bundle: the modules and records that ALANTERN.BIN holds, with every option,
 * resource and block placement already worked in. Nothing here talks to a camera.
 *
 * docs/extensions/FORMAT.md describes the format. This file and that page must agree; `alext selftest` checks the examples
 * and the JSON schemas in schemas/ against this file.
 */

import { createHash, createPrivateKey, createPublicKey, generateKeyPairSync, sign as cryptoSign, verify as cryptoVerify } from "node:crypto";
import { existsSync, lstatSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { RESERVED_TRANSFORMS, runTransform, TRANSFORMS, TransformError } from "./transforms.mjs";
import { byUtf8, PackageError, readZip, writeZip } from "./zip.mjs";

export const TOOL_VERSION = "0.1.0";
export const FORMAT = "alext/1";
export const SIG_FORMAT = "alext-sig/1";
/** The signature domain: 16 fixed bytes of this format, signed in front of the package digest. */
export const SIG_DOMAIN = Buffer.from("4e8968007d92bf63b1a96c95df44fc35", "hex");

export const LIMITS = Object.freeze({
  files: 1024,
  fileBytes: 16 * 1024 * 1024,
  totalBytes: 64 * 1024 * 1024,
  pathChars: 200,
  depth: 8,
  options: 32,
  choices: 32,
  targets: 64,
  site: 4096,
  when: 64,
  check: 256,
  waitMs: 1000,
  steps: 4,
  regs: 8,
  choiceGroups: 255,
  bundleTargets: 16,
  bundleModules: 64,
  bundleNames: 64,
  moduleOps: 65536,
  bundleBytes: 16 * 1024 * 1024,
});

/** Every answer the checker gives. E_ = refused, W_ = allowed, with a warning the app shows. */
export const CODES = Object.freeze({
  E_PACKAGE: "The package is not a sound extension file",
  E_PATH: "A file name is not allowed",
  E_FILES: "A file is missing, not listed, or not one an extension may hold",
  E_MANIFEST: "extension.json has a missing, unknown or wrong field",
  E_FORMAT: "Made for another format version",
  E_ID: "The id is not allowed",
  E_VERSION: "The version is not MAJOR.MINOR.PATCH, each 0 to 255",
  E_CREDIT: "Authors, licence, or the credit for the work it is based on, is missing or wrong",
  E_HASH: "A resource doesn't match its SHA-256",
  E_TARGET: "A target file is missing, damaged, or doesn't match the manifest",
  E_OPTION: "An option, or one of its values, is wrong or missing",
  E_OP: "A record is wrong",
  E_SPACE: "A memory space, mapped file or block is wrong",
  E_CLASS: "Not allowed in a data extension",
  E_TRANSFORM: "A resource transform is unknown, or its settings are wrong",
  E_NAME: "A module name is not allowed, or is used twice",
  E_LIMIT: "Over a format limit",
  E_STATUS: "Works needs evidence: who ran it, on which camera and firmware, when, and what was seen",
  E_SLOT: "The blocks don't fit the body's slots, or the slot sizes are not known",
  E_ROUTE: "Not made for this route (the card, or a try in RAM over USB)",
  E_CONFLICT: "Two extensions change the same place, or one excludes the other",
  E_ORDER: "The after rules go round in a circle",
  E_SIGNATURE: "The signature is damaged or doesn't match",
  W_CODE: "Code extension: trusted, not confined; Developer mode only",
  W_SOURCE: "A code extension without the source of its code in src/",
  W_SPACE: "Writes outside the camera application's memory; the body's loader core must allow that space",
  W_STATUS: "Not run on a camera yet",
  W_GUARD: "A module changes memory without a guard or when record",
  W_REGISTER: "Writes through a register: their place is known only on the camera",
  W_WAKE: "Writes the coprocessor but is not applied again after a wake: gone after the power switch until the next battery start",
  W_LICENCE: "The licence differs from the work it is based on",
  W_TODO: "A text still says TODO",
  W_UNLISTED: "Files in the folder that a package leaves out",
  W_TARGET: "No target for this camera: the extension is left out of that camera's part of the card",
  W_UNSIGNED: "Not signed: the app installs it in Developer mode only",
});

export class Report {
  constructor() {
    this.items = [];
  }
  add(code, where, text) {
    if (!(code in CODES)) throw new Error(`no such code ${code}`);
    if (this.items.some((i) => i.code === code && i.where === where && i.text === text)) return;
    this.items.push({ level: code.startsWith("E_") ? "error" : "warning", code, where, text });
  }
  get errors() {
    return this.items.filter((i) => i.level === "error");
  }
  get warnings() {
    return this.items.filter((i) => i.level === "warning");
  }
  get ok() {
    return this.errors.length === 0;
  }
}

class Problem extends Error {
  constructor(code, text) {
    super(text);
    this.code = code;
  }
}
const problem = (code, text) => {
  throw new Problem(code, text);
};

/* ------------------------------------------------------------------ names and values */

const sha256 = (b) => createHash("sha256").update(b).digest();
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const up = (v, a) => Math.ceil(v / a) * a;
const HEX = /^(?:[0-9a-f]{2})*$/;
const ADDR = /^0x[0-9a-f]{1,16}$/;
const ID = /^[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)+$/;
const SEMVER = /^(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})$/;
const ALB_TEXT = /^[A-Za-z0-9._-]+$/;
const NAME = /^[a-z][a-z0-9-]{0,31}$/;
const PATH = /^[A-Za-z0-9_-][A-Za-z0-9._-]*(?:\/[A-Za-z0-9_-][A-Za-z0-9._-]*)*$/;
const SPDX = /^\(?[A-Za-z0-9.+-]+(?: (?:AND|OR|WITH) \(?[A-Za-z0-9.+-]+\)?)*\)?$/;
const URL_RE = /^https?:\/\/\S+$/;

export const CATEGORIES = ["look", "display", "menu", "recording", "sensor", "other"];
export const SPACES = ["app", "avcam", "vcd", "cp"];
export const SLOT_FILES = { data: ".data", code: ".code" };
export const STATUSES = ["test", "emulated", "works"];
export const RESOURCE_TYPES = ["cube", "bin", "text"];
export const KINDS = ["patchset", "data", "app-code", "vcd-code"];
export const OPS = ["guard", "when", "write", "ptr", "tree", "resolve", "load", "wait", "check"];
export const RESERVED_IDS = { arcanelantern: "Arcane Lantern's own releases", example: "the examples in this repository" };
/**
 * The public keys that may sign an `arcanelantern.*` extension: Arcane Lantern's release keys, as `keygen` and
 * `verify` print them, on this one line (the core's test reads it: apps/desktop/src-tauri/src/catalogue.rs). While it is
 * empty nothing can carry that name, whoever signs it. A signature from any other key does not count.
 */
export const RELEASE_KEYS = ["e126e2e4960106949a9ee55bc7cb413efe13bb6729bd7e8fc22989df70ae3bac"];
/** card: built into ALANTERN.BIN, applied by the start-up loader at each start. ram: the same modules as a TRY-OUT bundle (the
 * bundle's try-out flag, core API 3), written to the card as ALANTERN.BIN and applied once by the RAM-only loader that the app
 * starts over USB with your card key; nothing is installed, a battery pull undoes it, and the installed loader never applies
 * a try-out. */
export const ROUTES = ["card", "ram"];
/** The loader core interface that knows the try-out flag and lends the large data slot. */
export const TRY_CORE_API = 3;
/** The checks compiled into the loader that a `check` record may name. */
export const CHECKS = ["dmm_units_free"];
/** The loader core interface that knows the coprocessor and av-cam spaces and the `check` record. */
export const CP_CORE_API = 4;

const CATALOGUE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "catalogue");

/**
 * What a loader of each core interface lends inside the camera application: the code slot is read and execute, the data slot
 * read and write. Read from catalogue/platform/core_api.json, which the loader's build checks against the loader's own source.
 * The slots are the core's own, so the sizes are the same on every body; a row holds from its core_api up to the next row's.
 * A newer core may lend less: from core API 4 the loader keeps the last 4 KiB of each slot for itself.
 */
export const CORE_SLOTS = Object.freeze(
  JSON.parse(readFileSync(join(CATALOGUE, "platform", "core_api.json"), "utf8")).slots.map((r) => Object.freeze({ core_api: r.core_api, code: r.code, data: r.data })),
);

/** Every body and firmware that has a loader: the ones the catalogue holds a platform.json for. */
function loaderBodies() {
  const out = [];
  const cameras = join(CATALOGUE, "cameras");
  const dirs = (p) => readdirSync(p, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name).sort();
  for (const model of dirs(cameras))
    for (const fw of dirs(join(cameras, model))) {
      const p = join(cameras, model, fw, "platform.json");
      if (!existsSync(p)) continue;
      const doc = JSON.parse(readFileSync(p, "utf8"));
      out.push(Object.freeze({ model: doc.model, firmware: doc.firmware, version_txt: doc.version_txt, cores: CORE_SLOTS }));
    }
  return out;
}

/**
 * The slots each body's loader lends, per firmware (the camera's /version.txt) and per loader core interface. One card's
 * modules share them: the kit's own modules first, then the extensions. A card needs the oldest core whose slots, and every
 * newer core's, hold its blocks (the builder raises its core_api_min to that one). A body that isn't listed has no loader yet.
 */
export const BODY_SLOTS = Object.freeze(loaderBodies());
/** The made-up example bodies lend what a real loader lends, so the examples teach real sizes. */
export const EXAMPLE_SLOTS = Object.freeze({ cores: CORE_SLOTS });

function coresFor(model, versionTxt) {
  if (/^EXAMPLE-/.test(model ?? "")) return EXAMPLE_SLOTS.cores;
  return BODY_SLOTS.find((x) => x.model === model && x.version_txt === versionTxt)?.cores ?? null;
}

/** The slot sizes for a body and firmware (/version.txt) with a loader of core API `coreApi` (default: the newest known),
 * or null if no loader for it is known. */
export function slotsFor(model, versionTxt, coreApi = Infinity) {
  const cores = coresFor(model, versionTxt);
  const c = cores && [...cores].reverse().find((x) => x.core_api <= coreApi);
  return c ? { code: c.code, data: c.data } : null;
}

const fmtBytes = (n) => (n % 0x100000 === 0 ? `${n / 0x100000} MiB` : n % 1024 === 0 ? `${n / 1024} KiB` : `${n} bytes`);

/** The least a loader of core API `coreApi` or any newer one lends: what a card that asks for that core can count on. */
export function slotsFrom(model, versionTxt, coreApi = 1) {
  const cores = coresFor(model, versionTxt)?.filter((x, i, all) => (all[i + 1]?.core_api ?? Infinity) > coreApi);
  return cores?.length ? { code: Math.min(...cores.map((x) => x.code)), data: Math.min(...cores.map((x) => x.data)) } : null;
}

/**
 * The oldest core API, at least `from`, whose slots hold `use` ({ code, data } bytes) and whose every newer core's do too (a
 * camera may carry any of them, and a newer core may lend less); null if the newest doesn't hold it or no loader is known.
 */
export function coreForUse(model, versionTxt, use, from = 1) {
  const cores = coresFor(model, versionTxt);
  let best = null;
  for (let i = (cores?.length ?? 0) - 1; i >= 0 && (cores[i + 1]?.core_api ?? Infinity) > from; i--) {
    if (use.code > cores[i].code || use.data > cores[i].data) break;
    best = Math.max(cores[i].core_api, from);
  }
  return best;
}

/** How many bytes of each slot a list of allocs needs, placed one after another from `start`. */
function slotNeed(allocs, start = { code: 0, data: 0 }) {
  const cursor = { ...start };
  for (const a of allocs) cursor[a.slot] = up(cursor[a.slot], a.align) + a.bytes;
  return cursor;
}

export const MANIFEST_KEYS = ["$schema", "format", "id", "name", "version", "category", "summary", "authors", "licence", "based_on", "class", "when", "routes", "requires", "conflicts", "after", "options", "resources", "targets"];
export const TARGET_KEYS = ["$schema", "model", "firmware", "version_txt", "core_api_min", "values", "allocs", "modules"];
export const MODULE_KEYS = ["name", "kind", "if", "ops", "write_set"];
export const OP_KEYS = Object.freeze({
  guard: ["op", "if", "space", "file", "alloc", "reg", "addr", "bytes"],
  when: ["op", "space", "file", "addr", "bytes", "choice"],
  write: ["op", "if", "space", "file", "alloc", "reg", "addr", "old", "new"],
  ptr: ["op", "if", "space", "file", "alloc", "addr", "old", "new", "check"],
  tree: ["op", "if", "space", "file", "addr", "key", "old", "new"],
  resolve: ["op", "if", "space", "addr", "reg", "offsets"],
  load: ["op", "if", "space", "addr", "blob"],
  wait: ["op", "if", "ms"],
  check: ["op", "if", "space", "check", "bytes"],
});

const TOP_FILES = new Set(["extension.json", "README.md", "LICENSE", "LICENSE.md", "LICENSE.txt"]);
const TOP_DIRS = new Set(["targets", "resources", "src", "tools"]);
const LICENCE_FILES = ["LICENSE", "LICENSE.md", "LICENSE.txt"];

/** A problem with a path inside an extension, or null. */
export function checkPath(p) {
  if (p.length > LIMITS.pathChars) return `longer than ${LIMITS.pathChars} characters`;
  if (!PATH.test(p)) return "only letters, digits, . _ - and / between parts, and no part may start with a dot";
  if (p.split("/").length > LIMITS.depth) return `more than ${LIMITS.depth} levels deep`;
  return null;
}

/** Which part of an extension a path belongs to, or null. */
export function pathKind(p) {
  if (p === "SIGNATURE") return "signature";
  if (TOP_FILES.has(p)) return "top";
  const top = p.split("/")[0];
  return p.includes("/") && TOP_DIRS.has(top) ? top : null;
}

function intOf(v, max) {
  if (typeof v === "number" && Number.isInteger(v) && v >= 0 && v <= max) return v;
  if (typeof v === "string" && /^0x[0-9a-f]{1,16}$/.test(v)) {
    const n = BigInt(v);
    if (n <= BigInt(max)) return Number(n);
  }
  return null;
}

const hexOf = (n) => `0x${n.toString(16)}`;

export function moduleVersion(semver) {
  const m = SEMVER.exec(semver);
  return m ? (Number(m[1]) << 16) | (Number(m[2]) << 8) | Number(m[3]) : 0;
}

/* ------------------------------------------------------------------ reading */

/** A folder on disk: the files an extension may hold, and what was left out. Links are never followed. */
export function loadFolder(dir) {
  const files = new Map();
  const skipped = [];
  let total = 0;
  const walk = (abs, rel) => {
    for (const name of readdirSync(abs).sort(byUtf8)) {
      const a = join(abs, name);
      const r = rel ? `${rel}/${name}` : name;
      const st = lstatSync(a);
      if (name.startsWith(".") || name === "node_modules" || st.isSymbolicLink()) {
        skipped.push(r);
        continue;
      }
      if (st.isDirectory()) {
        if (!rel && !TOP_DIRS.has(name)) skipped.push(`${r}/`);
        else walk(a, r);
        continue;
      }
      const kind = pathKind(r);
      if (!st.isFile() || !kind || kind === "signature") {
        skipped.push(r);
        continue;
      }
      total += st.size;
      if (st.size > LIMITS.fileBytes || total > LIMITS.totalBytes) throw new PackageError(`${r}: over the size limits (16 MiB a file, 64 MiB in all)`);
      files.set(r, readFileSync(a));
    }
  };
  walk(dir, "");
  return { files, signature: null, skipped, from: "folder" };
}

/** A packed .alext file. */
export function loadPackage(buf) {
  const all = readZip(buf, (n) => (n === "SIGNATURE" ? null : checkPath(n)), LIMITS);
  const signature = all.get("SIGNATURE") ?? null;
  all.delete("SIGNATURE");
  return { files: all, signature, skipped: [], from: "package" };
}

/** Packs an extension's files (never a signature) into .alext bytes. */
export function pack(files, signature = null) {
  const m = new Map([...files].filter(([n]) => n !== "SIGNATURE"));
  if (signature) m.set("SIGNATURE", signature);
  return writeZip(m);
}

/* ------------------------------------------------------------------ signing */

/** One line per file, sorted by name: "<sha256 hex> <bytes> <path>\n". SIGNATURE is never listed. */
export function listing(files) {
  const names = [...files.keys()].filter((n) => n !== "SIGNATURE").sort(byUtf8);
  return Buffer.from(names.map((n) => `${sha256(files.get(n)).toString("hex")} ${files.get(n).length} ${n}\n`).join(""), "utf8");
}

/** What a key signs: the domain, then the SHA-256 of the listing. */
export const signedMessage = (files) => Buffer.concat([SIG_DOMAIN, sha256(listing(files))]);

const SPKI_ED25519 = Buffer.from("302a300506032b6570032100", "hex");

export function keygen() {
  const { privateKey, publicKey } = generateKeyPairSync("ed25519");
  return { pem: privateKey.export({ type: "pkcs8", format: "pem" }), pub: publicKey.export({ type: "spki", format: "der" }).subarray(12).toString("hex") };
}

export function publicOf(pem) {
  const key = createPrivateKey(pem);
  if (key.asymmetricKeyType !== "ed25519") throw new Error("not an Ed25519 key");
  return createPublicKey(key).export({ type: "spki", format: "der" }).subarray(12).toString("hex");
}

/** The SIGNATURE file for these files, made with a PKCS #8 PEM Ed25519 key. */
export function signFiles(files, pem) {
  const key = createPrivateKey(pem);
  if (key.asymmetricKeyType !== "ed25519") throw new Error("not an Ed25519 key");
  const sig = cryptoSign(null, signedMessage(files), key);
  return Buffer.from(`${JSON.stringify({ format: SIG_FORMAT, key: publicOf(pem), signature: sig.toString("hex") }, null, 2)}\n`, "utf8");
}

/** { ok, key, problem }: whether SIGNATURE is a sound signature of these files, and by which public key (64 hex). */
export function verifySignature(files, sigBuf) {
  let s;
  try {
    s = JSON.parse(sigBuf.toString("utf8"));
  } catch {
    return { ok: false, key: null, problem: "SIGNATURE is not JSON" };
  }
  if (!isObj(s) || s.format !== SIG_FORMAT || Object.keys(s).length !== 3) return { ok: false, key: null, problem: `SIGNATURE is not ${SIG_FORMAT}` };
  if (typeof s.key !== "string" || !/^[0-9a-f]{64}$/.test(s.key)) return { ok: false, key: null, problem: "the key is not 64 hex digits" };
  if (typeof s.signature !== "string" || !/^[0-9a-f]{128}$/.test(s.signature)) return { ok: false, key: s.key, problem: "the signature is not 128 hex digits" };
  let pub;
  try {
    pub = createPublicKey({ key: Buffer.concat([SPKI_ED25519, Buffer.from(s.key, "hex")]), format: "der", type: "spki" });
  } catch {
    return { ok: false, key: s.key, problem: "the key is not an Ed25519 public key" };
  }
  const ok = cryptoVerify(null, signedMessage(files), pub, Buffer.from(s.signature, "hex"));
  return { ok, key: s.key, problem: ok ? null : "the signature doesn't match these files" };
}

/* ------------------------------------------------------------------ the catalogue file (alcatalogue/1) */

// The app ships one catalogue file, made by `catalogue/tools/catalogue.py compile`. It is signed with the same release key
// as Arcane Lantern's own extensions, but under a domain of its own, so that no signature of an extension can pass as one
// of a catalogue file, or the other way round. The signature sits beside the file (FILE.sig) and signs its exact bytes.

export const CATALOGUE_FORMAT = "alcatalogue/1";
export const CATALOGUE_SIG_FORMAT = "alcatalogue-sig/1";
export const CATALOGUE_SIG_DOMAIN = Buffer.from("fc50b79998879fac9fb9f56f296f7f5b", "hex");

/** What a key signs for a catalogue file: the domain, then the SHA-256 of the file's exact bytes. */
export const catalogueMessage = (bytes) => Buffer.concat([CATALOGUE_SIG_DOMAIN, sha256(bytes)]);

/** The catalogue file's format, or a problem. Only a whole alcatalogue/1 file is signed. */
export function catalogueProblem(bytes) {
  let d;
  try {
    d = JSON.parse(bytes.toString("utf8"));
  } catch {
    return "not JSON";
  }
  if (!isObj(d) || d.format !== CATALOGUE_FORMAT) return `not ${CATALOGUE_FORMAT}`;
  if (!Array.isArray(d.cameras) || !Array.isArray(d.features) || typeof d.content !== "string") return "cameras, features or content is missing";
  return null;
}

/** FILE.sig for a catalogue file, made with a PKCS #8 PEM Ed25519 key: { format, key, sha256, signature }. */
export function signCatalogue(bytes, pem) {
  const key = createPrivateKey(pem);
  if (key.asymmetricKeyType !== "ed25519") throw new Error("not an Ed25519 key");
  const sig = cryptoSign(null, catalogueMessage(bytes), key);
  const body = { format: CATALOGUE_SIG_FORMAT, key: publicOf(pem), sha256: sha256(bytes).toString("hex"), signature: sig.toString("hex") };
  return Buffer.from(`${JSON.stringify(body, null, 2)}\n`, "utf8");
}

/** { ok, key, release, problem }: whether FILE.sig is a sound signature of these bytes, by which key, and whether that key is
 * one of the release keys (only those count in the app). */
export function verifyCatalogue(bytes, sigBuf, { releaseKeys = RELEASE_KEYS } = {}) {
  let s;
  try {
    s = JSON.parse(sigBuf.toString("utf8"));
  } catch {
    return { ok: false, key: null, release: false, problem: "the signature file is not JSON" };
  }
  if (!isObj(s) || s.format !== CATALOGUE_SIG_FORMAT || Object.keys(s).length !== 4)
    return { ok: false, key: null, release: false, problem: `the signature file is not ${CATALOGUE_SIG_FORMAT}` };
  if (typeof s.key !== "string" || !/^[0-9a-f]{64}$/.test(s.key)) return { ok: false, key: null, release: false, problem: "the key is not 64 hex digits" };
  const release = releaseKeys.includes(s.key);
  if (s.sha256 !== sha256(bytes).toString("hex")) return { ok: false, key: s.key, release, problem: "it is the signature of another file (SHA-256)" };
  if (typeof s.signature !== "string" || !/^[0-9a-f]{128}$/.test(s.signature)) return { ok: false, key: s.key, release, problem: "the signature is not 128 hex digits" };
  let pub;
  try {
    pub = createPublicKey({ key: Buffer.concat([SPKI_ED25519, Buffer.from(s.key, "hex")]), format: "der", type: "spki" });
  } catch {
    return { ok: false, key: s.key, release, problem: "the key is not an Ed25519 public key" };
  }
  const ok = cryptoVerify(null, catalogueMessage(bytes), pub, Buffer.from(s.signature, "hex"));
  return { ok, key: s.key, release, problem: ok ? null : "the signature doesn't match this file" };
}

/* ------------------------------------------------------------------ checking */

const stripBom = (t) => (t.charCodeAt(0) === 0xfeff ? t.slice(1) : t);

function parseJson(files, name, r, code) {
  const buf = files.get(name);
  if (!buf) {
    r.add(code === "E_MANIFEST" ? "E_FILES" : code, name, "missing");
    return null;
  }
  try {
    const v = JSON.parse(stripBom(buf.toString("utf8")));
    if (!isObj(v)) throw new Error("not an object");
    return v;
  } catch (e) {
    r.add(code, name, `not a JSON object: ${e.message}`);
    return null;
  }
}

function unknownKeys(obj, allowed, r, code, where) {
  for (const k of Object.keys(obj)) if (!allowed.includes(k)) r.add(code, where, `unknown field "${k}"`);
}

const str = (v, min, max) => typeof v === "string" && v.trim().length >= min && v.length <= max;

/**
 * Checks an extension (from loadFolder or loadPackage). Returns { report, ext }. `ext` is null when the manifest can't be
 * read; otherwise { manifest, targets: Map(file -> target json), resources: Map(name -> { type, data }), files, signer }.
 */
export function checkExtension(loaded, { releaseKeys = RELEASE_KEYS } = {}) {
  const r = new Report();
  const { files } = loaded;
  for (const name of files.keys()) {
    const bad = checkPath(name);
    if (bad) r.add("E_PATH", name, bad);
    else if (!pathKind(name)) r.add("E_FILES", name, "not a file an extension holds (extension.json, README.md, LICENSE, targets/, resources/, tools/)");
  }
  if (loaded.skipped?.length) r.add("W_UNLISTED", "folder", loaded.skipped.join(", "));
  if (!files.get("README.md")?.length) r.add("E_FILES", "README.md", "missing or empty: say what it does, how the places were found, and what ran where");
  const lic = LICENCE_FILES.find((n) => files.get(n)?.length);
  if (!lic) r.add("E_FILES", "LICENSE", "missing or empty: the full text of the extension's licence");
  else if (/TODO|Put the full text/.test(files.get(lic).toString("utf8").slice(0, 400))) r.add("W_TODO", lic, "still the placeholder");

  const m = parseJson(files, "extension.json", r, "E_MANIFEST");
  if (!m) return { report: r, ext: null };
  const ext = { manifest: m, targets: new Map(), resources: new Map(), files, signer: null };
  checkManifest(m, ext, r);

  if (loaded.signature) {
    const v = verifySignature(files, loaded.signature);
    if (!v.ok) r.add("E_SIGNATURE", "SIGNATURE", v.problem);
    else ext.signer = v.key;
  } else if (loaded.from === "package") r.add("W_UNSIGNED", "SIGNATURE", "no signature: the app installs it in Developer mode only");
  if (typeof m.id === "string" && m.id.split(".")[0] === "arcanelantern" && !(ext.signer && releaseKeys.includes(ext.signer)))
    r.add(
      "E_ID",
      "id",
      releaseKeys.length
        ? "the arcanelantern namespace is for Arcane Lantern's own releases, signed with the release key"
        : "the arcanelantern namespace is for Arcane Lantern's own releases, signed with the release key; none is issued yet, so nothing can carry this name",
    );
  return { report: r, ext };
}

function checkManifest(m, ext, r) {
  const w = "extension.json";
  unknownKeys(m, MANIFEST_KEYS, r, "E_MANIFEST", w);
  if (m.format !== FORMAT) r.add("E_FORMAT", w, `format is "${m.format}"; this tool reads "${FORMAT}"`);
  if (typeof m.id !== "string" || m.id.length > 64 || !ID.test(m.id))
    r.add("E_ID", "id", "lower-case words joined by dots, at least two parts, the first being your own name (e.g. jane.warm-look); at most 64 characters");
  if (!str(m.name, 1, 60)) r.add("E_MANIFEST", "name", "1 to 60 characters");
  if (typeof m.version !== "string" || !SEMVER.test(m.version) || m.version.split(".").some((x) => Number(x) > 255)) r.add("E_VERSION", "version", "e.g. 1.2.0");
  if (!CATEGORIES.includes(m.category)) r.add("E_MANIFEST", "category", `one of ${CATEGORIES.join(", ")}`);
  if (!str(m.summary, 1, 200)) r.add("E_MANIFEST", "summary", "one line, 1 to 200 characters");

  if (!Array.isArray(m.authors) || !m.authors.length) r.add("E_CREDIT", "authors", "at least one author");
  else
    m.authors.forEach((a, i) => {
      if (!isObj(a) || !str(a.name, 1, 80) || (a.url !== undefined && !URL_RE.test(a.url)) || Object.keys(a).some((k) => k !== "name" && k !== "url"))
        r.add("E_CREDIT", `authors[${i}]`, "{ name, url? }");
    });
  if (typeof m.licence !== "string" || !SPDX.test(m.licence)) r.add("E_CREDIT", "licence", "an SPDX licence expression, e.g. GPL-3.0-only");
  if (m.based_on !== undefined) {
    if (!Array.isArray(m.based_on)) r.add("E_CREDIT", "based_on", "a list");
    else
      m.based_on.forEach((b, i) => {
        const where = `based_on[${i}]`;
        if (!isObj(b) || !str(b.what, 1, 200) || !str(b.by, 1, 200) || !str(b.licence, 1, 100) || !str(b.changes, 1, 500) || (b.url !== undefined && !URL_RE.test(b.url))) {
          r.add("E_CREDIT", where, "{ what, by, url?, licence, changes }, each filled in");
          return;
        }
        unknownKeys(b, ["what", "by", "url", "licence", "changes"], r, "E_CREDIT", where);
        if (/TODO/.test(b.changes)) r.add("W_TODO", `${where}.changes`, "say what you changed from the original");
        if (/^GPL-3\.0/.test(b.licence) && m.licence !== b.licence)
          r.add("W_LICENCE", where, `based on ${b.licence} work, so it stays ${b.licence}; this extension says ${m.licence}`);
      });
  }
  if (m.class !== "data" && m.class !== "code") r.add("E_MANIFEST", "class", "data or code");
  if (m.class === "code") {
    r.add("W_CODE", "class", "can do anything the camera application can; installed in Developer mode only");
    if (![...ext.files.keys()].some((f) => pathKind(f) === "src")) r.add("W_SOURCE", "src/", "put the source of every block of code you ship under src/ (and say in README.md how to build it)");
  }
  const when = JSON.stringify(m.when);
  if (when !== '["session"]' && when !== '["session","wake"]') r.add("E_MANIFEST", "when", '["session"] or ["session", "wake"]');
  if (!Array.isArray(m.routes) || !m.routes.length || m.routes.some((x) => !ROUTES.includes(x)) || new Set(m.routes).size !== m.routes.length)
    r.add("E_MANIFEST", "routes", '"card", "ram" or both, each once');
  if (m.requires !== undefined) {
    if (!isObj(m.requires)) r.add("E_MANIFEST", "requires", "{ app?, core_api? }");
    else {
      unknownKeys(m.requires, ["app", "core_api"], r, "E_MANIFEST", "requires");
      if (m.requires.app !== undefined && !SEMVER.test(m.requires.app)) r.add("E_MANIFEST", "requires.app", "an app version, e.g. 0.2.0");
      if (m.requires.core_api !== undefined && intOf(m.requires.core_api, 65535) === null) r.add("E_MANIFEST", "requires.core_api", "a whole number");
    }
  }
  for (const k of ["conflicts", "after"])
    if (m[k] !== undefined && (!Array.isArray(m[k]) || m[k].some((x) => typeof x !== "string" || !ID.test(x) || x === m.id)))
      r.add("E_MANIFEST", k, "a list of other extensions' ids");

  const options = new Map();
  if (m.options !== undefined) {
    if (!Array.isArray(m.options) || m.options.length > LIMITS.options) r.add("E_OPTION", "options", `a list of at most ${LIMITS.options}`);
    else
      m.options.forEach((o, i) => {
        const where = `options[${i}]`;
        if (!isObj(o)) return r.add("E_OPTION", where, "an object");
        unknownKeys(o, ["id", "label", "help", "type", "default", "choices"], r, "E_OPTION", where);
        if (typeof o.id !== "string" || !NAME.test(o.id) || options.has(o.id)) return r.add("E_OPTION", where, "id: lower-case letters, digits and -, unique");
        if (!str(o.label, 1, 60) || (o.help !== undefined && !str(o.help, 1, 400))) r.add("E_OPTION", where, "label 1 to 60 characters, help up to 400");
        if (o.type === "switch") {
          if (typeof o.default !== "boolean" || o.choices !== undefined) r.add("E_OPTION", where, "a switch has default true or false and no choices");
        } else if (o.type === "choice") {
          const ids = new Set();
          if (!Array.isArray(o.choices) || o.choices.length < 2 || o.choices.length > LIMITS.choices) r.add("E_OPTION", where, `2 to ${LIMITS.choices} choices`);
          else
            o.choices.forEach((c, j) => {
              if (!isObj(c) || typeof c.id !== "string" || !NAME.test(c.id) || ids.has(c.id) || !str(c.label, 1, 60) || Object.keys(c).some((k) => !["id", "label", "help"].includes(k)))
                r.add("E_OPTION", `${where}.choices[${j}]`, "{ id, label, help? }, ids unique");
              else ids.add(c.id);
            });
          if (!ids.has(o.default)) r.add("E_OPTION", where, "default must be one of the choices' ids");
        } else r.add("E_OPTION", where, "type is choice or switch");
        options.set(o.id, o);
      });
  }
  ext.options = options;

  const listedResources = new Set();
  if (m.resources !== undefined) {
    if (!Array.isArray(m.resources)) r.add("E_MANIFEST", "resources", "a list");
    else
      m.resources.forEach((res, i) => {
        const where = `resources[${i}]`;
        if (!isObj(res) || typeof res.name !== "string" || !NAME.test(res.name) || ext.resources.has(res.name))
          return r.add("E_MANIFEST", where, "{ name, file, type, sha256 }, names unique (lower-case letters, digits, -)");
        unknownKeys(res, ["name", "file", "type", "sha256"], r, "E_MANIFEST", where);
        if (!RESOURCE_TYPES.includes(res.type)) r.add("E_MANIFEST", `${where}.type`, RESOURCE_TYPES.join(", "));
        if (typeof res.file !== "string" || pathKind(res.file) !== "resources") return r.add("E_FILES", where, "file must be under resources/");
        listedResources.add(res.file);
        const data = ext.files.get(res.file);
        if (!data) return r.add("E_FILES", res.file, "missing");
        if (typeof res.sha256 !== "string" || sha256(data).toString("hex") !== res.sha256)
          r.add("E_HASH", res.file, "doesn't match its sha256 (run: alext hash <folder>)");
        ext.resources.set(res.name, { type: res.type, data });
      });
  }
  for (const f of ext.files.keys()) if (pathKind(f) === "resources" && !listedResources.has(f)) r.add("E_FILES", f, "not listed in resources");

  const seen = new Set();
  const listedTargets = new Set();
  if (!Array.isArray(m.targets) || !m.targets.length || m.targets.length > LIMITS.targets) {
    r.add("E_MANIFEST", "targets", `1 to ${LIMITS.targets} targets`);
  } else {
    let untested = 0;
    m.targets.forEach((t, i) => {
      const where = `targets[${i}]`;
      if (!isObj(t)) return r.add("E_MANIFEST", where, "an object");
      unknownKeys(t, ["model", "firmware", "file", "status", "evidence"], r, "E_MANIFEST", where);
      if (typeof t.model !== "string" || t.model.length > 15 || !ALB_TEXT.test(t.model)) return r.add("E_TARGET", where, "model: the camera's model name, e.g. ILCE-7M4");
      if (!str(t.firmware, 1, 16)) return r.add("E_TARGET", where, "firmware: the version the camera shows, e.g. 6.02");
      const key = `${t.model} ${t.firmware}`;
      if (seen.has(key)) r.add("E_TARGET", where, `${key} is listed twice`);
      seen.add(key);
      if (!STATUSES.includes(t.status)) r.add("E_MANIFEST", `${where}.status`, STATUSES.join(", "));
      if (t.status === "works" && !str(t.evidence, 20, 1000)) r.add("E_STATUS", where, key);
      if (t.status !== "works") untested++;
      if (typeof t.file !== "string" || pathKind(t.file) !== "targets") return r.add("E_FILES", where, "file must be under targets/");
      listedTargets.add(t.file);
      const tj = parseJson(ext.files, t.file, r, "E_TARGET");
      if (!tj) return;
      ext.targets.set(t.file, tj);
      checkTarget(tj, t, ext, r);
    });
    if (untested) r.add("W_STATUS", "targets", `${untested} of ${m.targets.length} target${m.targets.length > 1 ? "s" : ""} not run on a camera`);
  }
  for (const f of ext.files.keys()) if (pathKind(f) === "targets" && !listedTargets.has(f)) r.add("E_FILES", f, "not listed in targets");
  for (const [n, b] of ext.files) if (/\.(json|md|txt)$/i.test(n) && /\bTODO\b/.test(b.toString("utf8"))) r.add("W_TODO", n, "still says TODO");
}

function checkCond(c, ext, r, where) {
  if (!isObj(c) || typeof c.option !== "string") return r.add("E_OPTION", where, 'if: { "option": id, "is" | "in" | "not": value }');
  const o = ext.options.get(c.option);
  if (!o) return r.add("E_OPTION", where, `if: no option "${c.option}"`);
  const keys = Object.keys(c).filter((k) => k !== "option");
  if (keys.length !== 1 || !["is", "in", "not"].includes(keys[0])) return r.add("E_OPTION", where, "if: exactly one of is, in, not");
  const vals = keys[0] === "in" ? c.in : [c[keys[0]]];
  if (!Array.isArray(vals) || !vals.length) return r.add("E_OPTION", where, "if: in takes a list");
  const ok = (v) => (o.type === "switch" ? typeof v === "boolean" : o.choices?.some((x) => x.id === v));
  if (!vals.every(ok)) r.add("E_OPTION", where, `if: a value "${c.option}" doesn't have`);
}

function checkTarget(t, entry, ext, r) {
  const w = entry.file;
  const m = ext.manifest;
  unknownKeys(t, TARGET_KEYS, r, "E_TARGET", w);
  if (t.model !== entry.model || t.firmware !== entry.firmware) r.add("E_TARGET", w, `says ${t.model} ${t.firmware}; the manifest says ${entry.model} ${entry.firmware}`);
  if (typeof t.version_txt !== "string" || t.version_txt.length > 31 || !ALB_TEXT.test(t.version_txt) || /TODO/.test(t.version_txt))
    r.add("E_TARGET", `${w} · version_txt`, "the camera's /version.txt, exactly, e.g. 30181_18.2026041801");
  if (t.core_api_min !== undefined && intOf(t.core_api_min, 65535) === null) r.add("E_TARGET", `${w} · core_api_min`, "a whole number");
  if (t.values !== undefined) {
    if (!isObj(t.values)) r.add("E_OPTION", `${w} · values`, "an object: option id -> choice id -> hex");
    else
      for (const [id, table] of Object.entries(t.values)) {
        const o = ext.options.get(id);
        if (!o) {
          r.add("E_OPTION", `${w} · values`, `no option "${id}"`);
          continue;
        }
        const keys = o.type === "switch" ? ["on", "off"] : o.choices.map((c) => c.id);
        if (!isObj(table)) {
          r.add("E_OPTION", `${w} · values.${id}`, `an object with ${keys.join(", ")}`);
          continue;
        }
        for (const k of Object.keys(table)) if (!keys.includes(k)) r.add("E_OPTION", `${w} · values.${id}`, `"${k}" is not one of ${keys.join(", ")}`);
        for (const k of keys)
          if (typeof table[k] !== "string" || !HEX.test(table[k]) || !table[k].length) r.add("E_OPTION", `${w} · values.${id}.${k}`, "hex bytes, lower case, for every value");
      }
  }
  const allocs = new Map();
  if (t.allocs !== undefined) {
    if (!Array.isArray(t.allocs)) r.add("E_SPACE", `${w} · allocs`, "a list");
    else
      t.allocs.forEach((a, i) => {
        const where = `${w} · allocs[${i}]`;
        if (!isObj(a) || typeof a.name !== "string" || !NAME.test(a.name) || allocs.has(a.name)) return r.add("E_SPACE", where, "{ name, slot, bytes, align? }, names unique");
        unknownKeys(a, ["name", "slot", "bytes", "align"], r, "E_SPACE", where);
        if (!(a.slot in SLOT_FILES)) r.add("E_SPACE", where, "slot is data or code");
        if (a.slot === "code" && m.class !== "code") r.add("E_CLASS", where, "the code slot is for code extensions");
        const bytes = intOf(a.bytes, LIMITS.fileBytes);
        const align = a.align === undefined ? 16 : intOf(a.align, 4096);
        if (bytes === null || bytes < 1) r.add("E_SPACE", where, "bytes: 1 to 16 MiB");
        if (align === null || align < 1 || (align & (align - 1)) !== 0) r.add("E_SPACE", where, "align: a power of two up to 4096");
        allocs.set(a.name, { slot: a.slot, bytes: bytes ?? 0, align: align !== null && align >= 1 && (align & (align - 1)) === 0 ? align : 16 });
      });
  }
  // A body whose loader is known: the blocks must fit its slots (the newest core's) even before the kit's own modules take their part.
  const sizes = slotsFor(t.model, t.version_txt);
  if (sizes && allocs.size) {
    const need = slotNeed([...allocs.values()].filter((a) => a.slot in SLOT_FILES));
    for (const s of ["code", "data"])
      if (need[s] > sizes[s])
        r.add("E_SLOT", `${w} · allocs`, `${need[s]} bytes of the ${s} slot; this camera's newest loader lends ${sizes[s]} in all, shared with the kit's own modules`);
  }
  ext.allocsByTarget ??= new Map();
  ext.allocsByTarget.set(w, allocs);

  if (!Array.isArray(t.modules) || !t.modules.length) return r.add("E_TARGET", `${w} · modules`, "at least one module");
  const names = new Set();
  t.modules.forEach((mod, i) => {
    const mw = `${w} · module ${isObj(mod) && typeof mod.name === "string" ? mod.name : i}`;
    if (!isObj(mod)) return r.add("E_TARGET", mw, "an object");
    unknownKeys(mod, MODULE_KEYS, r, "E_TARGET", mw);
    if (typeof mod.name !== "string" || mod.name.length > 23 || !ALB_TEXT.test(mod.name)) r.add("E_NAME", mw, "1 to 23 characters of A-Z a-z 0-9 . _ -");
    else if (names.has(mod.name)) r.add("E_NAME", mw, "used twice in this target");
    names.add(mod.name);
    if (mod.kind !== undefined && !KINDS.includes(mod.kind)) r.add("E_TARGET", mw, `kind: ${KINDS.join(", ")}`);
    if (m.class === "data" && mod.kind !== undefined && mod.kind !== "patchset" && mod.kind !== "data") r.add("E_CLASS", mw, `kind ${mod.kind}`);
    if (mod.if !== undefined) checkCond(mod.if, ext, r, mw);
    if (!Array.isArray(mod.ops) || !mod.ops.length) return r.add("E_OP", mw, "ops: at least one record");
    let pastWhen = false;
    let guarded = false;
    let changes = false;
    let cpWrite = false;
    mod.ops.forEach((o, j) => {
      const ow = `${mw} · op ${j + 1}`;
      if (!isObj(o) || !OPS.includes(o.op)) return r.add("E_OP", ow, `op is one of ${OPS.join(", ")}`);
      unknownKeys(o, OP_KEYS[o.op], r, "E_OP", ow);
      if (o.op === "when") {
        if (pastWhen) r.add("E_OP", ow, "when records come first in a module");
        guarded = true;
      } else pastWhen = true;
      if (o.op === "guard") guarded = true;
      if (["write", "ptr", "tree", "load"].includes(o.op) && !(o.op === "ptr" && o.check === true)) changes = true;
      if ((o.op === "write" || o.op === "load") && o.space === "cp") cpWrite = true;
      if (o.if !== undefined) checkCond(o.if, ext, r, ow);
      if (o.op === "load" && m.class !== "code") r.add("E_CLASS", ow, "load places code; only code extensions may");
      if (o.op !== "wait") {
        if (!SPACES.includes(o.space)) r.add("E_SPACE", ow, `space: ${SPACES.join(", ")}`);
        else if (o.space !== "app") r.add("W_SPACE", m.id, `uses space ${o.space}`);
      }
      if (o.reg !== undefined) {
        if (intOf(o.reg, LIMITS.regs - 1) === null) r.add("E_OP", ow, "reg: 0 to 7");
        if (o.space === "app") r.add("E_SPACE", ow, "the app space is never reached through a register");
        else if (o.op !== "resolve") r.add("W_REGISTER", m.id, "has writes through a register (add write_set rows for them)");
      }
    });
    if (changes && !guarded) r.add("W_GUARD", mw, "add a guard on stock bytes near the change, so another firmware is refused early");
    // The power switch puts the camera to sleep; when it wakes the coprocessor has started again with its own memory.
    if (cpWrite && !(Array.isArray(m.when) && m.when.includes("wake")))
      r.add("W_WAKE", m.id, 'it writes the coprocessor: say "when": ["session", "wake"], or its change is gone after the power switch');
    if (mod.write_set !== undefined) {
      if (!Array.isArray(mod.write_set)) r.add("E_OP", `${mw} · write_set`, "a list");
      else
        mod.write_set.forEach((x, j) => {
          if (!isObj(x) || !SPACES.includes(x.space) || !ADDR.test(x.base ?? "") || !ADDR.test(x.len ?? "") || (x.space === "app") !== (typeof x.file === "string"))
            r.add("E_OP", `${mw} · write_set[${j}]`, "{ space, file (app only), base, len }, base and len as 0x hex");
        });
    }
  });

  // Every value, transform and block bound, for the defaults and for each choice of each option in turn.
  const runs = [defaultChoices(ext)];
  for (const [id, o] of ext.options) {
    const vals = o.type === "switch" ? [true, false] : o.choices.map((c) => c.id);
    for (const v of vals) if (v !== runs[0].get(id)) runs.push(new Map(runs[0]).set(id, v));
  }
  for (const choices of runs) materialise(ext, entry, choices, r);
}

/* ------------------------------------------------------------------ materialising: options, values, transforms */

export function defaultChoices(ext) {
  return new Map([...ext.options].map(([id, o]) => [id, o.default]));
}

function holds(c, choices) {
  if (c === undefined) return true;
  const v = choices.get(c.option);
  if ("is" in c) return v === c.is;
  if ("not" in c) return v !== c.not;
  return c.in.includes(v);
}

function valueBytes(v, ctx, what) {
  if (typeof v === "string") {
    if (!HEX.test(v) || !v.length) problem("E_OP", `${what}: hex digits in pairs, lower case`);
    return Buffer.from(v, "hex");
  }
  if (isObj(v) && "option" in v) {
    if (Object.keys(v).length !== 1) problem("E_OP", `${what}: { "option": id } and nothing else`);
    const o = ctx.ext.options.get(v.option);
    if (!o) problem("E_OPTION", `${what}: no option "${v.option}"`);
    const val = ctx.choices.get(v.option);
    const key = o.type === "switch" ? (val ? "on" : "off") : val;
    const hex = ctx.target.values?.[v.option]?.[key];
    if (typeof hex !== "string" || !HEX.test(hex) || !hex.length) problem("E_OPTION", `${what}: no bytes for ${v.option} = ${key} in this target's values`);
    return Buffer.from(hex, "hex");
  }
  if (isObj(v) && "resource" in v) {
    for (const k of Object.keys(v)) if (!["resource", "transform", "params", "from", "len"].includes(k)) problem("E_OP", `${what}: unknown field "${k}"`);
    const res = ctx.ext.resources.get(v.resource);
    if (!res) problem("E_TRANSFORM", `${what}: no resource "${v.resource}"`);
    const params = {};
    if (v.params !== undefined && !isObj(v.params)) problem("E_TRANSFORM", `${what}: params is an object`);
    for (const [k, p] of Object.entries(v.params ?? {})) {
      if (isObj(p) && "option" in p) {
        const o = ctx.ext.options.get(p.option);
        if (!o || !isObj(p.map)) problem("E_TRANSFORM", `${what}: params.${k}: { "option": id, "map": { value: setting } }`);
        const key = o.type === "switch" ? (ctx.choices.get(p.option) ? "on" : "off") : ctx.choices.get(p.option);
        if (!(key in p.map)) problem("E_TRANSFORM", `${what}: params.${k}: no setting for ${p.option} = ${key}`);
        params[k] = p.map[key];
      } else params[k] = p;
    }
    const name = v.transform ?? "bytes";
    const cacheKey = JSON.stringify([v.resource, name, params]);
    let out = ctx.cache.get(cacheKey);
    if (!out) {
      try {
        out = runTransform(name, res.type, res.data, params);
      } catch (e) {
        if (e instanceof TransformError) problem("E_TRANSFORM", `${what}: ${e.message}`);
        throw e;
      }
      ctx.cache.set(cacheKey, out);
    }
    const from = v.from === undefined ? 0 : intOf(v.from, out.length);
    const len = v.len === undefined ? out.length - (from ?? 0) : intOf(v.len, out.length);
    if (from === null || len === null || from + len > out.length || len === 0) problem("E_OP", `${what}: from/len outside the ${out.length} bytes the transform gives`);
    return out.subarray(from, from + len);
  }
  problem("E_OP", `${what}: hex text, { "option": id } or { "resource": name, ... }`);
}

function place(o, ctx) {
  if (!SPACES.includes(o.space)) problem("E_SPACE", "unknown space");
  if (!ADDR.test(o.addr ?? "")) problem("E_OP", "addr: 0x and 1 to 16 hex digits");
  const p = { space: o.space, addr: BigInt(o.addr) };
  if (o.alloc !== undefined) {
    if (o.space !== "app" || o.file !== undefined || o.reg !== undefined) problem("E_SPACE", "alloc is in the app space, with no file or reg");
    const a = ctx.allocs.get(o.alloc);
    if (!a) problem("E_SPACE", `no alloc "${o.alloc}" in this target`);
    p.alloc = o.alloc;
  } else if (o.space === "app") {
    if (typeof o.file !== "string" || o.file.length > 31 || !ALB_TEXT.test(o.file)) problem("E_SPACE", "the app space needs file: a file the camera application maps, e.g. appFw.so");
    if (o.file.startsWith(".")) problem("E_SPACE", `${o.file} is a slot: reach it through an alloc, never by name`);
    p.file = o.file;
  } else if (o.file !== undefined) problem("E_SPACE", "file is only for the app space");
  if (o.reg !== undefined) p.reg = intOf(o.reg, LIMITS.regs - 1);
  return p;
}

function inAlloc(p, len, ctx) {
  if (p.alloc === undefined) return;
  const a = ctx.allocs.get(p.alloc);
  if (p.addr + BigInt(len) > BigInt(a.bytes)) problem("E_SPACE", `runs past the end of alloc "${p.alloc}" (${a.bytes} bytes)`);
}

function ptrValue(v, ctx, what) {
  if (!isObj(v)) problem("E_OP", `${what}: { off }, { file, off } or { alloc, off }`);
  for (const k of Object.keys(v)) if (!["file", "alloc", "off"].includes(k)) problem("E_OP", `${what}: unknown field "${k}"`);
  const off = intOf(v.off, Number.MAX_SAFE_INTEGER);
  if (off === null) problem("E_OP", `${what}.off: a whole number or 0x hex`);
  if (v.alloc !== undefined) {
    if (v.file !== undefined || !ctx.allocs.has(v.alloc)) problem("E_SPACE", `${what}: no alloc "${v.alloc}"`);
    return { alloc: v.alloc, off };
  }
  if (v.file !== undefined) {
    if (typeof v.file !== "string" || v.file.startsWith(".") || !ALB_TEXT.test(v.file)) problem("E_SPACE", `${what}.file: a mapped file (slots go through alloc)`);
    return { file: v.file, off };
  }
  return { off };
}

/**
 * The extension's modules for one target, with the given choices: options, values and transforms worked in, op `if`s
 * decided, long writes split to the format's 4,096-byte records. Places in blocks still name the alloc; buildSource
 * turns them into slot offsets. Problems go to `r`; a module with a problem is left out.
 */
export function materialise(ext, entry, choices, r) {
  const target = ext.targets.get(entry.file);
  const allocs = ext.allocsByTarget?.get(entry.file) ?? new Map();
  const ctx = { ext, target, choices, allocs, cache: (ext.cache ??= new Map()) };
  const out = [];
  for (const mod of target?.modules ?? []) {
    if (!isObj(mod) || !Array.isArray(mod.ops) || !holds(mod.if, choices)) continue;
    const mw = `${entry.file} · module ${mod.name}`;
    const ops = [];
    let choice = null;
    let ok = true;
    mod.ops.forEach((o, j) => {
      if (!isObj(o) || !holds(o.if, choices)) return;
      const ow = `${mw} · op ${j + 1}`;
      try {
        const site = (bytes, f) => {
          for (let k = 0; k < bytes.length; k += LIMITS.site) f(k, Math.min(bytes.length, k + LIMITS.site));
        };
        switch (o.op) {
          case "guard": {
            const p = place(o, ctx);
            const b = valueBytes(o.bytes, ctx, "bytes");
            inAlloc(p, b.length, ctx);
            site(b, (a, z) => ops.push({ op: "guard", ...p, addr: p.addr + BigInt(a), bytes: b.subarray(a, z) }));
            break;
          }
          case "when": {
            const p = place(o, ctx);
            if (p.space !== "app" || p.alloc !== undefined) problem("E_OP", "when reads a mapped file in the app space");
            const b = valueBytes(o.bytes, ctx, "bytes");
            if (b.length > LIMITS.when) problem("E_LIMIT", `when: at most ${LIMITS.when} bytes`);
            if (o.choice !== undefined) {
              if (typeof o.choice !== "string" || !NAME.test(o.choice)) problem("E_OP", "choice: a name (lower-case letters, digits, -)");
              if (choice && choice !== o.choice) problem("E_OP", "one choice per module");
              choice = o.choice;
            }
            ops.push({ op: "when", ...p, bytes: b, choice: o.choice });
            break;
          }
          case "write": {
            const p = place(o, ctx);
            const nb = valueBytes(o.new, ctx, "new");
            let ob;
            if (o.old === undefined) {
              if (p.alloc === undefined) problem("E_OP", "old: the stock bytes at this place (only a write into an alloc may leave it out)");
              ob = Buffer.alloc(nb.length);
            } else ob = valueBytes(o.old, ctx, "old");
            if (ob.length !== nb.length) problem("E_OP", `old is ${ob.length} bytes, new is ${nb.length}`);
            if (ob.equals(nb)) problem("E_OP", "old and new are the same");
            inAlloc(p, nb.length, ctx);
            site(nb, (a, z) => ops.push({ op: "write", ...p, addr: p.addr + BigInt(a), old: ob.subarray(a, z), new: nb.subarray(a, z) }));
            break;
          }
          case "ptr": {
            const p = place(o, ctx);
            if (p.space !== "app") problem("E_SPACE", "ptr is in the app space");
            if (o.check !== undefined && typeof o.check !== "boolean") problem("E_OP", "check: true or false");
            inAlloc(p, 8, ctx);
            ops.push({ op: "ptr", ...p, old: ptrValue(o.old, ctx, "old"), new: ptrValue(o.new, ctx, "new"), check: o.check === true });
            break;
          }
          case "tree": {
            const p = place(o, ctx);
            if (p.space !== "app" || p.alloc !== undefined) problem("E_SPACE", "tree is in a mapped file of the app space");
            const v = ["key", "old", "new"].map((k) => intOf(o[k], 0xffffffff));
            if (v.includes(null)) problem("E_OP", "key, old and new: 32-bit numbers");
            ops.push({ op: "tree", ...p, key: v[0], old: v[1], new: v[2] });
            break;
          }
          case "resolve": {
            const p = place(o, ctx);
            if (p.space === "app") problem("E_SPACE", "resolve is for the other spaces: the app space is never reached through a register");
            const reg = intOf(o.reg, LIMITS.regs - 1);
            const offs = Array.isArray(o.offsets) ? o.offsets.map((x) => intOf(x, 0xffffffff)) : [null];
            if (reg === null || offs.includes(null) || offs.length > LIMITS.steps) problem("E_OP", "reg 0 to 7; offsets: up to 4 numbers");
            ops.push({ op: "resolve", space: p.space, addr: p.addr, reg, offsets: offs });
            break;
          }
          case "load": {
            const p = place(o, ctx);
            if (p.space === "app") problem("E_SPACE", "load is for the other spaces; in the app space, write into an alloc in the code slot");
            const b = valueBytes(o.blob, ctx, "blob");
            ops.push({ op: "load", ...p, blob: b });
            break;
          }
          case "wait": {
            const ms = intOf(o.ms, LIMITS.waitMs);
            if (!ms) problem("E_OP", `ms: 1 to ${LIMITS.waitMs}`);
            ops.push({ op: "wait", ms });
            break;
          }
          case "check": {
            if (o.space !== "cp") problem("E_SPACE", "check is in the cp space (it names no place: the loader's own check knows where to look)");
            if (!CHECKS.includes(o.check)) problem("E_OP", `check: one of ${CHECKS.join(", ")}`);
            const b = valueBytes(o.bytes, ctx, "bytes");
            if (b.length < 4 || b.length > LIMITS.check || b.length % 4) problem("E_LIMIT", `check: 4 to ${LIMITS.check} bytes of data, in 32-bit words`);
            ops.push({ op: "check", space: "cp", check: o.check, bytes: b });
            break;
          }
        }
      } catch (e) {
        if (!(e instanceof Problem)) throw e;
        r.add(e.code, ow, e.message);
        ok = false;
      }
    });
    if (ops.length > LIMITS.moduleOps) {
      r.add("E_LIMIT", mw, `${ops.length} records; a module holds at most ${LIMITS.moduleOps}`);
      ok = false;
    }
    if (ok && ops.length)
      out.push({ name: mod.name, kind: mod.kind ?? (ext.manifest.class === "code" ? "app-code" : "patchset"), writeSet: mod.write_set ?? [], ops, choice });
  }
  return out;
}

/* ------------------------------------------------------------------ building a card bundle's source */

function orderExtensions(exts, r) {
  const idx = new Map(exts.map((e, i) => [e.manifest.id, i]));
  const deps = exts.map((e) => (e.manifest.after ?? []).filter((id) => idx.has(id)).map((id) => idx.get(id)));
  const done = new Set();
  const out = [];
  while (out.length < exts.length) {
    const i = exts.findIndex((_, k) => !done.has(k) && deps[k].every((d) => done.has(d)));
    if (i < 0) {
      r.add("E_ORDER", "after", exts.filter((_, k) => !done.has(k)).map((e) => e.manifest.id).join(", "));
      return null;
    }
    done.add(i);
    out.push(exts[i]);
  }
  return out;
}

/** Choices for one extension from "option=value" text (switches take on/off), over its defaults. */
export function chooseOptions(ext, given, r) {
  const choices = defaultChoices(ext);
  for (const [id, raw] of Object.entries(given ?? {})) {
    const o = ext.options.get(id);
    if (!o) {
      r.add("E_OPTION", ext.manifest.id, `no option "${id}"`);
      continue;
    }
    if (o.type === "switch") {
      const v = { on: true, true: true, off: false, false: false }[String(raw)];
      if (v === undefined) r.add("E_OPTION", `${ext.manifest.id} · ${id}`, "on or off");
      else choices.set(id, v);
    } else if (!o.choices.some((c) => c.id === raw)) r.add("E_OPTION", `${ext.manifest.id} · ${id}`, `one of ${o.choices.map((c) => c.id).join(", ")}`);
    else choices.set(id, raw);
  }
  return choices;
}

function sectionBytes(ops) {
  let body = 64;
  let blob = 0;
  for (const o of ops) {
    const payload = { guard: o.bytes?.length, when: o.bytes?.length, check: o.bytes?.length, write: (o.old?.length ?? 0) * 2, ptr: 32, tree: 12, resolve: (o.offsets?.length ?? 0) * 4, load: 0, wait: 0 }[o.op];
    body += 32 + up(payload ?? 0, 8);
    if (o.op === "load") blob += o.blob.length;
  }
  return up(body + blob, 4096);
}

/**
 * The source of one card bundle, in the form the card builder takes (targets -> modules -> records), from checked
 * extensions. request: { targets: [{ model, firmware }], options: { [extId]: { [option]: value } }, route?: "card" | "ram",
 * slots?: { data, code } (overrides the body's), kitUses?: { data, code } (bytes of each slot the kit's own modules on the
 * same card take; the extensions' blocks start after them) }.
 * Returns { source, plan, estimate, report }. `source` has sequence 0 and made_utc 0: the signing step sets both. Both routes
 * give the same modules and records, byte for byte, so what is tried in RAM is what goes on the card; the ram route's source
 * also carries the try-out flag (`try: true`) and asks for core API 3 at least. A card whose blocks need more than the older
 * cores' slots asks for the core whose slots hold them; a record in the coprocessor or av-cam space, or a `check`, asks for
 * core API 4.
 */
export function buildSource(exts, request) {
  const r = new Report();
  const route = request.route ?? "card";
  if (!ROUTES.includes(route)) r.add("E_ROUTE", "route", `${route}: card or ram`);
  for (const e of exts)
    if (!(e.manifest.routes ?? []).includes(route))
      r.add("E_ROUTE", e.manifest.id, route === "ram" ? "its author made it for the card only, not for a try in RAM" : "its author made it for a try in RAM only, not for the card");
  const ids = new Set();
  for (const e of exts) {
    if (ids.has(e.manifest.id)) r.add("E_CONFLICT", e.manifest.id, "the same extension twice");
    ids.add(e.manifest.id);
  }
  for (const e of exts) for (const c of e.manifest.conflicts ?? []) if (ids.has(c)) r.add("E_CONFLICT", e.manifest.id, `can't go on one card with ${c}`);
  const ordered = orderExtensions(exts, r) ?? [];
  const choicesOf = new Map(ordered.map((e) => [e.manifest.id, chooseOptions(e, request.options?.[e.manifest.id], r)]));
  if (request.targets.length > LIMITS.bundleTargets) r.add("E_LIMIT", "targets", `a card holds at most ${LIMITS.bundleTargets} cameras`);

  const source = { sequence: 0, made_utc: 0, disabled: false, try: route === "ram", targets: [] };
  const plan = [];
  const fileNames = new Set();
  let moduleCount = 0;
  let sectionTotal = 0;
  let wsRows = 0;

  for (const want of request.targets) {
    const tw = `${want.model} ${want.firmware}`;
    let slots = request.slots ?? null;
    const kit = { code: request.kitUses?.code ?? 0, data: request.kitUses?.data ?? 0 };
    const cursor = { ...kit };
    const modules = [];
    const planned = [];
    const names = new Set();
    const ranges = [];
    const choiceNumbers = new Map();
    let versionTxt = null;
    let coreApi = 1;
    let usesCp = false;
    for (const ext of ordered) {
      const id = ext.manifest.id;
      const entry = ext.manifest.targets.find((t) => t.model === want.model && t.firmware === want.firmware);
      if (!entry) {
        r.add("W_TARGET", id, tw);
        continue;
      }
      const tj = ext.targets.get(entry.file);
      if (!tj) continue;
      if (versionTxt && versionTxt !== tj.version_txt) r.add("E_TARGET", `${id} · ${tw}`, `version_txt ${tj.version_txt} differs from ${versionTxt}`);
      versionTxt ??= tj.version_txt;
      coreApi = Math.max(coreApi, intOf(tj.core_api_min ?? 1, 65535) ?? 1, intOf(ext.manifest.requires?.core_api ?? 1, 65535) ?? 1);

      slots ??= slotsFor(want.model, tj.version_txt);
      const placed = new Map();
      for (const [name, a] of ext.allocsByTarget?.get(entry.file) ?? []) {
        if (!slots) {
          r.add("E_SLOT", `${id} · ${tw}`, "no loader is known for this body and firmware, so neither are its slots (to build anyway: --slots data=N,code=N)");
          continue;
        }
        const base = up(cursor[a.slot], a.align);
        if (base + a.bytes > slots[a.slot])
          r.add("E_SLOT", `${id} · ${tw}`, `alloc "${name}" (${a.bytes} bytes) doesn't fit the ${a.slot} slot: ${slots[a.slot]} bytes, ${base} already taken (${kit[a.slot]} by the kit's own modules)`);
        cursor[a.slot] = base + a.bytes;
        placed.set(name, { ...a, base });
      }

      const before = r.errors.length;
      const mats = materialise(ext, entry, choicesOf.get(id), r);
      if (r.errors.length > before) continue;
      for (const mm of mats) {
        if (names.has(mm.name)) r.add("E_NAME", `${id} · ${tw}`, `module name ${mm.name} is already used on this card`);
        names.add(mm.name);
        const slotOf = (alloc) => placed.get(alloc);
        const emitPlace = (o) => {
          if (o.alloc !== undefined) {
            const a = slotOf(o.alloc);
            const file = SLOT_FILES[a?.slot ?? "data"];
            fileNames.add(file);
            return { space: "app", file, addr: hexOf(BigInt(a?.base ?? 0) + o.addr) };
          }
          const p = { space: o.space };
          if (o.file) {
            p.file = o.file;
            fileNames.add(o.file);
          }
          if (o.reg !== undefined) p.reg = o.reg;
          p.addr = hexOf(o.addr);
          return p;
        };
        const emitPtr = (v) => {
          if (v.alloc !== undefined) {
            const a = slotOf(v.alloc);
            const file = SLOT_FILES[a?.slot ?? "data"];
            fileNames.add(file);
            return { file, off: (a?.base ?? 0) + v.off };
          }
          if (v.file) fileNames.add(v.file);
          return v.file ? { file: v.file, off: v.off } : { off: v.off };
        };
        const choiceKey = mm.choice ? `${id}/${mm.choice}` : null;
        if (choiceKey && !choiceNumbers.has(choiceKey)) choiceNumbers.set(choiceKey, choiceNumbers.size + 1);
        if (choiceNumbers.size > LIMITS.choiceGroups) r.add("E_LIMIT", tw, `more than ${LIMITS.choiceGroups} choice groups`);
        const ops = mm.ops.map((o) => {
          switch (o.op) {
            case "guard":
              return { op: "guard", ...emitPlace(o), bytes: o.bytes.toString("hex") };
            case "when": {
              const w = { op: "when", ...emitPlace(o), bytes: o.bytes.toString("hex") };
              if (o.choice) w.choice = choiceNumbers.get(`${id}/${o.choice}`);
              return w;
            }
            case "write":
              return { op: "write", ...emitPlace(o), old: o.old.toString("hex"), new: o.new.toString("hex") };
            case "ptr": {
              const p = { op: "ptr", ...emitPlace(o), old: emitPtr(o.old), new: emitPtr(o.new) };
              if (o.check) p.check = true;
              return p;
            }
            case "tree":
              return { op: "tree", ...emitPlace(o), key: o.key, old: o.old, new: o.new };
            case "resolve":
              return { op: "resolve", space: o.space, addr: hexOf(o.addr), reg: o.reg, offsets: o.offsets };
            case "load":
              return { op: "load", ...emitPlace(o), blob: o.blob.toString("hex") };
            case "check":
              return { op: "check", space: "cp", check: o.check, bytes: o.bytes.toString("hex") };
            default:
              return { op: "wait", ms: o.ms };
          }
        });
        // Two modules may not change the same bytes, unless they are alternatives of one choice (only one can apply).
        for (const [k, o] of ops.entries()) {
          const src = mm.ops[k];
          let key;
          let start;
          let len;
          if (o.op === "write") [key, start, len] = [`${o.space}|${o.file ?? ""}`, BigInt(o.addr), BigInt(src.new.length)];
          else if (o.op === "load") [key, start, len] = [`${o.space}|${o.file ?? ""}`, BigInt(o.addr), BigInt(src.blob.length)];
          else if (o.op === "ptr" && !o.check) [key, start, len] = [`${o.space}|${o.file}`, BigInt(o.addr), 8n];
          else if (o.op === "tree") [key, start, len] = [`tree|${o.file}|${o.addr}|${o.key}`, 0n, 1n];
          else continue;
          if (o.reg !== undefined) continue;
          for (const x of ranges)
            if (x.key === key && x.module !== `${id}/${mm.name}` && start < x.end && x.start < start + len && !(choiceKey && x.choice === choiceKey))
              r.add("E_CONFLICT", tw, `${id} (${mm.name}) and ${x.module.replace("/", " (")}) both change ${o.file ?? o.space} ${o.addr ?? ""}`.trim());
          ranges.push({ key, start, end: start + len, module: `${id}/${mm.name}`, choice: choiceKey });
        }
        const writeSet = mm.writeSet.map((x) => {
          if (x.file) fileNames.add(x.file);
          return { ...x };
        });
        const out = { name: mm.name, version: moduleVersion(ext.manifest.version), class: ext.manifest.class, kind: mm.kind, when: ext.manifest.when, ops };
        if (writeSet.length) out.write_set = writeSet;
        modules.push(out);
        if (ops.some((o) => o.op === "when")) coreApi = Math.max(coreApi, 2);
        if (ops.some((o) => o.op === "check" || o.space === "cp" || o.space === "avcam")) usesCp = true;
        const bytes = sectionBytes(mm.ops);
        sectionTotal += bytes;
        wsRows += ops.filter((o) => ["write", "load", "ptr", "tree"].includes(o.op)).length;
        const counts = {};
        for (const o of ops) counts[o.op] = (counts[o.op] ?? 0) + 1;
        planned.push({ module: mm.name, extension: id, version: ext.manifest.version, class: ext.manifest.class, kind: mm.kind, records: counts, bytes });
      }
    }
    if (!modules.length) {
      r.add("E_TARGET", tw, "none of these extensions has anything for this camera");
      continue;
    }
    // The core the card needs: a try-out needs the one that knows the flag; blocks past the older cores' slots need the core
    // whose slots hold them (its slots are then the ones the plan shows). Slot sizes given by hand (--slots) raise nothing.
    const why = [];
    if (route === "ram" && coreApi < TRY_CORE_API) {
      coreApi = TRY_CORE_API;
      why.push("a try-out");
    }
    if (usesCp && coreApi < CP_CORE_API) {
      coreApi = CP_CORE_API;
      why.push("a record in the coprocessor or av-cam space, or a check");
    }
    if (!request.slots && slots) {
      const fit = coreForUse(want.model, versionTxt, cursor, coreApi);
      if (fit !== null && fit > coreApi) {
        why.push(`the blocks need the ${fmtBytes(slotsFor(want.model, versionTxt, fit).data)} data slot`);
        coreApi = fit;
      }
      slots = slotsFrom(want.model, versionTxt, coreApi) ?? slots;
    }
    moduleCount += modules.length;
    source.targets.push({ model: want.model, firmware: versionTxt, core_api_min: coreApi, modules });
    const slotPlan = (s) => ({ size: slots?.[s] ?? null, kit: kit[s], extensions: cursor[s] - kit[s], free: slots ? slots[s] - cursor[s] : null });
    plan.push({ model: want.model, firmware: want.firmware, version_txt: versionTxt, core_api_min: coreApi, core_api_why: why, route, modules: planned,
      slots: { code: slotPlan("code"), data: slotPlan("data") } });
  }
  if (moduleCount > LIMITS.bundleModules) r.add("E_LIMIT", "modules", `${moduleCount} modules; a card holds at most ${LIMITS.bundleModules}`);
  if (fileNames.size > LIMITS.bundleNames) r.add("E_LIMIT", "files", `${fileNames.size} mapped files named; a card holds at most ${LIMITS.bundleNames}`);
  const indexBytes = 32 + 96 * source.targets.length + 160 * moduleCount + 24 * wsRows + 32 * fileNames.size;
  const estimate = 4096 + up(indexBytes, 4096) + 4096 + sectionTotal;
  if (estimate > LIMITS.bundleBytes) r.add("E_LIMIT", "size", `about ${estimate} bytes; a card file holds at most ${LIMITS.bundleBytes}`);
  return { source, plan, estimate, report: r };
}

/* ------------------------------------------------------------------ new extensions and forks */

function inline(v) {
  if (Array.isArray(v)) return `[${v.map(inline).join(", ")}]`;
  if (isObj(v)) return Object.keys(v).length ? `{ ${Object.entries(v).map(([k, x]) => `${JSON.stringify(k)}: ${inline(x)}`).join(", ")} }` : "{}";
  return JSON.stringify(v);
}

/** JSON as people write it: two-space indent, short objects and lists on one line. */
export function pretty(v, indent = "") {
  const one = inline(v);
  if (!isObj(v) && !Array.isArray(v)) return one;
  if (indent.length + one.length <= 120) return one;
  const next = `${indent}  `;
  if (Array.isArray(v)) return `[\n${v.map((x) => next + pretty(x, next)).join(",\n")}\n${indent}]`;
  return `{\n${Object.entries(v).map(([k, x]) => `${next}${JSON.stringify(k)}: ${pretty(x, next)}`).join(",\n")}\n${indent}}`;
}

/** The code block template of `alext new --kind code`: its source, and the 44 bytes GNU as makes of it (checked with binutils 2.46). */
export const BLOCK_SOURCE = `// block.S: the code block of a code extension (alext/1).
//
// Build (any aarch64 GNU toolchain):
//   aarch64-linux-gnu-as src/block.S -o block.o
//   aarch64-linux-gnu-objcopy -O binary -j .text block.o resources/block.bin
// then run: alext hash <folder>
//
// The loader copies this block into the code slot at an address known only on the camera, so the code must not depend on
// where it is: reach everything through the link words below. The target file's ptr records fill them in before the hook
// is set, the same way the kit's own menu blocks are linked.

        .text
        .globl  block
block:
        b       entry                   // +0x00: a jump to the start of the block lands on the entry too
        .word   0                       // +0x04
appfw:  .quad   0                       // +0x08: where appFw.so is      (ptr: old { off: 0 }, new { file: appFw.so, off: 0 })
state:  .quad   0                       // +0x10: the block's data page  (ptr: old { off: 0 }, new { alloc: state, off: 0 })
orig:   .quad   0                       // +0x18: the function the hook replaces (ptr: new { file: appFw.so, off: its offset })
entry:                                  // +0x20: the hook points here
        // TODO: your code. x0 to x7 hold the replaced function's arguments: keep them (or save and restore them) for the
        // jump below. A link word is read like this:  adr x9, state  then  ldr x9, [x9]
        adr     x16, orig
        ldr     x16, [x16]
        br      x16                     // go on to the function the hook replaced
`;
export const BLOCK_BYTES = Buffer.from(["08000014", "00".repeat(28), "d0ffff10", "100240f9", "00021fd6"].join(""), "hex");

/**
 * The files of a new extension: kind "look" (a table and a pointer swap), "patch" (a guard and a write) or "code" (a block of
 * code in the code slot, linked by pointer records, entered through a hooked pointer). Every place and stock value is a TODO
 * the author fills in from the firmware. schema: relative paths to the two JSON schemas, or null. Returns a Map.
 */
export function scaffoldFiles({ kind = "patch", id, author, url, licence = "GPL-3.0-only", licenceText, model = "EXAMPLE-0", firmware = "1.00", schema = null }) {
  const tfile = `targets/${model}_${firmware}.json`;
  const TODO = "0xTODO";
  const stock = "TODO: the stock bytes at this place, read from this exact firmware (hex)";
  const names = { look: ["My look", "look"], patch: ["My change", "other"], code: ["My feature", "other"] }[kind];
  if (!names) throw new Error(`no kind ${kind}`);
  const manifest = {
    ...(schema ? { $schema: schema.manifest } : {}),
    format: FORMAT,
    id,
    name: names[0],
    version: "0.1.0",
    category: names[1],
    summary: "TODO: one line on what it does",
    authors: [url ? { name: author, url } : { name: author }],
    licence,
    class: kind === "code" ? "code" : "data",
    when: kind === "code" ? ["session"] : ["session", "wake"],
    routes: ["card", "ram"],
    ...(kind === "look"
      ? {
          options: [{ id: "strength", label: "Strength", type: "choice", default: "full", choices: [{ id: "soft", label: "Soft" }, { id: "full", label: "Full" }] }],
          resources: [{ name: "look", file: "resources/look.cube", type: "cube", sha256: "" }],
        }
      : {}),
    ...(kind === "code" ? { resources: [{ name: "block", file: "resources/block.bin", type: "bin", sha256: sha256(BLOCK_BYTES).toString("hex") }] } : {}),
    targets: [{ model, firmware, file: tfile, status: "test" }],
  };
  const guard = { op: "guard", space: "app", file: "appFw.so", addr: TODO, bytes: stock };
  const body = {
    look: {
      allocs: [{ name: "table", slot: "data", bytes: 17 * 17 * 17 * 3, align: 16 }],
      modules: [
        {
          name: "my_look",
          ops: [
            guard,
            {
              op: "write",
              space: "app",
              alloc: "table",
              addr: "0x0",
              new: { resource: "look", transform: "cube", params: { grid: 17, bits: 8, pack: "u8", order: "rgb", fastest: "r", mix: { option: "strength", map: { soft: 0.5, full: 1 } } } },
            },
            { op: "ptr", space: "app", file: "appFw.so", addr: TODO, old: { file: "appFw.so", off: TODO }, new: { alloc: "table", off: "0x0" } },
          ],
        },
      ],
    },
    patch: {
      modules: [{ name: "my_change", ops: [guard, { op: "write", space: "app", file: "appFw.so", addr: TODO, old: stock, new: "TODO: the new bytes (hex)" }] }],
    },
    code: {
      allocs: [
        { name: "block", slot: "code", bytes: 4096, align: 4096 },
        { name: "state", slot: "data", bytes: 4096, align: 4096 },
      ],
      modules: [
        {
          name: "my_feature",
          ops: [
            guard,
            { op: "write", space: "app", alloc: "block", addr: "0x0", new: { resource: "block", transform: "bytes" } },
            { op: "ptr", space: "app", alloc: "block", addr: "0x8", old: { off: "0x0" }, new: { file: "appFw.so", off: "0x0" } },
            { op: "ptr", space: "app", alloc: "block", addr: "0x10", old: { off: "0x0" }, new: { alloc: "state", off: "0x0" } },
            { op: "ptr", space: "app", alloc: "block", addr: "0x18", old: { off: "0x0" }, new: { file: "appFw.so", off: TODO } },
            { op: "ptr", space: "app", file: "appFw.so", addr: TODO, old: { file: "appFw.so", off: TODO }, new: { alloc: "block", off: "0x20" } },
          ],
        },
      ],
    },
  }[kind];
  const tj = { ...(schema ? { $schema: schema.target } : {}), model, firmware, version_txt: "TODO", ...body };
  const found =
    kind === "code"
      ? "TODO: for the hooked pointer, the function it held and every guard: which firmware file, how you found the place, how you read the stock bytes, and what the function does."
      : "TODO: for every guard and write: which firmware file, how you found the place, and how you read the stock bytes.";
  const readme = `# ${manifest.name}

TODO: what it does, in a few lines, and what it looks like on the camera.

## Status

| Camera | Firmware | Status | Evidence |
|---|---|---|---|
| ${model} | ${firmware} | Test: built, not run on a camera | |

## How the places were found

${found}
${
  kind === "code"
    ? `
## Building the code

The block's source is \`src/block.S\`. Build it with any aarch64 GNU toolchain, then refresh the hash:

\`\`\`sh
aarch64-linux-gnu-as src/block.S -o block.o
aarch64-linux-gnu-objcopy -O binary -j .text block.o resources/block.bin
node tools/alext/alext.mjs hash <this folder>
\`\`\`

Try it in RAM first (the app's RAM patches screen), then on a card.
`
    : ""
}
## Credits

${author}${url ? ` (${url})` : ""}. TODO: anyone whose work this is based on (also in extension.json, based_on).
`;
  const files = new Map([
    ["extension.json", `${pretty(manifest)}\n`],
    [tfile, `${pretty(tj)}\n`],
    ["README.md", readme],
    ["LICENSE", licenceText ?? `TODO: Put the full text of ${licence} here.\n`],
  ]);
  if (kind === "code") {
    files.set("src/block.S", BLOCK_SOURCE);
    files.set("resources/block.bin", Buffer.from(BLOCK_BYTES));
  }
  return files;
}

/** A fork: the same files under a new id and author, with the original credited in based_on. Never signed. */
export function forkFiles(ext, { id, author, url }) {
  const m = structuredClone(ext.manifest);
  const credit = { what: `${m.name} ${m.version} (${m.id})`, by: m.authors.map((a) => a.name).join(", ") };
  if (m.authors[0]?.url) credit.url = m.authors[0].url;
  credit.licence = m.licence;
  credit.changes = "TODO: say what you changed";
  m.id = id;
  m.authors = [url ? { name: author, url } : { name: author }];
  m.based_on = [...(m.based_on ?? []), credit];
  const files = new Map([...ext.files].filter(([n]) => n !== "SIGNATURE"));
  files.set("extension.json", Buffer.from(`${pretty(m)}\n`, "utf8"));
  return files;
}

/** Writes each resource's SHA-256 into the manifest. Returns the new manifest text, or null if nothing changed. */
export function rehash(files) {
  const m = JSON.parse(stripBom(files.get("extension.json").toString("utf8")));
  let changed = false;
  for (const res of m.resources ?? []) {
    const data = files.get(res.file);
    if (!data) continue;
    const h = sha256(data).toString("hex");
    if (res.sha256 !== h) {
      res.sha256 = h;
      changed = true;
    }
  }
  return changed ? `${pretty(m)}\n` : null;
}

export { TRANSFORMS, RESERVED_TRANSFORMS, PackageError };
