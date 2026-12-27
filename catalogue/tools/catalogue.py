# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""catalogue.py: look after the catalogue (catalogue/README.md says how it is laid out and why).

    python catalogue/tools/catalogue.py check [--firmware-root DIR]
        Every file: format and credit, names, folders. Every feature file: made by its recipe's current version from its own
        inputs (no hand edits). No feature writes a byte another feature of that camera guards or writes. With --firmware-root (extracted updates, each under its firmware.toml extracted_as name): each
        camera's files are the ones firmware.toml names, and every feature file is made again from them and must come out the same.
    python catalogue/tools/catalogue.py firmware MODEL/FIRMWARE --firmware DIR --extracted-as NAME [--file NAME[=PATH]] ...
        Write (or update) cameras/MODEL/FIRMWARE/firmware.toml from an extracted update: /version.txt and each named file's
        size and SHA-256. A file already listed stays listed.
    python catalogue/tools/catalogue.py matrix [--out FILE]
        The support matrix (Markdown), made from the feature files and the run records. Every camera result names the route
        it was seen on (over the USB kit, from the card, from RAM).
    python catalogue/tools/catalogue.py extensions --out DIR [--id-prefix NAME]
        Each feature as an alext/1 extension folder (extension.json, targets/, README.md, LICENSE) for the app and for
        `node tools/alext/alext.mjs check`. Ids are arcanelantern.<feature>, which alext accepts only signed with the release
        key; --id-prefix check gives check.<feature> to check an unsigned build. A target is `works` when a camera run works
        on one of the feature's own routes (feature.toml). A `data` feature is also `works` where it works on any route, once
        it has worked from an own route on some camera; for a `code` feature another route leaves it at `test`.
    python catalogue/tools/catalogue.py sites --out FILE
        The app's site map: every guard and write of every feature file, per camera and firmware, with each file's size, a label
        for each place (a recipe input's name where its address is one), its offset from the module's first write, the runs and
        the matrix's own result text. Compact JSON (format alsites/1), made from the checked catalogue only.
    python catalogue/tools/catalogue.py slots --out FILE
        What the start-up loader lends a card's modules, for the app: the slot sizes of each loader core interface
        (platform/core_api.json) and every body and firmware that has a loader (a platform.json). Compact JSON (format
        alslots/1), made from the checked catalogue only.
    python catalogue/tools/catalogue.py card MODEL/FIRMWARE --features F1,F2,... --out SOURCE.json [--sequence N] [--made-utc T]
                                            [--bundle-id HEX] [--try]
        The source of a card file (ALANTERN.BIN) for one camera and firmware, from the catalogue's features in the order given:
        what loader/tools/alb.py build and crates/bundle take. Each feature's blocks (allocs) are placed in the loader's slots
        one after another, aligned, and its records turned into places in the slot files; the card must fit the slots of the core
        it asks for and of every newer core (platform/core_api.json); every coprocessor write must lie in the body's coprocessor
        windows (platform.json). Module names are the design names with "-" for "_", as the camera's loader reports them; each
        module takes its feature's class and when (feature.toml); each feature's choice (WHEN records of one choice name) gets the
        card's next choice number.
        Signing is not done here: the source holds no key.
    python catalogue/tools/catalogue.py card-vectors --out FILE
        `card`'s answers on cases the app's own card builder must give the same (format alcardvectors/1): for every body and
        firmware with a loader, each feature alone (ordinary and try-out) and all together (try-out), the source or the refusal.
    python catalogue/tools/catalogue.py compile --out FILE
        The catalogue file the app ships (compact JSON, format alcatalogue/1), made from the checked catalogue only: the
        families, the features, and for every camera and firmware its facts (version.txt, DeviceInfo.xml's size and SHA-256,
        whether its loader can be installed) and each feature's design, status, result, evidence, runs and records. The same
        catalogue gives the same bytes. Not signed here: `node tools/alext/alext.mjs catalogue-sign FILE --key KEY.pem`
        writes FILE.sig with the release key.
    python catalogue/tools/catalogue.py bodies --out FILE
        The app's list of cameras (compact JSON, format albodies/1), small enough to load at start: for every camera in its
        order, the names, line, family, firmware it lists, public kit, where the kit stands, the menu paths a person follows,
        and the Plans tab's cells (plans.toml's columns: the kits' own words, not the catalogue's statuses). Made from the
        checked catalogue only, with the content name of the catalogue file made from the same catalogue.
    python catalogue/tools/catalogue.py import-report FILE|- [--ref URL] [--who TEXT] [--date YYYY-MM-DD] [--route R]
                                                    [--result R] [--seen TEXT] [--dry-run]
        A draft run record from a test report the app made (a GitHub issue's text, a saved report, or - for the clipboard
        pasted on standard input): it reads the report's alreport block (alreport/2, or the older alreport/1) and, from an
        issue, its Result and What you saw. One record per catalogue feature the report names for that camera and firmware;
        features not in the catalogue yet are listed and skipped. An alreport/2 block names each item's own design, so a
        report from an older app is never credited to a newer design, and says what the camera did with each item: one that
        was refused or failed becomes a `fails` record, one that was skipped or not run becomes none. The conditions the
        report names (NTSC or PAL, the dial at the start, the app's and the loader's version) go into the record. Refused
        for a demo run, a report that is not a test result, or a camera, firmware or route the catalogue does not have.
        Serial numbers, MAC addresses and user folders are taken out of what was seen. The owner reads each draft before
        committing it: a report is a person's word, and the matrix counts only reviewed runs.
    python catalogue/tools/catalogue.py kits --kits-root DIR [--camera MODEL] [--out FILE]
        The public kits beside the catalogue (Markdown, read only). DIR holds the kit repositories, each in a folder named as
        its camera.toml `kit` says. For every body: each design of its kit made for that firmware, what it writes, whether a
        card of the start-up loader could carry it there (appFw.so and the loader's slots; coprocessor writes only inside that
        body's windows for the design; the av-cam image guards only; no other library), and whether the catalogue has it with
        the same bytes (appFw.so and coprocessor RAM). Then the catalogue's modules that no kit design names. Nothing is written but FILE.
Standard library only (Python 3.11+). Nothing here is sent anywhere."""

import argparse
import datetime
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalib as C  # noqa: E402
import kits as K  # noqa: E402
from catalib import Refused  # noqa: E402

CATEGORIES = {"look", "display", "menu", "recording", "sensor", "other"}
RUN_KEYS = ["format", "credit", "feature", "design", "date", "on", "who", "route", "result", "seen", "ref"]
# After those, a camera run may say under which conditions it was made: any of these, in this order.
#   video    ntsc or pal: the camera's video system
#   start    stills or movie: where the mode dial stood when the change was put in place
#   applied  true or false: the camera's own word that the change was put in place (not the person's)
#   app      the version of the app that made the report
#   loader   the version of the start-up loader that put it in place (card and RAM routes)
RUN_OPTIONAL = ["video", "start", "applied", "app", "loader"]
RUN_VIDEO = {"ntsc", "pal"}
RUN_START = {"stills", "movie"}
RUN_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,31}$")
RESULTS = {"camera": {"works", "partly", "fails"}, "emulator": {"passes", "fails"}}
ROUTES = {"camera": {"usb-kit", "ram", "card"}, "emulator": {None}}
RUN_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_([a-z][a-z0-9-]*)_(camera|emulator)(_\d+)?\.json$")
VERSION_TXT_RE = re.compile(r"^[A-Za-z0-9._-]{1,31}$")
# camera.toml: what the app shows of a body. A body lists the firmware the app offers for it; a firmware with no folder is
# offered by name only (its facts are not read yet: nothing can be applied there).
CAMERA_KEYS = {"format", "credit", "model", "id", "name", "full_name", "family", "line", "order", "firmware", "kit", "kit_version",
               "stage", "menus", "plans"}
LINES = ("Alpha", "Cinema Line", "ZV")
CAMERA_ID_RE = re.compile(r"^[a-z][a-z0-9]{0,15}$")
KIT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
# The Plans tab's words for where a body's public kit stands (plans.toml, camera.toml [plans]); not the catalogue's statuses.
PLAN_STATUSES = {"works", "test", "emulated", "planned"}
PLANS = "plans.toml"
BODIES_FORMAT = "albodies/1"


class Report:
    def __init__(self):
        self.problems = []
        self.notes = []

        self.platforms = 0
        self.loaders = []                                    # (model, firmware, version_txt) of each sound platform.json

    def bad(self, msg):
        self.problems.append(msg)


# ---------------------------------------------------------------- firmware.toml

PRESETS = "0110_backup"                                     # the folder of an update that holds each product's stored settings


def preset_names(root, model):
    """The names this update's own files give the body, or None when they give only `model` (or the update has no presets).
    One update can serve several product names: the FX6's holds the stored settings of the ILME-FX6, the ILME-FX6V and the
    ILME-FX6T, and a camera says the one it was sold as. A name is a word like the model's own (the same letters before the
    first hyphen) in a stored-settings file of the update."""
    head = model.split("-")[0]
    if not head or head == model:
        return None
    pat = re.compile(rb"(?<![A-Za-z0-9_.-])" + re.escape(head.encode("ascii")) + rb"-[A-Z0-9]{1,10}(?![A-Za-z0-9_-])")
    names = set()
    for d in sorted(q for q in Path(root).rglob(PRESETS) if q.is_dir()):
        for f in sorted(q for q in d.rglob("*.bin") if q.is_file()):
            names.update(m.group(0).decode("ascii") for m in pat.finditer(f.read_bytes()))
    if not names or names == {model}:
        return None
    if model not in names:
        raise Refused("this update's stored settings name %s, not %s: is it this camera's update?" % (", ".join(sorted(names)), model))
    return sorted(names)


def names_ok(names, model):
    """firmware.toml's `names`, when it has the key: two or more names, sorted, the model among them."""
    return (isinstance(names, list) and len(names) >= 2 and names == sorted(set(names)) and model in names
            and all(isinstance(n, str) and C.MODEL_RE.match(n) for n in names))


def firmware_text(model, firmware, version_txt, version_txt_path, extracted_as, files, names=None):
    top = {"model": model, "firmware": firmware, "version_txt": version_txt, "version_txt_path": version_txt_path,
           "extracted_as": extracted_as}
    if names:
        top["names"] = list(names)                             # every name the update's own files give this body (preset_names)
    tables = C.header_tables() + [(["files", name], files[name]) for name in sorted(files)]
    return C.dump_toml(top, tables, "Written by catalogue/tools/catalogue.py firmware: run it again rather than editing this file.\n"
                                    "extracted_as and the paths say where the extracted update is on the computer that checks it.")


def pick(root, name):
    """The one file called `name` in an extracted update: copies inside the updater's own image are skipped."""
    hits = [p for p in root.rglob(name) if p.is_file()]
    main = [p for p in hits if not any(s in p.as_posix() for s in ("initrd", "_updater/"))]
    if len(main) != 1:
        raise Refused("%d copies of %s in %s (%s): name one with --file %s=PATH" % (len(main), name, root, ", ".join(
            p.relative_to(root).as_posix() for p in main) or "none", name))
    return main[0]


def cmd_firmware(a):
    vd = C.version_dir(a.camera)
    model, firmware = vd.parent.name, vd.name
    root = Path(a.firmware)
    fw_path = vd / "firmware.toml"
    old = C.load_toml(fw_path) if fw_path.is_file() else {}
    files = {k: dict(v) for k, v in old.get("files", {}).items()}
    vt = root / a.version_txt if a.version_txt else pick(root, "version.txt")
    if not vt.is_file():
        raise Refused("%s: no such file in %s" % (a.version_txt, root))
    version_txt = vt.read_text(encoding="ascii").strip()
    if not VERSION_TXT_RE.match(version_txt):
        raise Refused("version.txt reads %r: not a camera version line" % version_txt)
    for spec in a.file or []:
        name, _, path = spec.partition("=")
        p = root / path if path else pick(root, name)
        if not p.is_file():
            raise Refused("%s: %s is no file in %s" % (name, path, root))
        files[name] = {"sha256": C.sha256_file(p), "size": p.stat().st_size, "update_path": p.relative_to(root).as_posix()}
    if not files:
        raise Refused("name at least one file the features need: --file appFw.so")
    names = preset_names(root, model)
    text = firmware_text(model, firmware, version_txt, vt.relative_to(root).as_posix(), a.extracted_as, files, names)
    print("%s: %s (version.txt %s; %s%s)" % (C.rel(fw_path), "written" if C.write_text(fw_path, text) else "unchanged", version_txt,
                                            ", ".join(sorted(files)), "; names " + ", ".join(names) if names else ""))
    return 0


# ---------------------------------------------------------------- check

def plan_columns():
    """plans.toml's columns, in order: [(id, label)]."""
    f = C.load_toml(C.ROOT / PLANS)
    C.require_header(f, PLANS)
    cols = f.get("column", [])
    ids = [c.get("id") for c in cols]
    if not cols or len(set(ids)) != len(ids) or any(set(c) != {"id", "label"} or not CAMERA_ID_RE.match(str(c["id"]))
                                                   or not (0 < len(str(c["label"])) <= 40) for c in cols):
        raise Refused("%s: every [[column]] has a unique id (lower-case letters and digits) and a label (1-40), nothing else" % PLANS)
    return [(c["id"], c["label"]) for c in cols]


def check_camera(cdir, cam, families, columns, seen, rep):
    """camera.toml: the body's names, line, order, firmware list, public kit, stage, menus and plan cells."""
    where = C.rel(cdir / "camera.toml")
    bad = lambda msg: rep.bad("%s: %s" % (where, msg))  # noqa: E731
    if cam.get("model") != cdir.name or cam.get("family") not in families:
        bad("model must be the folder's name, and family one of families/")
    if set(cam) - CAMERA_KEYS:
        bad("unknown keys %s" % ", ".join(sorted(set(cam) - CAMERA_KEYS)))
    for key, most in (("name", 20), ("full_name", 40), ("stage", 120)):
        if not (isinstance(cam.get(key), str) and 0 < len(cam[key]) <= most):
            bad("%s must be set (1-%d characters)" % (key, most))
    if not CAMERA_ID_RE.match(str(cam.get("id", ""))) or cam.get("id") in seen["id"]:
        bad("id must be lower-case letters and digits, and no other camera's")
    if not (isinstance(cam.get("order"), int) and cam["order"] > 0) or cam.get("order") in seen["order"]:
        bad("order must be a whole number from 1, and no other camera's")
    seen["id"].add(cam.get("id"))
    seen["order"].add(cam.get("order"))
    if cam.get("line") not in LINES:
        bad("line must be one of %s" % ", ".join(LINES))
    fws = cam.get("firmware")
    if not (isinstance(fws, list) and fws and len(set(fws)) == len(fws) and all(isinstance(f, str) and C.FIRMWARE_RE.match(f) for f in fws)):
        bad("firmware must list the firmware the app offers (like \"6.02\"), each once")
        fws = []
    for vd in sorted(p for p in cdir.iterdir() if p.is_dir()):
        if vd.name not in fws:
            bad("firmware %s has a folder but is not in the firmware list" % vd.name)
    if "kit" in cam and not KIT_RE.match(str(cam["kit"])):
        bad("kit must be the public kit's repository name")
    if "kit_version" in cam and not (isinstance(cam["kit_version"], str) and 0 < len(cam["kit_version"]) <= 12 and "kit" in cam):
        bad("kit_version must be short text, and only with a kit")
    menus = cam.get("menus")
    if not (isinstance(menus, dict) and set(menus) <= {"version", "usb"} and all(isinstance(v, str) and 0 < len(v) <= 80 for v in menus.values())
            and "version" in menus):
        bad("[menus] must give version (and may give usb): the menu paths a person follows, 1-80 characters each")
    plans = cam.get("plans", {})
    cols = {c for c, _ in columns}
    if not isinstance(plans, dict) or set(plans) - cols or any(v not in PLAN_STATUSES for v in plans.values()):
        bad("[plans] takes plans.toml's column ids, each one of %s" % ", ".join(sorted(PLAN_STATUSES)))


def check_family(path, rep):
    f = C.load_toml(path)
    C.require_header(f, C.rel(path))
    if f.get("id") != path.stem or not f.get("name"):
        rep.bad("%s: id must be the file's name, and name must be set" % C.rel(path))


def check_feature(fdir, rep):
    where = C.rel(fdir / "feature.toml")
    f = C.load_toml(fdir / "feature.toml")
    C.require_header(f, where)
    if f.get("id") != fdir.name or not C.FEATURE_RE.match(fdir.name):
        rep.bad("%s: id must be the folder's name (lower-case letters, digits, -)" % where)
    if not re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", str(f.get("version", ""))):
        rep.bad("%s: version must be MAJOR.MINOR.PATCH" % where)
    if f.get("category") not in CATEGORIES:
        rep.bad("%s: category must be one of %s" % (where, ", ".join(sorted(CATEGORIES))))
    if f.get("class") not in ("data", "code") or not set(f.get("when", [])) <= {"session", "wake"} or "session" not in f.get("when", []):
        rep.bad("%s: class must be data or code, and when must hold session (and may hold wake)" % where)
    if not f.get("routes") or not set(f["routes"]) <= {"card", "ram"} or not (0 < len(f.get("name", "")) <= 60) \
            or not (0 < len(f.get("summary", "")) <= 200):
        rep.bad("%s: routes (card, ram), name (1-60) and summary (1-200) must be set" % where)
    use = f.get("use")
    if use is not None and not (isinstance(use, str) and 0 < len(use) <= 700 and "\n" not in use):
        rep.bad("%s: use, when given, is one paragraph of 1 to 700 characters (how to use the feature and how to check it)" % where)
    if not (fdir / "README.md").is_file():
        rep.bad("%s: every feature has a README.md" % C.rel(fdir))
    mod = C.load_recipe(fdir.name)
    r = mod.RECIPE
    if not (isinstance(r.get("version"), int) and re.fullmatch(r"[0-9a-f]{32}", r.get("build", ""))):
        rep.bad("%s: RECIPE needs an integer version and a 32-hex-digit build id" % C.rel(fdir / "recipe.py"))
    return f, mod


def recorded_reader(doc):
    """For checking without the firmware: the stock bytes a guard or a write needs are the ones the file records at that place
    (a guard's bytes, a write's old bytes)."""
    known = {}
    for m in doc.get("target", {}).get("modules", []):
        for op in m.get("ops", []):
            if op.get("op") == "guard" and "file" in op:
                known[(op.get("file"), op.get("addr"), len(op.get("bytes", "")) // 2)] = bytes.fromhex(op["bytes"])
            elif op.get("op") == "write" and "file" in op:
                known.setdefault((op.get("file"), op.get("addr"), len(op.get("old", "")) // 2), bytes.fromhex(op["old"]))

    def read(name, va, n):
        b = known.get((name, hex(va), n))
        if b is None:
            raise Refused("the recipe guards %d bytes at %s %#x, which the file does not record" % (n, name, va))
        return b
    return read


def check_feature_file(path, mod, fw, model, firmware, rep, data):
    where = C.rel(path)
    doc = C.load_json(path)
    C.require_header(doc, where)
    r = mod.RECIPE
    if doc.get("recipe", {}).get("build") != r["build"] or doc.get("recipe", {}).get("version") != r["version"]:
        rep.bad("%s: made by an older recipe (%s); run features/%s/recipe.py build %s/%s" % (where, doc.get("recipe"), r["feature"],
                                                                                          model, firmware))
        return doc
    if doc.get("files") != {n: fw["files"].get(n, {}).get("sha256") for n in mod.FILES}:
        rep.bad("%s: made from other files than firmware.toml names; run the recipe again" % where)
        return doc
    try:
        want = C.make_file(mod, model, firmware, fw, doc.get("inputs"), data=data,
                           read=None if data is not None else recorded_reader(doc))
    except Refused as e:
        rep.bad("%s: %s" % (where, e))
        return doc
    if C.dumps(want) != path.read_text(encoding="utf-8"):
        rep.bad("%s: not what the recipe makes from its inputs%s; change only inputs, then run the recipe"
                % (where, "" if data is not None else " (checked without the firmware)"))
    return doc


def shared_bytes(docs):
    """[(feature that writes, feature that has the byte, op, place)]: where one feature of a camera writes a byte that another one
    guards or writes. A guard holds the camera's stock bytes, so the second feature of such a pair is refused, or put back, once
    the first is on: the two could not be on one card. A feature's own blocks (allocs) are its alone and are left out. A tree record
    names a table and a key, so two of them meet only at the same key of the same table."""
    have = {}
    for name, doc in docs.items():
        have[name] = []
        for op in (op for m in doc["target"]["modules"] for op in m["ops"] if "addr" in op and "alloc" not in op):
            n = 8 if op["op"] in ("ptr", "tree") else len(op.get("bytes", op.get("new", ""))) // 2
            have[name].append(((op.get("space"), op.get("file"), op.get("key")), int(op["addr"], 16), n, op["op"]))
    out = []
    for one, ops in sorted(have.items()):
        for where, addr, n, _ in (o for o in ops if o[3] not in ("guard", "when")):
            for other in sorted(set(have) - {one}):
                out += [(one, other, o, hex(addr)) for w, x, k, o in have[other] if w == where and x < addr + n and addr < x + k]
    return out


def check_platform_file(path, mod, fw, model, firmware, rep, data):
    """platform.json: made by the current platform recipe, from the files firmware.toml names, and exactly what the recipe makes
    from its inputs (with the camera's own files at hand: from them; without: from the facts it records, shape only)."""
    where = C.rel(path)
    doc = C.load_json(path)
    C.require_header(doc, where)
    r = mod.RECIPE
    if doc.get("recipe", {}).get("build") != r["build"] or doc.get("recipe", {}).get("version") != r["version"]:
        rep.bad("%s: made by an older recipe (%s); run platform/recipe.py build %s/%s" % (where, doc.get("recipe"), model, firmware))
        return
    if doc.get("files") != {n: fw["files"].get(n, {}).get("sha256") for n in mod.FILES}:
        rep.bad("%s: made from other files than firmware.toml names; run the recipe again" % where)
        return
    try:
        want = mod.make_file(model, firmware, fw, doc.get("inputs"), data=data, recorded=None if data is not None else doc.get("facts"))
    except Refused as e:
        rep.bad("%s: %s" % (where, e))
        return
    if C.dumps(want) != path.read_text(encoding="utf-8"):
        rep.bad("%s: not what the recipe makes from its inputs%s; change only inputs, then run the recipe"
                % (where, "" if data is not None else " (checked without the firmware)"))


def check_run(path, vd, docs, rep):
    where = C.rel(path)
    m = RUN_NAME.match(path.name)
    run = C.load_json(path)
    C.require_header(run, where)
    extra = list(run)[len(RUN_KEYS):]
    if list(run)[:len(RUN_KEYS)] != RUN_KEYS or extra != [k for k in RUN_OPTIONAL if k in extra]:
        rep.bad("%s: keys must be exactly %s, in that order, then any of %s, in that order" % (where, ", ".join(RUN_KEYS),
                                                                                             ", ".join(RUN_OPTIONAL)))
        return None
    if not m or m.group(1) != run["date"] or m.group(2) != run["feature"] or m.group(3) != run["on"]:
        rep.bad("%s: the name must be <date>_<feature>_<camera|emulator>[_n].json and agree with the record" % where)
        return None
    if run["feature"] not in docs:
        rep.bad("%s: %s.json is not in %s" % (where, run["feature"], C.rel(vd)))
        return None
    if run["result"] not in RESULTS[run["on"]] or run["route"] not in ROUTES[run["on"]]:
        rep.bad("%s: result must be one of %s and route one of %s for a run on %s" % (where, sorted(RESULTS[run["on"]]),
                                                                                      sorted(map(str, ROUTES[run["on"]])), run["on"]))
        return None
    if not all(isinstance(run[k], str) and run[k] for k in ("design", "who", "seen", "ref")):
        rep.bad("%s: design, who, seen and ref must be filled in" % where)
        return None
    if extra and run["on"] != "camera":
        rep.bad("%s: only a run on a camera has conditions (%s)" % (where, ", ".join(extra)))
        return None
    ok = {"video": lambda v: v in RUN_VIDEO, "start": lambda v: v in RUN_START, "applied": lambda v: isinstance(v, bool),
          "app": lambda v: isinstance(v, str) and bool(RUN_VERSION.match(v)),
          "loader": lambda v: isinstance(v, str) and bool(RUN_VERSION.match(v))}
    wrong = [k for k in extra if not (isinstance(run[k], (str, bool)) and ok[k](run[k]))]
    if wrong:
        rep.bad("%s: %s: video is ntsc or pal, start is stills or movie, applied is true or false, app and loader are versions"
                % (where, ", ".join(wrong)))
        return None
    return run


def walk(firmware_root=None):
    """Check everything. Returns (report, [(model, firmware, {feature: doc}, [runs])])."""
    rep = Report()
    out = []
    for p in sorted(C.ROOT.rglob("*")):
        if p.is_file() and p.suffix in (".json", ".toml", ".md", ".py") and "build" not in p.relative_to(C.ROOT).parts[:1]:
            if b"\r" in p.read_bytes():
                rep.bad("%s: CR line endings (the catalogue is LF only)" % C.rel(p))
    try:
        C.load_core_slots()
    except (Refused, ValueError) as e:
        rep.bad("%s" % e)
    families = set()
    for p in sorted((C.ROOT / "families").glob("*.toml")):
        try:
            check_family(p, rep)
            families.add(p.stem)
        except Refused as e:
            rep.bad(str(e))
    platform = None
    try:
        platform = C.load_platform_recipe()
    except Refused as e:
        rep.bad(str(e))
    mods = {}
    for name in C.features():
        try:
            _, mods[name] = check_feature(C.ROOT / "features" / name, rep)
        except Refused as e:
            rep.bad(str(e))
    columns = []
    try:
        columns = plan_columns()
    except (Refused, FileNotFoundError) as e:
        rep.bad(str(e))
    seen = {"id": set(), "order": set()}
    for cdir in sorted(p for p in (C.ROOT / "cameras").iterdir() if p.is_dir()):
        try:
            cam = C.load_toml(cdir / "camera.toml")
            C.require_header(cam, C.rel(cdir / "camera.toml"))
            check_camera(cdir, cam, families, columns, seen, rep)
        except (Refused, FileNotFoundError) as e:
            rep.bad("%s: %s" % (C.rel(cdir), e))
        for vd in sorted(p for p in cdir.iterdir() if p.is_dir()):
            model, firmware = cdir.name, vd.name
            try:
                C.version_dir("%s/%s" % (model, firmware))
                fw = C.load_toml(vd / "firmware.toml")
                C.require_header(fw, C.rel(vd / "firmware.toml"))
                if (fw.get("model"), fw.get("firmware")) != (model, firmware) or not VERSION_TXT_RE.match(fw.get("version_txt", "")):
                    raise Refused("%s: model, firmware and version_txt must match the folders" % C.rel(vd / "firmware.toml"))
                if "names" in fw and not names_ok(fw["names"], model):
                    raise Refused("%s: names must be two or more names in order, the model among them" % C.rel(vd / "firmware.toml"))
                text = firmware_text(model, firmware, fw["version_txt"], fw["version_txt_path"], fw["extracted_as"], fw["files"],
                                     fw.get("names"))
                if text != (vd / "firmware.toml").read_text(encoding="utf-8"):
                    raise Refused("%s: edited by hand; run catalogue.py firmware again" % C.rel(vd / "firmware.toml"))
            except (Refused, FileNotFoundError, KeyError) as e:
                rep.bad("%s: %s" % (C.rel(vd), e))
                continue
            data_all = None
            if firmware_root:
                try:
                    where = Path(firmware_root) / fw["extracted_as"]
                    data_all = C.read_files(fw, sorted(fw["files"]), where)
                    vt = (where / fw["version_txt_path"]).read_text(encoding="ascii").strip()
                    if vt != fw["version_txt"]:
                        raise Refused("version.txt reads %s, firmware.toml says %s" % (vt, fw["version_txt"]))
                    names = preset_names(where, model)
                    if names != fw.get("names"):
                        raise Refused("the update's stored settings give the names %s, firmware.toml says %s" % (
                            ", ".join(names or [model]), ", ".join(fw.get("names") or [model])))
                except (Refused, FileNotFoundError) as e:
                    rep.bad("%s: %s" % (C.rel(vd), e))
                    continue
            docs, runs = {}, []
            for p in sorted(vd.iterdir()):
                if p.name in ("firmware.toml", "runs"):
                    continue
                if p.name == C.PLATFORM and platform:
                    try:
                        need = {n: data_all[n] for n in platform.FILES} if data_all is not None else None
                        before = len(rep.problems)
                        check_platform_file(p, platform, fw, model, firmware, rep, need)
                        rep.platforms += 1
                        if len(rep.problems) == before:
                            rep.loaders.append((model, firmware, fw["version_txt"]))
                    except (Refused, ValueError, KeyError) as e:
                        rep.bad("%s: %s" % (C.rel(p), e))
                    continue
                if p.suffix != ".json" or p.stem not in mods:
                    rep.bad("%s: not a catalogue file (only firmware.toml, platform.json, <feature>.json and runs/ belong here)" % C.rel(p))
                    continue
                mod = mods[p.stem]
                data = {n: data_all[n] for n in mod.FILES} if data_all is not None else None
                try:
                    docs[p.stem] = check_feature_file(p, mod, fw, model, firmware, rep, data)
                except (Refused, ValueError, KeyError) as e:
                    rep.bad("%s: %s" % (C.rel(p), e))
            for one, other, op, place in shared_bytes({n: d for n, d in docs.items() if d}):
                rep.bad("%s: %s writes %s, which %s %s: they could not be on one card" % (
                    C.rel(vd / (one + ".json")), one, place, other, "guards as stock" if op in ("guard", "when") else "writes too"))
            for p in sorted((vd / "runs").glob("*")) if (vd / "runs").is_dir() else []:
                try:
                    run = check_run(p, vd, docs, rep)
                    if run:
                        runs.append(run)
                except (Refused, ValueError) as e:
                    rep.bad("%s: %s" % (C.rel(p), e))
            out.append((model, firmware, docs, runs))
    return rep, out


def cmd_check(a):
    rep, rows = walk(a.firmware_root)
    n_feat = sum(len(d) for _, _, d, _ in rows)
    n_runs = sum(len(r) for _, _, _, r in rows)
    print("catalogue: %d camera firmware(s), %d feature file(s), %d run record(s)%s" % (
        len(rows), n_feat, n_runs, "; every feature file made again from the camera's own files" if a.firmware_root else
        "; checked without the firmware (give --firmware-root to remake every file from the camera's own files)"))
    if rep.platforms:
        print("loader: %d platform file(s)" % rep.platforms)
    for p in rep.problems:
        print("  PROBLEM: " + p)
    print("OK" if not rep.problems else "%d problem(s)" % len(rep.problems))
    return 0 if not rep.problems else 1


# ---------------------------------------------------------------- status, matrix, extensions

ROUTE_ORDER = ["usb-kit", "card", "ram"]                                     # every route a camera run can have (ROUTES)
ROUTE_SEEN = {"usb-kit": "over the USB kit", "card": "from the card", "ram": "from RAM"}
ROUTE_NAME = {"usb-kit": "USB kit", "card": "card", "ram": "RAM"}
RESULT_SEEN = {"works": "works", "partly": "partly works", "fails": "fails"}


def current_runs(doc, runs):
    """The run records of the feature's current design, oldest first (walk() gives them in file-name order; the date leads)."""
    design = doc["inputs"]["design"]
    return [r for r in runs if r["feature"] == doc["feature"] and r["design"] == design]


def proven_features(rows, routes):
    """{feature: [(model, firmware, route)]}: where a feature has worked on a camera from one of its own routes, in that
    camera's current design. That is the proof that the card or RAM route puts the feature's records in place (status()).
    Every camera's file is made by the feature's one recipe (check sees to that), so the records are of the same kind on
    every body; only the places differ, and those each camera's own runs show."""
    out = {}
    for model, firmware, docs, runs in rows:
        for name, doc in docs.items():
            for r in current_runs(doc, runs):
                if r["on"] == "camera" and r["result"] == "works" and r["route"] in routes[name]:
                    where = out.setdefault(name, [])
                    if (model, firmware, r["route"]) not in where:
                        where.append((model, firmware, r["route"]))
    return out


def proof(doc, klass, proven):
    """Where this data feature has worked from one of its own routes ([(model, firmware, route)]); empty for a code feature,
    whose every camera has to show it for itself."""
    return list(proven.get(doc["feature"], [])) if klass == "data" else []


def status(doc, runs, routes, klass="code", proven=None):
    """(alext status, the camera runs that make it works) for the feature's current design, as an extension that offers `routes`
    (feature.toml). A camera run counts for the route it was made on: a run over the USB kit shows that the change works on
    that camera, not that the card or RAM route puts it there. So `works` needs a camera run that works on one of the
    extension's own routes.

    A `data` feature (feature.toml class: guarded byte writes and no code of its own) has one more way. Its change is the same
    bytes whichever way they arrive. Once the feature has worked from one of its own routes on some camera (`proven`, from
    proven_features()), a camera run that works here on any route makes it `works` here too. A `code` feature never gets this:
    what its code does can depend on when and how it is put in place, so every camera has to show it on an own route."""
    mine = current_runs(doc, runs)
    seen = [r for r in mine if r["on"] == "camera" and r["result"] == "works"]
    works = [r for r in seen if r["route"] in routes]
    if works:
        return "works", works
    if seen and proof(doc, klass, proven or {}):
        return "works", seen
    if any(r["on"] == "camera" for r in mine):
        return "test", []                       # ran on a camera, but no "works" on one of these routes: never more than test
    if any(r["on"] == "emulator" and r["result"] == "passes" for r in mine):
        return "emulated", []
    return "test", []


def camera_runs(doc, runs):
    """{route: its camera runs of the current design, oldest first}: only the routes that have run, in ROUTE_ORDER."""
    cam = [r for r in current_runs(doc, runs) if r["on"] == "camera"]
    return {route: [r for r in cam if r["route"] == route] for route in ROUTE_ORDER if any(r["route"] == route for r in cam)}


def not_run(ran, routes):
    """'card and RAM: not run' for the extension's own routes without a camera run, or None when each has one."""
    names = [ROUTE_NAME[route] for route in ROUTE_ORDER if route in routes and route not in ran]
    return "%s: not run" % " and ".join(names) if names else None


def conditions(run):
    """', PAL, dial on MOVIE at the start' for the conditions a run record names; nothing for a record without any."""
    return "".join(", " + s for s in ([run["video"].upper()] if run.get("video") else []) +
                   (["dial on %s at the start" % run["start"].upper()] if run.get("start") else []))


def proved_text(where):
    """'works from the card on MODEL 1.00' for the first place a data feature was proven."""
    model, firmware, route = where[0]
    return "works %s on %s %s" % (ROUTE_SEEN[route], model, firmware)


def cell(doc, runs, routes, klass="code", proven=None):
    """One cell of the matrix: every camera result with the route it is for, then the extension's own routes that have not run
    (for a data feature that is `works` through another camera's proof: not run here, and where the proof is)."""
    st, _ = status(doc, runs, routes, klass, proven)
    design = doc["inputs"]["design"]
    ran = camera_runs(doc, runs)
    if not ran:
        return "%s (%s; not run on a camera)" % (st, design)
    by_proof = st == "works" and not any(r["result"] == "works" for route in routes for r in ran.get(route, []))
    parts = []
    for route, here in ran.items():
        works = [r for r in here if r["result"] == "works"]
        if works:
            n = "%d camera run%s" % (len(works), "s" if len(works) != 1 else "")
        else:
            n = "1 camera run" if len(here) == 1 else "latest of %d camera runs" % len(here)
        parts.append("%s %s (%s%s)" % (RESULT_SEEN["works" if works else here[-1]["result"]], ROUTE_SEEN[route],
                                       "" if parts else design + "; ", n))
    rest = not_run(ran, routes)
    if by_proof:
        rest = ("%s here; " % rest if rest else "") + proved_text(proof(doc, klass, proven or {}))
    return "; ".join(parts + ([rest] if rest else []))


def evidence(doc, runs, routes, model, firmware, klass="code", proven=None):
    """A target's evidence line: who ran it, on which camera and firmware, when, on which route, and what was seen. None when no
    camera run of the current design works. It comes from the latest run that works on one of the extension's own routes. When
    there is none, it comes from the latest run that works on another route, and then ends with where the extension's own routes
    stand, so the line cannot be read as a result for them. For a data feature that is `works` through another camera's proof,
    the line ends with where that proof is."""
    cam = [r for r in current_runs(doc, runs) if r["on"] == "camera" and r["result"] == "works"]
    own = [r for r in cam if r["route"] in routes]
    if not cam:
        return None
    r = (own or cam)[-1]
    line = "%s, %s %s, %s, %s%s: %s" % (r["who"], model, firmware, r["date"], ROUTE_SEEN[r["route"]], conditions(r), r["seen"])
    if own:
        return line
    ran = camera_runs(doc, runs)
    rest = ["%s: latest camera run %s" % (ROUTE_NAME[route], ran[route][-1]["result"]) for route in ROUTE_ORDER
            if route in routes and route in ran] + [s for s in [not_run(ran, routes)] if s]
    where = proof(doc, klass, proven or {})
    if where:
        rest = [s + " here" if s.endswith(": not run") else s for s in rest] + ["the same change " + proved_text(where)]
    return line + ("" if line.endswith(".") else ".") + "".join(" %s%s." % (s[0].upper(), s[1:]) for s in rest)


def feature_routes(feats):
    return {f: C.load_toml(C.ROOT / "features" / f / "feature.toml")["routes"] for f in feats}


def feature_classes(feats):
    return {f: C.load_toml(C.ROOT / "features" / f / "feature.toml")["class"] for f in feats}


def cmd_matrix(a):
    rep, rows = walk()
    if rep.problems:
        print("catalogue check has problems; run catalogue.py check", file=sys.stderr)
        return 1
    feats = C.features()
    routes = feature_routes(feats)
    classes = feature_classes(feats)
    proven = proven_features(rows, routes)
    names = {}
    for model, _, _, _ in rows:
        names[model] = C.load_toml(C.ROOT / "cameras" / model / "camera.toml")["name"]
    lines = ["<!-- Made by catalogue/tools/catalogue.py matrix from the catalogue's feature files and run records. Do not edit. -->", "",
             "| Camera | Model | Firmware | " + " | ".join(feats) + " |", "|---|---|---|" + "---|" * len(feats)]
    for model, firmware, docs, runs in rows:
        lines.append("| %s | %s | %s | %s |" % (names[model], model, firmware,
                                                 " | ".join(cell(docs[f], runs, routes[f], classes[f], proven) if f in docs else "-"
                                                            for f in feats)))
    lines += ["", "A camera result is for the route it names: over the USB kit, from the card or from RAM. A feature's extension says "
                  "`works` for a camera when a camera run works there on one of the extension's own routes. A change that is only "
                  "guarded byte writes (class `data`) is also `works` on a camera where it works on any route, once the feature "
                  "has worked from the card or from RAM on some camera: the cell says where. For a feature with code of its own, a "
                  "result on another route leaves it at `test`."]
    text = "\n".join(lines) + "\n"
    if a.out:
        C.write_text(a.out, text)
        print("wrote", a.out)
    else:
        sys.stdout.write(text)
    return 0


def cmd_extensions(a):
    rep, rows = walk()
    if rep.problems:
        print("catalogue check has problems; run catalogue.py check", file=sys.stderr)
        return 1
    out = Path(a.out)
    proven = proven_features(rows, feature_routes(C.features()))
    for name in C.features():
        # local change (FX3 Patch Kit): a feature no body has at present (third-party-battery, whose place on the FX3 tweaks-menu took) is no extension
        if not any(name in docs for _model, _firmware, docs, _runs in rows):
            print("%s: on no camera, not exported" % name)
            continue
        f = C.load_toml(C.ROOT / "features" / name / "feature.toml")
        ext = out / ("%s.%s" % (a.id_prefix, name))
        if ext.exists():
            shutil.rmtree(ext)
        targets = []
        for model, firmware, docs, runs in rows:
            if name not in docs:
                continue
            doc = docs[name]
            st, _ = status(doc, runs, f["routes"], f["class"], proven)
            file = "targets/%s_%s.json" % (model, firmware)
            entry = {"model": model, "firmware": firmware, "file": file, "status": st}
            seen = evidence(doc, runs, f["routes"], model, firmware, f["class"], proven)
            if seen:
                entry["evidence"] = seen
            targets.append(entry)
            C.write_text(ext / file, C.dumps(doc["target"]))
        manifest = {"format": "alext/1", "id": "%s.%s" % (a.id_prefix, name), "name": f["name"], "version": f["version"],
                    "category": f["category"], "summary": f["summary"],
                    "authors": [{"name": C.CREDIT["by"], "url": C.CREDIT["url"]}], "licence": C.CREDIT["licence"], "based_on": [],
                    "class": f["class"], "when": f["when"], "routes": f["routes"], "options": [], "targets": targets}
        C.write_text(ext / "extension.json", C.dumps(manifest))
        shutil.copyfile(C.ROOT / "features" / name / "README.md", ext / "README.md")
        shutil.copyfile(C.REPO / "LICENSE", ext / "LICENSE")
        print("%s: %d target(s): %s" % (ext, len(targets), ", ".join(
            "%d %s" % (n, st) for st in ("works", "emulated", "test") for n in [sum(t["status"] == st for t in targets)] if n)))
    return 0


# ---------------------------------------------------------------- slots (what the loader lends, for the app)

SLOTS_FORMAT = "alslots/1"


def slots_data(rep):
    """The loader core interfaces' slot sizes and the bodies that have a loader, from a clean walk's report: a body has one only
    with a build whose whole emulation passed on its files (emulated_builds; RULES.md section 5), as in the compiled file."""
    return {"format": SLOTS_FORMAT, "made_by": "catalogue/tools/catalogue.py slots", "credit": C.CREDIT,
            "cores": C.load_core_slots(),
            "bodies": [{"model": m, "firmware": f, "version_txt": v} for m, f, v in rep.loaders if emulated_builds(m, f)]}


def cmd_slots(a):
    rep, _ = walk()
    if rep.problems:
        print("catalogue check has problems; run catalogue.py check", file=sys.stderr)
        return 1
    text = json.dumps(slots_data(rep), ensure_ascii=False, separators=(",", ":")) + "\n"
    changed = C.write_text(a.out, text)
    print("%s %s (%d bytes)" % ("wrote" if changed else "unchanged:", a.out, len(text.encode("utf-8"))))
    return 0


# ---------------------------------------------------------------- sites (the app's site map)

SITES_FORMAT = "alsites/1"


def input_places(inputs, prefix=""):
    """{address: input name} for every recipe input that is an address ("0x..."), nested names joined with dots, list items
    numbered. The first name wins when two inputs share an address."""
    out = {}
    items = inputs.items() if isinstance(inputs, dict) else enumerate(inputs)
    for key, value in items:
        name = "%s[%d]" % (prefix, key) if isinstance(key, int) else (prefix + "." + key if prefix else key)
        if isinstance(value, (dict, list)):
            for addr, n in input_places(value, name).items():
                out.setdefault(addr, n)
        elif isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]+", value):
            out.setdefault(int(value, 16), name)
    return out


def file_sites(module):
    """A module's guards and writes in the camera's own files: what the map draws. Records in the coprocessor's RAM, the av-cam
    image or the loader's slots are not places in a file, so the map leaves them out."""
    return [o for o in module["ops"] if o["op"] in ("guard", "write") and o.get("file")]


def module_sites(module, places, named=False):
    """A module's ops for the map: each with its label and its offset from the module's first write (its anchor). `named`
    (a feature of several modules, such as an NTSC and a PAL one that guard the same places): each label starts with the
    module's name, so every place of the feature has a label of its own."""
    ops = file_sites(module)
    writes = [int(o["addr"], 16) for o in ops if o["op"] == "write"]
    anchor = writes[0] if writes else int(ops[0]["addr"], 16)
    counts = {"guard": 0, "write": 0}
    out = []
    for o in ops:
        addr = int(o["addr"], 16)
        counts[o["op"]] = counts.get(o["op"], 0) + 1
        if o["op"] == "guard" and addr == 0:
            label = "file header"
        elif addr in places:
            label = places[addr]
        else:
            label = "%s %d" % (o["op"], counts[o["op"]])
        if named:
            label = "%s · %s" % (module["name"], label)
        site = {"op": o["op"], "file": o["file"], "addr": o["addr"], "off": addr - anchor, "label": label}
        for k in ("bytes", "old", "new"):
            if k in o:
                site[k] = o[k]
        out.append(site)
    return {"name": module["name"], "anchor": "0x%x" % anchor, "ops": out}


def badge(doc, runs, routes, klass="code", proven=None):
    """The map's one-word answer to "has it been confirmed on this camera?": the status itself (status()), so the map, the
    matrix and the exported extension never give two words for the same runs. The result text beside it says which route."""
    return status(doc, runs, routes, klass, proven)[0]


def sites_data(rows):
    feats = C.features()
    routes = feature_routes(feats)
    classes = feature_classes(feats)
    proven = proven_features(rows, routes)
    features = []
    for name in feats:
        f = C.load_toml(C.ROOT / "features" / name / "feature.toml")
        features.append({"id": name, "name": f["name"], "summary": f["summary"], "routes": f["routes"]})
    cameras = []
    for model, firmware, docs, runs in rows:
        cam = C.load_toml(C.ROOT / "cameras" / model / "camera.toml")
        fw = C.load_toml(C.ROOT / "cameras" / model / firmware / "firmware.toml")
        entry = {"model": model, "name": cam["name"], "family": cam["family"], "firmware": firmware,
                 "files": {n: fw["files"][n]["size"] for n in sorted(fw["files"])}, "features": {}}
        for name in feats:
            if name not in docs:
                continue
            doc = docs[name]
            # A records feature's inputs are its records: their addresses are no input's name, so they give no labels.
            places = input_places({k: v for k, v in doc["inputs"].items() if k not in ("modules", "allocs")})
            drawn = [m for m in doc["target"]["modules"] if file_sites(m)]
            entry["features"][name] = {
                "design": doc["inputs"]["design"],
                "file": file_id(model, firmware, name),
                "badge": badge(doc, runs, routes[name], classes[name], proven),
                "extension_status": status(doc, runs, routes[name], classes[name], proven)[0],
                "result": cell(doc, runs, routes[name], classes[name], proven),
                "runs": [{k: r[k] for k in ("date", "on", "route", "result", "seen")} for r in current_runs(doc, runs)],
                "modules": [module_sites(m, places, named=len(drawn) > 1) for m in drawn],
            }
        cameras.append(entry)
    data = {"format": SITES_FORMAT, "made_by": "catalogue/tools/catalogue.py sites", "credit": C.CREDIT,
            "features": features, "cameras": cameras}
    data["content"] = content_id(data)
    return data


def file_id(model, firmware, feature):
    """A camera's feature file, named by the first 16 hex digits of its SHA-256: a report carries it, so the owner can tell
    whether the tester's app held this very file."""
    return hashlib.sha256((C.ROOT / "cameras" / model / firmware / (feature + ".json")).read_bytes()).hexdigest()[:16]


def content_id(data):
    """The map's content, named by the first 16 hex digits of the SHA-256 of its compact JSON (without this name). Two
    apps built from the same catalogue carry the same one; a report carries it."""
    body = {k: v for k, v in data.items() if k != "content"}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]


def cmd_sites(a):
    rep, rows = walk()
    if rep.problems:
        print("catalogue check has problems; run catalogue.py check", file=sys.stderr)
        return 1
    text = json.dumps(sites_data(rows), ensure_ascii=False, separators=(",", ":")) + "\n"
    changed = C.write_text(a.out, text)
    print("%s %s (%d bytes)" % ("wrote" if changed else "unchanged:", a.out, len(text.encode("utf-8"))))
    return 0


# ---------------------------------------------------------------- the catalogue file the app ships (alcatalogue/1)

CATALOGUE_FORMAT = "alcatalogue/1"
RUN_VIEW = ["date", "on", "who", "route", "result", "seen", "ref"]                 # a run in the app: these, then its conditions


def emulated_builds(model, firmware):
    """The loader builds whose whole emulation passed on this body's exact files: loader/bodies/MODEL/FW/expected_*.json (the
    folder `earlier` holds lists of builds that are no longer offered). RULES.md section 5: no list, no loader for the body."""
    out = []
    for p in sorted((C.REPO / "loader" / "bodies" / model / firmware).glob("expected_*.json")):
        d = C.load_json(p)
        out.append({"version": d["version"], "build_id": d["build_id"]})
    return out


def installs_on_any_camera(version):
    """Loader 1.9 on: the installed route holds no camera's fact (the install library writes them from the camera), so a
    build of it that passed the whole emulation on a body can be installed there, as RULES.md section 5 says."""
    return tuple(int(x) for x in version.split(".")) >= (1, 9)


def platform_view(vd, model, firmware):
    """What the app needs of a body's platform.json: whether its loader can be installed (a build of 1.9 or later passed the
    emulation on the body, its installed route included; before 1.9, the camera application's process id and the card
    driver's markers had to be known) or has the RAM-only route only, the recipe build that made it, the loader
    builds that passed the emulation on this body (only a body with one has the loader in the catalogue file), and its
    coprocessor windows (null when its coprocessor facts are not read: that loader touches no coprocessor memory), which
    the app's card builder holds a card to as `card` does."""
    doc = C.load_json(vd / C.PLATFORM)
    inp = doc["inputs"]
    cp = inp["coprocessor"]
    builds = emulated_builds(model, firmware)
    installable = any(installs_on_any_camera(b["version"]) for b in builds) \
        or (inp["app"].get("pid") is not None and bool(inp["card_driver_markers"].get("paths")))
    return {"installable": installable, "recipe": doc["recipe"]["build"], "builds": builds,
            "coprocessor": None if cp is None else {"windows": [{"lo": w["lo"], "hi": w["hi"]} for w in cp.get("windows", [])]}}


def catalogue_data(rep, rows):
    """The whole checked catalogue as the app reads it: the families, the features, and for every camera and firmware its
    facts (version.txt, the DeviceInfo.xml the camera gives at the start of every service session, whether it has a loader),
    and each feature's design, status, evidence, runs and records (the target, as the extension's target file holds it). The
    status, result and evidence are the matrix's and the extensions' own (status(), cell(), evidence()). `content` names
    the rest, as the site map's does."""
    feats = C.features()
    routes = feature_routes(feats)
    classes = feature_classes(feats)
    proven = proven_features(rows, routes)
    families = []
    for p in sorted((C.ROOT / "families").glob("*.toml")):
        f = C.load_toml(p)
        families.append({k: f[k] for k in ("id", "name", "cpu", "note") if k in f})
    features = []
    for name in feats:
        f = C.load_toml(C.ROOT / "features" / name / "feature.toml")
        recipe = C.load_recipe(name).RECIPE
        features.append({"id": name, "name": f["name"], "version": f["version"], "category": f["category"],
                         "summary": f["summary"], **({"use": f["use"]} if f.get("use") else {}),
                         "class": f["class"], "when": f["when"], "routes": f["routes"],
                         "recipe": {"version": recipe["version"], "build": recipe["build"]}})
    loaders = {(m, f) for m, f, _ in rep.loaders if emulated_builds(m, f)}     # a sound platform.json AND an emulated build
    read = {(m, f): (docs, runs) for m, f, docs, runs in rows}
    cameras = []
    for model, cam in camera_tomls():
        entry_cam = {"model": model, "id": cam["id"], "name": cam["name"], "full_name": cam["full_name"], "family": cam["family"],
                     "line": cam["line"], "kit": cam.get("kit"), "firmware": []}
        cameras.append(entry_cam)
        for firmware in cam["firmware"]:
            if (model, firmware) not in read:
                # Listed by name only: its facts are not read yet, so nothing can be applied there.
                entry_cam["firmware"].append({"firmware": firmware, "version_txt": None, "deviceinfo": None, "loader": None, "features": {}})
                continue
            docs, runs = read[(model, firmware)]
            entry_cam["firmware"].append(firmware_entry(model, firmware, docs, runs, feats, routes, classes, proven, loaders))
    data = {"format": CATALOGUE_FORMAT, "made_by": "catalogue/tools/catalogue.py compile", "credit": C.CREDIT,
            "families": families, "features": features, "cameras": cameras, "cores": C.load_core_slots()}
    data["content"] = content_id(data)
    return data


def camera_tomls():
    """[(model, camera.toml)] of every camera, in the order camera.toml gives."""
    cams = [(p.parent.name, C.load_toml(p)) for p in (C.ROOT / "cameras").glob("*/camera.toml")]
    return sorted(cams, key=lambda mc: mc[1]["order"])


def bodies_data(content):
    """The app's list of cameras (albodies/1): what it shows of every body, and the Plans tab."""
    bodies = []
    for model, cam in camera_tomls():
        b = {"model": model, "id": cam["id"], "name": cam["name"], "full_name": cam["full_name"], "family": cam["family"],
             "line": cam["line"], "firmware": cam["firmware"], "kit": cam.get("kit"), "kit_version": cam.get("kit_version"),
             "stage": cam["stage"], "menus": cam["menus"], "plans": cam.get("plans", {})}
        b["read"] = [f for f in cam["firmware"] if (C.ROOT / "cameras" / model / f / "firmware.toml").is_file()]
        names = sorted({n for f in b["read"] for n in C.load_toml(C.ROOT / "cameras" / model / f / "firmware.toml").get("names", [])})
        if names:
            b["names"] = names                                  # every name a read firmware's own files give this body
        bodies.append(b)
    return {"format": BODIES_FORMAT, "made_by": "catalogue/tools/catalogue.py bodies", "credit": C.CREDIT, "catalogue": content,
            "plans": [{"id": i, "label": label} for i, label in plan_columns()], "bodies": bodies}


def cmd_bodies(a):
    rep, rows = walk()
    if rep.problems:
        print("catalogue check has problems; run catalogue.py check", file=sys.stderr)
        return 1
    data = bodies_data(catalogue_data(rep, rows)["content"])
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    changed = C.write_text(a.out, text)
    print("%s %s (%s, %d cameras, %d bytes)" % ("wrote" if changed else "unchanged:", a.out, BODIES_FORMAT, len(data["bodies"]),
                                               len(text.encode("utf-8"))))
    return 0


def firmware_entry(model, firmware, docs, runs, feats, routes, classes, proven, loaders):
    """One read camera and firmware as the catalogue file gives it: its facts, its loader, and each feature."""
    vd = C.ROOT / "cameras" / model / firmware
    fw = C.load_toml(vd / "firmware.toml")
    info = fw["files"].get("DeviceInfo.xml")
    entry = {"firmware": firmware, "version_txt": fw["version_txt"], **({"names": fw["names"]} if fw.get("names") else {}),
             "deviceinfo": {"size": info["size"], "sha256": info["sha256"]} if info else None,
             "loader": platform_view(vd, model, firmware) if (model, firmware) in loaders else None, "features": {}}
    for name in feats:
        if name not in docs:
            continue
        doc = docs[name]
        entry["features"][name] = {
            "design": doc["inputs"]["design"],
            "file": file_id(model, firmware, name),
            "status": status(doc, runs, routes[name], classes[name], proven)[0],
            "result": cell(doc, runs, routes[name], classes[name], proven),
            "evidence": evidence(doc, runs, routes[name], model, firmware, classes[name], proven),
            "runs": [{k: r[k] for k in RUN_VIEW + RUN_OPTIONAL if k in r} for r in current_runs(doc, runs)],
            "target": doc["target"],
        }
    return entry


def cmd_compile(a):
    rep, rows = walk()
    if rep.problems:
        print("catalogue check has problems; run catalogue.py check", file=sys.stderr)
        return 1
    data = catalogue_data(rep, rows)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    changed = C.write_text(a.out, text)
    body = text.encode("utf-8")
    print("%s %s (%s, %d bytes, content %s, SHA-256 %s; not signed: `node tools/alext/alext.mjs catalogue-sign` signs it)" % (
        "wrote" if changed else "unchanged:", a.out, CATALOGUE_FORMAT, len(body), data["content"], hashlib.sha256(body).hexdigest()))
    return 0


# ---------------------------------------------------------------- a card's source

def slot_room(core_api):
    """The slot sizes a card asking for `core_api` may use: the least that core and every newer one lends."""
    rows = C.load_core_slots()
    lends = []
    for k, row in enumerate(rows):
        upto = rows[k + 1]["core_api"] if k + 1 < len(rows) else 1 << 30
        if upto > core_api:
            lends.append(row)
    return {"code": min(r["code"] for r in lends), "data": min(r["data"] for r in lends)}


def card_source(model, firmware, features, sequence=1, made_utc=0, bundle_id=None, try_out=False, walked=None):
    """The bundle source (alb.py build's input) of a card holding `features`, in that order, for one camera and firmware.
    `walked`: walk()'s answer, when the caller has it already."""
    rep, rows = walked or walk()
    if rep.problems:
        raise Refused("catalogue check has problems; run catalogue.py check first")
    found = [docs for m, f, docs, _ in rows if (m, f) == (model, firmware)]
    if not found:
        raise Refused("the catalogue has no %s %s" % (model, firmware))
    docs = found[0]
    vd = C.version_dir("%s/%s" % (model, firmware))
    fw = C.load_toml(vd / "firmware.toml")
    windows, cp_known = [], True
    if (vd / C.PLATFORM).is_file():
        cp = C.load_json(vd / C.PLATFORM)["inputs"]["coprocessor"]
        cp_known = cp is not None                 # null: not read for this body; its loader reads and writes nothing there
        windows = [(int(w["lo"], 16), int(w["hi"], 16)) for w in (cp or {}).get("windows", [])]
    if len(set(features)) != len(features):
        raise Refused("a feature is named twice")
    cursor = {"code": 0, "data": 0}
    modules, core, choices = [], 1, {}
    for name in features:
        if name not in docs:
            raise Refused("the catalogue has no %s for %s %s" % (name, model, firmware))
        ftoml = C.load_toml(C.ROOT / "features" / name / "feature.toml")
        target = docs[name]["target"]
        core = max(core, target.get("core_api_min", 1))
        base = {}
        for a in target.get("allocs", []):
            start = (cursor[a["slot"]] + a["align"] - 1) // a["align"] * a["align"]
            base[a["name"]] = (a["slot"], start)
            cursor[a["slot"]] = start + a["bytes"]

        def place(o):
            if "alloc" not in o:
                return dict(o)
            slot, start = base[o["alloc"]]
            r = {k: v for k, v in o.items() if k != "alloc"}
            r = {**{"op": r["op"], "space": r["space"], "file": "." + slot}, **{k: v for k, v in r.items() if k not in ("op", "space")}}
            if "addr" in r:
                r["addr"] = hex(int(r["addr"], 16) + start)
            return r

        def value(v):
            if "alloc" not in v:
                return dict(v)
            slot, start = base[v["alloc"]]
            return {"file": "." + slot, "off": hex(int(v["off"], 0) + start)}

        for m in target["modules"]:
            ops = []
            for o in m["ops"]:
                r = place(o)
                if o["op"] == "when" and isinstance(o.get("choice"), str):
                    r["choice"] = choices.setdefault((name, o["choice"]), len(choices) + 1)
                if o["op"] == "ptr":
                    r["old"], r["new"] = value(o["old"]), value(o["new"])
                if o["space"] in ("cp", "avcam") and not cp_known:
                    raise Refused("%s: a record in the %s space, but %s %s's coprocessor facts are not read (platform.json): its loader touches no "
                                  "coprocessor memory" % (name, o["space"], model, firmware))
                if o["space"] == "cp" and o["op"] == "write":
                    a, n = int(o["addr"], 16), len(o["new"]) // 2
                    if not any(lo <= a and a + n <= hi for lo, hi in windows):
                        raise Refused("%s: a coprocessor write at %#x is in none of %s %s's coprocessor windows" % (name, a, model, firmware))
                ops.append(r)
            modules.append({"name": m["name"].replace("_", "-"), "class": ftoml["class"], "kind": m.get("kind", "patchset"),
                            "when": list(ftoml["when"]), "ops": ops})
    core = max(core, 2 if choices else 1, 3 if try_out else 1)
    room = slot_room(core)
    for slot in ("code", "data"):
        if cursor[slot] > room[slot]:
            raise Refused("the features' blocks need %d bytes of the %s slot; a card for core API %d may use %d" % (cursor[slot], slot, core, room[slot]))
    src = {"sequence": sequence, "made_utc": made_utc}
    if bundle_id:
        src["bundle_id"] = bundle_id
    if try_out:
        src["try"] = True
    src["targets"] = [{"model": model, "firmware": fw["version_txt"], "core_api_min": core, "modules": modules}]
    return src, cursor


def cmd_card(a):
    model, firmware = a.camera.split("/", 1)
    src, used = card_source(model, firmware, [f for f in a.features.split(",") if f], a.sequence, a.made_utc, a.bundle_id, a.try_out)
    C.write_text(a.out, C.dumps(src))
    t = src["targets"][0]
    print("%s: %d module(s) for %s %s (core API %d); slots used: code %d, data %d bytes" % (
        a.out, len(t["modules"]), model, firmware, t["core_api_min"], used["code"], used["data"]))
    return 0


CARD_VECTORS = "alcardvectors/1"
VECTOR_SEQUENCE, VECTOR_MADE = 7, 1765843200                         # any numbers: the cases fix them so both builders get them


def card_vectors(rep, rows):
    """`card`'s answers on cases the app's own card builder (apps/desktop/src-tauri/src/card.rs) must give the same: for every
    body and firmware with a loader, each of its features alone (an ordinary card and a try-out), and all of them together in
    the catalogue's order as a try-out; each case is the source `card` makes, or its refusal's words."""
    cat = catalogue_data(rep, rows)
    feats = [f["id"] for f in cat["features"]]
    cases = []
    walked = (rep, rows)
    for cam in cat["cameras"]:
        for fw in cam["firmware"]:
            if not fw["loader"]:
                continue
            have = [f for f in feats if f in fw["features"]]
            wanted = [([f], False) for f in have] + [([f], True) for f in have] + ([(have, True)] if len(have) > 1 else [])
            for names, try_out in wanted:
                case = {"model": cam["model"], "firmware": fw["firmware"], "features": names, "try": try_out}
                try:
                    case["source"] = card_source(cam["model"], fw["firmware"], names, VECTOR_SEQUENCE, VECTOR_MADE, None, try_out, walked)[0]
                except Refused as e:
                    case["refused"] = str(e)
                cases.append(case)
    return {"format": CARD_VECTORS, "content": cat["content"], "sequence": VECTOR_SEQUENCE, "made_utc": VECTOR_MADE, "cases": cases}


def cmd_card_vectors(a):
    rep, rows = walk()
    if rep.problems:
        raise Refused("catalogue check has problems; run catalogue.py check first")
    doc = card_vectors(rep, rows)
    C.write_text(a.out, json.dumps(doc, separators=(",", ":"), sort_keys=True) + "\n")
    print("wrote %s (%s, %d case(s), %d refused; catalogue content %s)" % (
        a.out, CARD_VECTORS, len(doc["cases"]), sum("refused" in c for c in doc["cases"]), doc["content"]))
    return 0


# ---------------------------------------------------------------- reports from the app

REPORT_FORMAT = "alreport/2"
REPORT_SPEC = "d948e4ab5789661ea7611cb919610fb5"                              # the id of alreport/2's own make-up: every such block carries it
REPORT_FORMATS = ("alreport/1", REPORT_FORMAT)                       # /1: apps up to 0.1.9, no items, no conditions
ITEM_OUTCOMES = {"applied", "skipped", "refused", "failed", "not-run"}
REPORT_BLOCK = re.compile(r"(`{3,})alreport[ \t]*\r?\n(.*?)\r?\n\1", re.S)
ISSUE_SECTION = re.compile(r"^###[ \t]+(.+?)[ \t]*$", re.M)
RESULT_WORDS = {"works": "works", "partly works": "partly", "doesn't work": "fails", "does not work": "fails"}
ISSUE_NO = re.compile(r"/issues/(\d+)(?:[/#?]|$)")
SAVED_SEEN = re.compile(r"^What I saw:[ \t]*\r?\n(.*?)(?:\r?\n[ \t]*\r?\n|\Z)", re.M | re.S)   # a report saved or copied from the app
LOADER_BUILD = re.compile(r"^[0-9a-f]{32}$")
REPORT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")      # a module's or a design's name, as the app writes it
REPORT_ENDED = {"finished", "failed", "stopped", "lost", "unfinished"}
OUTCOME_SEEN = {"applied": "put in place", "skipped": "skipped (for another state of the camera)", "refused": "refused",
                "failed": "failed", "not-run": "not reached"}
CLEAN = [
    (re.compile(r"<([A-Za-z_:-]*serial[A-Za-z_:-]*)>(?!\[serial removed\]<)[^<]*</\1>", re.I),
     lambda m: "<%s>[serial removed]</%s>" % (m[1], m[1])),
    (re.compile(r"\b(iSerial\s+\d+\s+)(?!\[serial removed\])(\S+)"), lambda m: m[1] + "[serial removed]"),
    (re.compile(r"\b((?:i?serial|serial[ _-]?(?:number|no)|s/n)\s*[:=]\s*)(?!\[serial removed\])(\"[^\"]*\"|'[^']*'|[^\s,;]+)", re.I),
     lambda m: m[1] + "[serial removed]"),
    (re.compile(r"\b(USB\\VID_[0-9A-Fa-f]{4}&PID_[0-9A-Fa-f]{4}\\)(?!\[serial removed\])([^\\\s\"']+)"),
     lambda m: m[1] + "[serial removed]"),
    (re.compile(r"\b[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}\b"), lambda m: "[MAC removed]"),
    (re.compile(r"\b([A-Za-z]:[\\/]+(?:Users|Documents and Settings)[\\/]+)(?!\[you\])([^\\/\s\"'<>|:*?]+)", re.I), lambda m: m[1] + "[you]"),
    (re.compile(r"(^|[\s\"'=(])(/(?:home|Users)/)(?!\[you\])([^/\s\"']+)"), lambda m: m[1] + m[2] + "[you]"),
    (re.compile(r"\b[0-9A-Fa-f]{2}(?:[ :]?[0-9A-Fa-f]{2}){63,}\b"), lambda m: "[long hex removed]"),
    (re.compile(r"(?:\\x[0-9A-Fa-f]{2}){32,}"), lambda m: "[long hex removed]"),
]


def clean_text(text):
    """The app's cleaning (apps/desktop/src/lib/report.ts), for what a person wrote: no serials, MACs, user folders, long hex.
    Both read the same samples (catalogue/tests/reports/cleaning.json), so the two can't drift apart."""
    for rx, to in CLEAN:
        text = rx.sub(to, text)
    return text


def report_block(text):
    """The report's alreport block (alreport/2 or alreport/1), or Refused."""
    m = REPORT_BLOCK.search(text)
    if not m:
        raise Refused("no alreport block: paste the report the app made (it starts ```alreport)")
    try:
        block = json.loads(m.group(2))
    except ValueError as e:
        raise Refused("the alreport block is not JSON: %s" % e)
    if not isinstance(block, dict) or block.get("format") not in REPORT_FORMATS:
        raise Refused("the block is not %s" % " or ".join(REPORT_FORMATS))
    if block["format"] == REPORT_FORMAT and block.get("spec") != REPORT_SPEC:
        raise Refused("the block says %s but does not carry that format's id (spec): it was not made by the app" % REPORT_FORMAT)
    return block


def report_items(block):
    """What the report says was used, one dict per item. alreport/2 names each item's design, the camera file it came from
    and what the camera did with it; alreport/1 names features only."""
    if block["format"] == "alreport/1":
        return [{"feature": f} for f in block.get("features") or [] if isinstance(f, str)]
    items = block.get("items")
    if not isinstance(items, list) or not all(isinstance(i, dict) and isinstance(i.get("feature"), str) for i in items):
        raise Refused("the block's items must be a list of objects, each with a feature")
    for i in items:
        if i.get("outcome") not in ITEM_OUTCOMES:
            raise Refused("item %s: outcome must be one of %s" % (i["feature"], ", ".join(sorted(ITEM_OUTCOMES))))
    return items


def short(text, most=200):
    """What a person or a camera wrote, cleaned, on one line, at most `most` characters."""
    text = " ".join(clean_text(str(text)).split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def issue_sections(text):
    """A GitHub issue form's answers: {heading in lower case: text}. Empty for a report that is not an issue."""
    parts = ISSUE_SECTION.split(text)
    out = {}
    for n in range(1, len(parts) - 1, 2):
        value = parts[n + 1].strip()
        out[parts[n].strip().lower()] = "" if value == "_No response_" else value
    return out


def loader_try(block, route=None):
    """Whether a report is the start-up loader's RAM-only try. The owner's rule (2026-12-17): such a report counts for the
    loader on that body only, never as a run of the features on its card. What it shows is that the loader put the card's
    modules in place and the camera stayed up; not what each feature does on the camera."""
    loader = block.get("loader") if isinstance(block.get("loader"), dict) else {}
    return (route or block.get("route")) == "ram" or loader.get("state") == "ram"


def report_words(text, block, ref, who, date, result, seen):
    """What a test report says of its run as a whole, with the maintainer's options first: (result, seen, ref, who, date)."""
    asked = issue_sections(text)
    if result is None:
        said = asked.get("result", "").strip().lower()
        result = RESULT_WORDS.get(said) if said else block.get("result")
        if said and result is None:
            raise Refused("the issue's Result is %r; give --result works, partly or fails" % said)
    if result not in RESULTS["camera"]:
        raise Refused("result must be one of %s (give --result)" % sorted(RESULTS["camera"]))
    if seen is None:
        saved = SAVED_SEEN.search(text)
        seen = asked.get("what you saw") or (saved.group(1) if saved and saved.group(1).strip() != "(nothing written)" else "")
    seen = clean_text(seen.strip())
    seen = " ".join(seen.split())
    if not seen:
        raise Refused("no What you saw in the report: give --seen with what the tester saw")
    if not ref:
        raise Refused("give --ref with the issue's link (or where the report came from)")
    if not who:
        m = ISSUE_NO.search(ref)
        if not m:
            raise Refused("give --who (the ref is not an issue link, so the tester can't be named from it)")
        who = "tester (issue %s)" % m.group(1)
    told = block.get("date") if block["format"] != "alreport/1" else None
    date = date or (told if isinstance(told, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", told) else None) \
        or datetime.date.today().isoformat()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise Refused("--date must be YYYY-MM-DD")
    return result, seen, ref, who, date


def draft_runs(text, ref=None, who=None, date=None, route=None, result=None, seen=None):
    """Draft run records from a report's text: ([(path, record)], [notes]). Writes nothing; Refused when it can't be one.
    A report of the loader's RAM-only try makes none (loader_try): draft_loader_run reads it."""
    block = report_block(text)
    if block.get("demo") is not False:
        raise Refused("this report is from a demo run: nothing was sent to a camera, so it is not a run")
    if block.get("kind") != "test":
        raise Refused("this report is a %s, not a test result" % block.get("kind"))
    if loader_try(block, route):
        raise Refused("this report is the start-up loader's RAM-only try: it counts for the loader on that body only, never as "
                      "a run of the features on its card (import-report writes the loader's result instead)")
    result, seen, ref, who, date = report_words(text, block, ref, who, date, result, seen)
    route = route or block.get("route")
    if route not in ROUTES["camera"]:
        raise Refused("route must be one of %s (give --route)" % sorted(ROUTES["camera"] - {"ram"}))
    v2 = block["format"] != "alreport/1"
    model, firmware = block.get("model"), block.get("firmware")
    rep, rows = walk()
    if rep.problems:
        raise Refused("catalogue check has problems; run catalogue.py check first")
    found = [(m_, f_, docs, runs) for m_, f_, docs, runs in rows if (m_, f_) == (model, firmware)]
    if not found:
        raise Refused("the catalogue has no %s %s" % (model, firmware))
    _, _, docs, _ = found[0]
    items = report_items(block)
    notes = ["%s is not in the catalogue for %s %s yet: skipped" % (i["feature"], model, firmware) for i in items
             if i["feature"] not in docs]
    mine = [i for i in items if i["feature"] in docs]
    if not mine:
        raise Refused("none of the report's features (%s) is in the catalogue for %s %s" % (
            ", ".join(i["feature"] for i in items) or "none", model, firmware))
    # The conditions the report names, for every record it makes (alreport/2 only; an unknown value is left out, not guessed).
    more = {}
    if v2:
        loader = block.get("loader") if isinstance(block.get("loader"), dict) else {}
        for key, value, good in (("video", block.get("video"), lambda v: v in RUN_VIDEO),
                                 ("start", block.get("start"), lambda v: v in RUN_START),
                                 ("app", block.get("app"), lambda v: isinstance(v, str) and bool(RUN_VERSION.match(v))),
                                 ("loader", loader.get("version"), lambda v: isinstance(v, str) and bool(RUN_VERSION.match(v)))):
            if value is not None and good(value):
                more[key] = value
        if isinstance(block.get("identity"), str) and block["identity"] != "read":
            notes.append("the model and firmware were %s in the app, not read from the camera: check them against the report" % short(block["identity"], 20))
        theirs = block.get("catalogue")
        if isinstance(theirs, str) and theirs and theirs != sites_data(rows)["content"]:
            notes.append("the report was made with another catalogue (%s; this one is %s): check each item's design" % (
                short(theirs, 32), sites_data(rows)["content"]))
        if isinstance(block.get("probe"), dict) and block["probe"]:
            notes.append("the report holds facts about this body for platform.json (written nowhere by this tool): " + "; ".join(
                "%s = %s" % (short(k, 40), short(json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v, 160))
                for k, v in sorted(block["probe"].items())))
    runs_dir = C.version_dir("%s/%s" % (model, firmware)) / "runs"
    out = []
    for item in mine:
        feature = item["feature"]
        current = docs[feature]["inputs"]["design"]
        design, outcome = current, None
        if v2:
            outcome = item["outcome"]
            if outcome in ("skipped", "not-run"):
                notes.append("%s was not put in place (%s): no record" % (feature, outcome))
                continue
            if isinstance(item.get("design"), str) and item["design"]:
                design = short(item["design"], 64)
                if design != current:
                    notes.append("%s: the report is for design %s; the catalogue has %s. The draft keeps %s, which does not count "
                                 "for the status" % (feature, design, current, design))
                elif isinstance(item.get("file"), str) and item["file"] and item["file"] != file_id(model, firmware, feature):
                    notes.append("%s: the same design name, but the tester's app held another camera file (%s; this one is %s): "
                                 "check before committing" % (feature, short(item["file"], 32), file_id(model, firmware, feature)))
            else:
                notes.append("%s: the report names no design; the catalogue's %s is taken: check it" % (feature, current))
        name = "%s_%s_camera.json" % (date, feature)
        n = 2
        while (runs_dir / name).exists() or any(p.name == name for p, _ in out):
            name = "%s_%s_camera_%d.json" % (date, feature, n)
            n += 1
        record = {"format": dict(C.FORMAT), "credit": dict(C.CREDIT), "feature": feature, "design": design, "date": date,
                  "on": "camera", "who": who, "route": route, "result": result, "seen": seen, "ref": ref}
        if outcome in ("refused", "failed"):
            # The camera's own word: it was not put in place, whatever the person wrote about the run as a whole.
            why = short(item["reason"]) if isinstance(item.get("reason"), str) and item["reason"].strip() else ""
            record["result"] = "fails"
            record["seen"] = "Not put in place: %s%s." % (outcome, " (%s)" % why.rstrip(".") if why else "")
            notes.append("%s was %s by the camera: its draft says fails, not what the tester chose (%s)" % (feature, outcome, result))
        for key in RUN_OPTIONAL:
            if key == "applied" and outcome is not None:
                record[key] = outcome == "applied"
            elif key in more:
                record[key] = more[key]
        out.append((runs_dir / name, record))
    if not out:
        raise Refused("nothing in the report was put in place on %s %s, so there is no run to record" % (model, firmware))
    return out, notes


def draft_loader_run(text, ref=None, who=None, date=None, result=None, seen=None):
    """The loader's result for one body from a report of its RAM-only try: (path, text, run, [notes]). The text goes beside
    that body's emulation results (loader/bodies/MODEL/FW/RESULT_camera_<version>_<first 8 of the build>_<date>.txt) and
    is never edited afterwards; no feature's run record comes from it (loader_try). Writes nothing; Refused when it can't be
    one. Everything in it from the report is cleaned and on one line."""
    block = report_block(text)
    if block.get("demo") is not False:
        raise Refused("this report is from a demo run: nothing was sent to a camera, so it is not a run")
    if block.get("kind") != "test":
        raise Refused("this report is a %s, not a test result" % block.get("kind"))
    if not loader_try(block):
        raise Refused("this report is not the start-up loader's RAM-only try")
    if block["format"] == "alreport/1":
        raise Refused("an alreport/1 report names no loader build, so it can't be held to the body's emulated builds")
    result, seen, ref, who, date = report_words(text, block, ref, who, date, result, seen)
    model, firmware = block.get("model"), block.get("firmware")
    rep, rows = walk()
    if rep.problems:
        raise Refused("catalogue check has problems; run catalogue.py check first")
    found = [(m_, f_, docs) for m_, f_, docs, _ in rows if (m_, f_) == (model, firmware)]
    if not found:
        raise Refused("the catalogue has no %s %s" % (model, firmware))
    docs = found[0][2]
    loader = block.get("loader") if isinstance(block.get("loader"), dict) else {}
    version, build = loader.get("version"), loader.get("build")
    if not (isinstance(version, str) and RUN_VERSION.match(version) and isinstance(build, str) and LOADER_BUILD.match(build)):
        raise Refused("the report names no loader version and build, so it can't be held to the body's emulated builds")
    if loader.get("state") not in ("ram", None):
        raise Refused("the report's route is RAM but its loader was %s" % short(loader.get("state"), 20))
    if {"version": version, "build_id": build} not in emulated_builds(model, firmware):
        raise Refused("loader %s (build %s) is not a build whose emulation passed on %s %s (loader/bodies/%s/%s): it is not one "
                      "the app offers there" % (version, build[:8], model, firmware, model, firmware))
    items = report_items(block)
    if not items:
        raise Refused("the report names no item: the try put nothing in place")
    notes, ran, count = [], [], {}
    for i in items:
        outcome = i["outcome"]
        count[outcome] = count.get(outcome, 0) + 1
        names = ", ".join(n for n in (i.get("module"), i.get("design")) if isinstance(n, str) and REPORT_NAME.match(n))
        why = short(i["reason"], 160).rstrip(".") if isinstance(i.get("reason"), str) and i["reason"].strip() else ""
        ran.append("RAN   %s%s: %s%s" % (short(i["feature"], 40), " (%s)" % names if names else "", OUTCOME_SEEN[outcome],
                                         " (%s)" % why if why and outcome in ("refused", "failed") else ""))
        if i["feature"] not in docs:
            notes.append("%s is not in the catalogue for %s %s" % (short(i["feature"], 40), model, firmware))
        if outcome in ("refused", "failed"):
            notes.append("%s was %s by the camera: look at that feature's file for this body (a RAM-only try makes no record "
                         "for it)" % (short(i["feature"], 40), outcome))
    if result != "works":
        notes.append("the tester says the try %s: read the issue's log before deciding anything about the loader on this body"
                     % RESULT_SEEN[result])
    identity = block.get("identity")
    if isinstance(identity, str) and identity != "read":
        notes.append("the model and firmware were %s in the app, not read from the camera: check them against the report"
                     % short(identity, 20))
    if isinstance(block.get("probe"), dict) and block["probe"]:
        notes.append("the report holds facts about this body for platform.json (written nowhere by this tool): " + "; ".join(
            "%s = %s" % (short(k, 40), short(json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v, 160))
            for k, v in sorted(block["probe"].items())))
    cell = C.load_toml(C.ROOT / "cameras" / model / "camera.toml").get("plans", {}).get("loader")
    if result == "works" and cell != "works":
        notes.append("the Plans tab says %s for the loader on %s: a maintainer moves that cell by hand" % (cell or "nothing", model))
    video = block.get("video") if block.get("video") in RUN_VIDEO else None
    start = block.get("start") if block.get("start") in RUN_START else None
    app = block.get("app") if isinstance(block.get("app"), str) and RUN_VERSION.match(block["app"]) else None
    ended = block.get("ended") if block.get("ended") in REPORT_ENDED else None
    tally = ", ".join("%d %s" % (count[k], k) for k in sorted(ITEM_OUTCOMES) if k in count)
    lines = ["camera run, %s, %s %s, %s: the start-up loader's RAM-only try, from the app's report (%s)" % (
                 date, model, firmware, short(who, 80), short(ref, 200)),
             "NOTE  build alboot %s %s; app %s; the model and firmware %s" % (
                 version, build, app or "not said",
                 "read from the camera" if identity == "read" else "picked in the app" if identity == "picked" else "not said"),
             "NOTE  video %s; the dial on %s at the start; the run %s" % (
                 video.upper() if video else "not said", start or "a mode not said", ended or "ended as not said")]
    lines += ran
    lines += ["SEEN  " + seen,
              "RESULT %s on the tester's word (%s, of %d); a RAM-only try counts for the loader only, not for the features "
              "on its card" % (result, tally, len(items))]
    folder = C.REPO / "loader" / "bodies" / model / firmware
    name, n = "RESULT_camera_%s_%s_%s.txt" % (version, build[:8], date), 2
    while (folder / name).exists():
        name = "RESULT_camera_%s_%s_%s_%d.txt" % (version, build[:8], date, n)
        n += 1
    run = {"model": model, "firmware": firmware, "loader": version, "result": result, "video": video, "start": start, "app": app,
           "items": [(i["feature"], i.get("design"), i["outcome"], i.get("module") if isinstance(i.get("module"), str)
                      and REPORT_NAME.match(i["module"]) else None) for i in items]}
    return folder / name, "\n".join(lines) + "\n", run, notes


def cmd_import_report(a):
    text = sys.stdin.read() if a.report == "-" else Path(a.report).read_text(encoding="utf-8")
    if loader_try(report_block(text), a.route):
        path, body, _, notes = draft_loader_run(text, ref=a.ref, who=a.who, date=a.date, result=a.result, seen=a.seen)
        for n in notes:
            print("note: " + n)
        where = path.relative_to(C.REPO).as_posix()
        if a.dry_run:
            print("would write %s (the loader's result for this body; no feature's run record):\n%s" % (where, body), end="")
            return 0
        C.write_text(path, body)
        print("wrote %s (the loader's result for this body, a draft: read it, change it if needed, then commit it)" % where)
        return 0
    drafts, notes = draft_runs(text, ref=a.ref, who=a.who, date=a.date, route=a.route, result=a.result, seen=a.seen)
    for n in notes:
        print("note: " + n)
    if a.dry_run:
        for path, record in drafts:
            print("would write %s:\n%s" % (C.rel(path), C.dumps(record)), end="")
        return 0
    written = []
    for path, record in drafts:
        path.parent.mkdir(exist_ok=True)
        C.write_text(path, C.dumps(record))
        written.append(path)
    rep, _ = walk()
    if rep.problems:
        for path in written:
            path.unlink()
        for p in rep.problems:
            print("  PROBLEM: " + p, file=sys.stderr)
        raise Refused("the drafts did not pass check, so none was kept")
    for path in written:
        print("wrote %s (a draft: read it, change it if needed, then commit it)" % C.rel(path))
    return 0


# ---------------------------------------------------------------- kits

def kits_report(rows, kits_root, only=None):
    """The kits report's Markdown lines (catalogue.py kits)."""
    by_model = {}
    for model, firmware, docs, runs in rows:
        by_model.setdefault(model, []).append((firmware, docs))
    lines = ["<!-- Made by catalogue/tools/catalogue.py kits from the catalogue and the public kits' design files. Do not edit. -->", "",
             "# The kits beside the catalogue", "",
             "Each body's public kit keeps its designs in `windows/tools/modding/designs/`. A card of the start-up loader can carry a "
             "design only when every place it writes is in appFw.so or the loader's own slots, or in the coprocessor inside a "
             "window that body's loader has for that design; the av-cam image it only guards, and no other library is in its reach. "
             "The catalogue column compares the bytes a design writes in appFw.so and in the coprocessor's RAM with the catalogue's "
             "module of the same name. The column \"A card here\" reads the design file only: whether each place holds the bytes "
             "the design expects there, whether the loader lends it (appFw.so's zero tail) and any guard kept only in the kit's "
             "helper tables are checked by `import_design.py` and `catalogue.py card` against the camera's own file.", ""]
    totals = {"designs": 0, "in": 0, "same": 0, "card": 0, "nocard": 0}
    for model, cam in camera_tomls():
        if only and model != only:
            continue
        kit = cam.get("kit")
        title = "## %s (%s): kit `%s`" % (cam["name"], model, kit)
        designs = K.load_designs(Path(kits_root) / kit) if kit else None
        if not kit or not (Path(kits_root) / kit).is_dir():
            lines += [title, "", "The kit is not under the kits folder given.", ""]
            continue
        if designs is None:
            lines += [title, "", "The kit has no designs folder.", ""]
            continue
        for firmware, docs in by_model.get(model, []) or [(None, {})]:
            vd = C.ROOT / "cameras" / model / firmware if firmware else None
            fw = C.load_toml(vd / "firmware.toml") if vd else {}
            windows = []
            if vd and (vd / C.PLATFORM).is_file():
                cop = (C.load_json(vd / C.PLATFORM).get("inputs") or {}).get("coprocessor") or {}
                windows = cop.get("windows") or []
            mods = K.catalogue_modules(docs)
            table, used = [], set()
            for name, (fname, d) in sorted(designs.items()):
                if d is None:
                    table.append("| %s | - | - | the file does not read as JSON |" % name)
                    continue
                if fw and K.for_firmware(d, fw) is False:
                    continue
                pl = K.places(d)
                ok, why = K.card_answer(name, pl, windows)
                if name in mods:
                    feature, mine = mods[name]
                    used.add(name)
                    cat = "%s: %s" % (feature, K.compare(d, mine))
                    totals["in"] += 1
                    totals["same"] += ": same (" in cat
                else:
                    cat = "not in it"
                    totals["card" if ok else "nocard"] += 1
                totals["designs"] += 1
                note = "" if not fw or K.for_firmware(d, fw) else " (the design names no firmware)"
                table.append("| %s%s | %s | %s | %s |" % (name, note, K.describe(pl), ("yes: " if ok else "no: ") + why, cat))
            lines += ["%s, firmware %s" % (title, firmware) if firmware else title, ""]
            if not firmware:
                lines += ["The catalogue has no firmware folder for this body yet.", ""]
            if table:
                lines += ["| Design | Writes (places) | A card here | Catalogue |", "|---|---|---|---|"] + table + [""]
            else:
                lines += ["No design of the kit is made for this firmware.", ""]
            extra = sorted(set(mods) - used)
            if extra:
                lines += ["In the catalogue and in no design file of the kit: %s." % ", ".join("%s (%s)" % (m, mods[m][0]) for m in extra), ""]
    lines += ["%d design(s): %d in the catalogue (%d with the same bytes); of the others, %d a card could carry here and "
              "%d it cannot." % (totals["designs"], totals["in"], totals["same"], totals["card"], totals["nocard"])]
    return lines


def cmd_kits(a):
    rep, rows = walk()
    if rep.problems:
        print("catalogue check has problems; run catalogue.py check", file=sys.stderr)
        return 1
    if not Path(a.kits_root).is_dir():
        raise Refused("%s is not a folder" % a.kits_root)
    if a.camera and not (C.ROOT / "cameras" / a.camera / "camera.toml").is_file():
        raise Refused("%s: no such camera in the catalogue" % a.camera)
    text = "\n".join(kits_report(rows, a.kits_root, a.camera)) + "\n"
    if a.out:
        C.write_text(a.out, text)
        print("wrote", a.out)
    else:
        sys.stdout.write(text)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="catalogue.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--firmware-root")
    f = sub.add_parser("firmware")
    f.add_argument("camera")
    f.add_argument("--firmware", required=True)
    f.add_argument("--extracted-as", required=True)
    f.add_argument("--version-txt", help="path of /version.txt inside DIR, when there is more than one")
    f.add_argument("--file", action="append", help="NAME or NAME=PATH inside DIR (repeat)")
    m = sub.add_parser("matrix")
    m.add_argument("--out")
    e = sub.add_parser("extensions")
    e.add_argument("--out", required=True)
    e.add_argument("--id-prefix", default="arcanelantern", type=lambda s: s if re.fullmatch(r"[a-z][a-z0-9-]{0,31}", s) else
                   ap.error("--id-prefix: lower-case letters, digits, -"),
                   help="first part of each extension id (default arcanelantern: those ids need the release key's signature, "
                        "so give another, e.g. check, to run alext check on an unsigned build)")
    s = sub.add_parser("sites")
    s.add_argument("--out", required=True)
    sl = sub.add_parser("slots")
    sl.add_argument("--out", required=True)
    cd = sub.add_parser("card")
    cd.add_argument("camera", help="MODEL/FIRMWARE")
    cd.add_argument("--features", required=True, help="the features, in the order the card applies them, comma-separated")
    cd.add_argument("--out", required=True)
    cd.add_argument("--sequence", type=int, default=1)
    cd.add_argument("--made-utc", type=int, default=0)
    cd.add_argument("--bundle-id", type=lambda s: s if re.fullmatch(r"[0-9a-f]{32}", s) else ap.error("--bundle-id: 32 hex digits"))
    cd.add_argument("--try", dest="try_out", action="store_true", help="a try-out card (core API 3: the RAM-only gate applies it)")
    cv = sub.add_parser("card-vectors")
    cv.add_argument("--out", required=True, help="where to write the cases (alcardvectors/1)")
    co = sub.add_parser("compile")
    co.add_argument("--out", required=True, help="where to write the catalogue file (alcatalogue/1)")
    bo = sub.add_parser("bodies")
    bo.add_argument("--out", required=True)
    k = sub.add_parser("kits")
    k.add_argument("--kits-root", required=True, help="the folder that holds the kit repositories, each named as camera.toml's kit")
    k.add_argument("--camera", help="one body (MODEL) only")
    k.add_argument("--out")
    r = sub.add_parser("import-report")
    r.add_argument("report",help="a file with the report or the issue's text, or - for standard input")
    r.add_argument("--ref", help="where the report came from, e.g. the issue's link")
    r.add_argument("--who", help="who ran it (default: tester (issue N), from --ref)")
    r.add_argument("--date", help="when it ran, YYYY-MM-DD (default: today)")
    r.add_argument("--route", choices=sorted(ROUTES["camera"]),
                   help="the route, for a report that names none (ram: the loader's RAM-only try, which counts for the loader only)")
    r.add_argument("--result", choices=sorted(RESULTS["camera"]))
    r.add_argument("--seen", help="what was seen, instead of the report's own words")
    r.add_argument("--dry-run", action="store_true", help="print the drafts, write nothing")
    a = ap.parse_args(argv)
    try:
        return {"check": cmd_check, "firmware": cmd_firmware, "matrix": cmd_matrix, "extensions": cmd_extensions,
                "sites": cmd_sites, "slots": cmd_slots, "import-report": cmd_import_report, "card": cmd_card, "card-vectors": cmd_card_vectors,
                "compile": cmd_compile, "bodies": cmd_bodies, "kits": cmd_kits}[a.cmd](a)
    except Refused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
