// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

//! The card the start-up loader reads (`ALANTERN.BIN`, format ALB1), made by the app, and the person's own card key.
//!
//! - **The card key** is made once on this computer and kept in the app's own data folder (`card-key/`): the secret half
//!   (32 bytes) signs the person's cards and never leaves that folder, is never shown and never logged; the public half
//!   goes into the loader's libraries (src/loader.rs), so the camera applies only cards signed with this key. The folder
//!   also keeps the number of the last card made (the card's sequence), so a new card never carries an older number.
//! - **The card** is made from the catalogue built into the app (src/catalogue.rs), as `catalogue.py card` makes it: each
//!   feature's blocks placed in the loader's slots one after another, its records turned into places in the slot files,
//!   the card held to the slots of the core it asks for and to the body's coprocessor windows. `tests` holds this to that
//!   tool case by case (`catalogue.py card-vectors`, made by `npm run catalogue`). The card is then signed and built with
//!   [`alpk_bundle`], read back through the loader's own check for that body, and only then written.

use crate::catalogue;
use alpk_bundle::format::SPACE_CP;
use alpk_bundle::key::{key_id, public_key, sha256};
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

/// The file the loader reads, in the card's top folder (loader/core/algate.c).
pub const CARD_FILE: &str = "ALANTERN.BIN";
/// What the loader lets a card's modules write in the camera application (loader/core/policy.h).
pub const APP_FILES: [&str; 3] = ["appFw.so", ".code", ".data"];

// ---------------------------------------------------------------- the card key

/// The full app's identifier (tauri.conf.json): the folder in the computer's local data folder that holds the card key.
pub const KEY_HOME: &str = "io.github.arcanelantern.patchkit";

/// The person's card key, kept in one folder of the app's own data.
pub struct KeyStore {
    dir: PathBuf,
}

/// The public half of the card key and its 8-byte name (as a card and the loader's reports give it).
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct KeyInfo {
    pub public: String,
    pub key_id: String,
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

impl KeyStore {
    pub fn new(dir: impl Into<PathBuf>) -> Self {
        Self { dir: dir.into() }
    }

    /// The app's own: `<the app's local data folder>/card-key`.
    /// The card key's folder: the full app's own data folder, which the Setup edition uses too, so that both
    /// editions sign with the one key a camera's installed loader holds.
    pub fn of_app(app: &tauri::AppHandle) -> Result<Self, String> {
        use tauri::Manager;
        let base = app
            .path()
            .local_data_dir()
            .map_err(|e| format!("the app's data folder could not be found: {e}"))?;
        Ok(Self::new(base.join(KEY_HOME).join("card-key")))
    }

    fn seed_path(&self) -> PathBuf {
        self.dir.join("secret")
    }

    fn seed(&self) -> Result<Option<[u8; 32]>, String> {
        match std::fs::read(self.seed_path()) {
            Ok(b) => <[u8; 32]>::try_from(b.as_slice())
                .map(Some)
                .map_err(|_| "the card key on this computer is damaged (not 32 bytes)".to_string()),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(format!("the card key could not be read: {e}")),
        }
    }

    /// The folder the key is kept in (the tries that worked with it are kept there too: src/trial.rs).
    pub fn dir(&self) -> &Path {
        &self.dir
    }

    /// The public half, when a key has been made.
    pub fn info(&self) -> Result<Option<KeyInfo>, String> {
        Ok(self.seed()?.map(|s| info_of(&public_key(&s))))
    }

    pub fn public(&self) -> Result<Option<[u8; 32]>, String> {
        Ok(self.seed()?.map(|s| public_key(&s)))
    }

    /// Make the key. A key that is there is never replaced: the camera knows it.
    pub fn make(&self) -> Result<KeyInfo, String> {
        if self.seed()?.is_some() {
            return Err(
                "this computer already has a card key; it is kept, because a camera may know it"
                    .into(),
            );
        }
        std::fs::create_dir_all(&self.dir)
            .map_err(|e| format!("the card key's folder could not be made: {e}"))?;
        let seed = alpk_bundle::key::new_seed().map_err(|e| e.to_string())?;
        let mut o = std::fs::OpenOptions::new();
        o.write(true).create_new(true);
        #[cfg(unix)]
        std::os::unix::fs::OpenOptionsExt::mode(&mut o, 0o600);
        let mut f = o
            .open(self.seed_path())
            .map_err(|e| format!("the card key could not be kept: {e}"))?;
        f.write_all(&seed)
            .and_then(|_| f.sync_all())
            .map_err(|e| format!("the card key could not be kept: {e}"))?;
        Ok(info_of(&public_key(&seed)))
    }

    /// The sequence of the last card made with this key (0 before the first).
    pub fn last_sequence(&self) -> u64 {
        std::fs::read_to_string(self.dir.join("sequence"))
            .ok()
            .and_then(|t| t.trim().parse().ok())
            .unwrap_or(0)
    }

    fn keep_sequence(&self, n: u64) -> Result<(), String> {
        std::fs::create_dir_all(&self.dir)
            .map_err(|e| format!("the card's number could not be kept: {e}"))?;
        let tmp = self.dir.join("sequence.tmp");
        let path = self.dir.join("sequence");
        let data = format!("{n}\n");
        let res = std::fs::File::create(&tmp)
            .and_then(|mut f| f.write_all(data.as_bytes()).and_then(|_| f.sync_all()))
            .and_then(|_| std::fs::rename(&tmp, &path));
        if let Err(e) = res {
            let _ = std::fs::remove_file(&tmp);
            return Err(format!("the card's number could not be kept: {e}"));
        }
        Ok(())
    }
}

pub fn info_of(public: &[u8; 32]) -> KeyInfo {
    KeyInfo {
        public: hex(public),
        key_id: hex(&key_id(public)),
    }
}

// ---------------------------------------------------------------- the card's source, as catalogue.py card makes it

/// The catalogue with its records, read once from the bytes built into the app.
fn catalogue_value() -> Result<&'static Value, String> {
    static V: OnceLock<Result<Value, String>> = OnceLock::new();
    V.get_or_init(|| {
        catalogue::built_in()?;
        serde_json::from_slice(catalogue::BYTES)
            .map_err(|e| format!("the catalogue file is not sound: {e}"))
    })
    .as_ref()
    .map_err(Clone::clone)
}

fn num(text: &str, radix0: bool) -> Option<u64> {
    let t = text.trim();
    let (digits, radix) = match t.get(..2).map(str::to_ascii_lowercase).as_deref() {
        Some("0x") => (&t[2..], 16),
        Some("0o") if radix0 => (&t[2..], 8),
        Some("0b") if radix0 => (&t[2..], 2),
        _ if radix0 => (t, 10),
        _ => (t, 16),
    };
    u64::from_str_radix(&digits.replace('_', ""), radix).ok()
}

fn s<'a>(v: &'a Value, k: &str) -> &'a str {
    v.get(k).and_then(Value::as_str).unwrap_or_default()
}

fn slot_room(cores: &[Value], core_api: u64) -> (u64, u64) {
    let rows: Vec<(u64, u64, u64)> = cores
        .iter()
        .map(|r| {
            let n = |k| r.get(k).and_then(Value::as_u64).unwrap_or(0);
            (n("core_api"), n("code"), n("data"))
        })
        .collect();
    let mut code = u64::MAX;
    let mut data = u64::MAX;
    for (k, row) in rows.iter().enumerate() {
        let upto = rows.get(k + 1).map_or(1 << 30, |r| r.0);
        if upto > core_api {
            code = code.min(row.1);
            data = data.min(row.2);
        }
    }
    (code, data)
}

/// A card's request: which features, in the order the card applies them, for one body and firmware.
#[derive(Debug, Clone)]
pub struct CardSpec<'a> {
    pub model: &'a str,
    pub firmware: &'a str,
    pub features: &'a [String],
    pub sequence: u64,
    pub made_utc: u64,
    pub try_out: bool,
}

/// What `card_source` gives besides the source: the body's facts the loader's check needs.
#[derive(Debug)]
pub struct Body {
    pub version_txt: String,
    pub windows: Vec<(u64, u64)>,
    /// Each module of the card, in order, and the feature it came from.
    pub modules: Vec<CardModule>,
}

/// The source (alb.py build's input) of a card, or the words `catalogue.py card` refuses it with.
pub fn card_source(cat: &Value, spec: &CardSpec) -> Result<(Value, Body), String> {
    let (model, firmware) = (spec.model, spec.firmware);
    let fw = cat
        .get("cameras")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter(|c| s(c, "model") == model)
        .flat_map(|c| {
            c.get("firmware")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
        })
        .find(|f| s(f, "firmware") == firmware)
        .ok_or_else(|| format!("the catalogue has no {model} {firmware}"))?;
    let loader = fw
        .get("loader")
        .filter(|l| !l.is_null())
        .ok_or_else(|| format!("the catalogue has no start-up loader for {model} {firmware}"))?;
    let cp = loader.get("coprocessor").filter(|c| !c.is_null());
    let cp_known = cp.is_some();
    let windows: Vec<(u64, u64)> = cp
        .and_then(|c| c.get("windows"))
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(|w| Some((num(s(w, "lo"), false)?, num(s(w, "hi"), false)?)))
        .collect();
    let mut seen = std::collections::HashSet::new();
    if !spec.features.iter().all(|f| seen.insert(f)) {
        return Err("a feature is named twice".into());
    }
    let feats: HashMap<&str, &Value> = cat
        .get("features")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .map(|f| (s(f, "id"), f))
        .collect();
    let docs = fw.get("features").cloned().unwrap_or(Value::Null);
    let mut cursor: HashMap<String, u64> = HashMap::from([("code".into(), 0), ("data".into(), 0)]);
    let mut modules = Vec::new();
    let mut made: Vec<CardModule> = Vec::new();
    let mut core = 1u64;
    let mut choices: Vec<(String, String)> = Vec::new();
    for name in spec.features {
        let target = docs
            .get(name.as_str())
            .and_then(|d| d.get("target"))
            .ok_or_else(|| format!("the catalogue has no {name} for {model} {firmware}"))?;
        let ftoml = feats
            .get(name.as_str())
            .ok_or_else(|| format!("the catalogue has no {name} for {model} {firmware}"))?;
        core = core.max(
            target
                .get("core_api_min")
                .and_then(Value::as_u64)
                .unwrap_or(1),
        );
        let mut base: HashMap<String, (String, u64)> = HashMap::new();
        for a in target
            .get("allocs")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
        {
            let slot = s(a, "slot").to_string();
            let align = a.get("align").and_then(Value::as_u64).unwrap_or(1).max(1);
            let at = cursor.entry(slot.clone()).or_insert(0);
            let start = at.div_ceil(align) * align;
            *at = start + a.get("bytes").and_then(Value::as_u64).unwrap_or(0);
            base.insert(s(a, "name").to_string(), (slot, start));
        }
        let placed = |o: &Value| -> Result<Value, String> {
            let Some(alloc) = o.get("alloc").and_then(Value::as_str) else {
                return Ok(o.clone());
            };
            let (slot, start) = base
                .get(alloc)
                .ok_or_else(|| format!("{name}: no block {alloc}"))?;
            let mut r = Map::new();
            r.insert("op".into(), o.get("op").cloned().unwrap_or(Value::Null));
            r.insert(
                "space".into(),
                o.get("space").cloned().unwrap_or(Value::Null),
            );
            r.insert("file".into(), json!(format!(".{slot}")));
            for (k, v) in o.as_object().into_iter().flatten() {
                if !matches!(k.as_str(), "op" | "space" | "alloc") {
                    r.insert(k.clone(), v.clone());
                }
            }
            if let Some(addr) = r.get("addr").and_then(Value::as_str) {
                let a = num(addr, false)
                    .ok_or_else(|| format!("{name}: an address is not a number"))?;
                r.insert("addr".into(), json!(format!("{:#x}", a + start)));
            }
            Ok(Value::Object(r))
        };
        let value = |v: &Value| -> Result<Value, String> {
            let Some(alloc) = v.get("alloc").and_then(Value::as_str) else {
                return Ok(v.clone());
            };
            let (slot, start) = base
                .get(alloc)
                .ok_or_else(|| format!("{name}: no block {alloc}"))?;
            let off = num(s(v, "off"), true)
                .ok_or_else(|| format!("{name}: an offset is not a number"))?;
            Ok(json!({"file": format!(".{slot}"), "off": format!("{:#x}", off + start)}))
        };
        for m in target
            .get("modules")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
        {
            let mut ops = Vec::new();
            for o in m.get("ops").and_then(Value::as_array).into_iter().flatten() {
                let mut r = placed(o)?;
                let op = s(o, "op");
                if op == "when" {
                    if let Some(choice) = o.get("choice").and_then(Value::as_str) {
                        let key = (name.clone(), choice.to_string());
                        let n = match choices.iter().position(|c| *c == key) {
                            Some(i) => i + 1,
                            None => {
                                choices.push(key);
                                choices.len()
                            }
                        };
                        r["choice"] = json!(n);
                    }
                }
                if op == "ptr" {
                    r["old"] = value(o.get("old").unwrap_or(&Value::Null))?;
                    r["new"] = value(o.get("new").unwrap_or(&Value::Null))?;
                }
                let space = s(o, "space");
                if matches!(space, "cp" | "avcam") && !cp_known {
                    return Err(format!(
                        "{name}: a record in the {space} space, but {model} {firmware}'s coprocessor facts are not read \
                         (platform.json): its loader touches no coprocessor memory"
                    ));
                }
                if space == "cp" && op == "write" {
                    let a = num(s(o, "addr"), false).unwrap_or(0);
                    let n = (s(o, "new").len() / 2) as u64;
                    if !windows.iter().any(|&(lo, hi)| lo <= a && a + n <= hi) {
                        return Err(format!(
                            "{name}: a coprocessor write at {a:#x} is in none of {model} {firmware}'s coprocessor windows"
                        ));
                    }
                }
                ops.push(r);
            }
            made.push(CardModule {
                name: s(m, "name").replace('_', "-"),
                feature: name.clone(),
            });
            modules.push(json!({
                "name": s(m, "name").replace('_', "-"),
                "class": ftoml.get("class").cloned().unwrap_or(Value::Null),
                "kind": m.get("kind").cloned().unwrap_or_else(|| json!("patchset")),
                "when": ftoml.get("when").cloned().unwrap_or_else(|| json!([])),
                "ops": ops,
            }));
        }
    }
    core = core
        .max(if choices.is_empty() { 1 } else { 2 })
        .max(if spec.try_out { 3 } else { 1 });
    let cores: Vec<Value> = cat
        .get("cores")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let (code, data) = slot_room(&cores, core);
    for (slot, room) in [("code", code), ("data", data)] {
        let used = cursor.get(slot).copied().unwrap_or(0);
        if used > room {
            return Err(format!(
                "the features' blocks need {used} bytes of the {slot} slot; a card for core API {core} may use {room}"
            ));
        }
    }
    let version_txt = s(fw, "version_txt").to_string();
    let mut src = Map::new();
    src.insert("sequence".into(), json!(spec.sequence));
    src.insert("made_utc".into(), json!(spec.made_utc));
    if spec.try_out {
        src.insert("try".into(), json!(true));
    }
    src.insert(
        "targets".into(),
        json!([{"model": model, "firmware": version_txt, "core_api_min": core, "modules": modules}]),
    );
    Ok((
        Value::Object(src),
        Body {
            version_txt,
            windows,
            modules: made,
        },
    ))
}

// ---------------------------------------------------------------- making and reading a card

/// What the person asks for: a card for one body and firmware, written into a folder (the card's top folder).
#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CardRequest {
    pub model: String,
    pub firmware: String,
    pub features: Vec<String>,
    pub dir: String,
    /// A try-out card: only the RAM-only try applies it, never an installed loader.
    pub try_out: bool,
    /// Replace an ALANTERN.BIN that is there (the person was asked).
    pub replace: bool,
}

/// A card made and written.
#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CardMade {
    pub path: String,
    pub bytes: usize,
    pub sha256: String,
    pub key_id: String,
    pub sequence: u64,
    pub try_out: bool,
    pub modules: Vec<CardModule>,
    /// The folder is a drive's or a volume's top folder, as a card's is.
    pub top_folder: bool,
}

/// A module of a card made here, as the loader's report names it, and the catalogue feature it came from.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct CardModule {
    pub name: String,
    pub feature: String,
}

/// An ALANTERN.BIN found in a folder.
#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CardFound {
    pub bytes: usize,
    pub sha256: String,
    pub key_id: String,
    /// Signed with this computer's card key.
    pub ours: bool,
    pub sequence: u64,
    pub try_out: bool,
    /// Each target: model, firmware (as /version.txt has it) and module names.
    pub targets: Vec<CardTarget>,
}

#[derive(Debug, Serialize)]
pub struct CardTarget {
    pub model: String,
    pub firmware: String,
    pub modules: Vec<String>,
}

/// The loader's core interface, from the packed loader build (loader/loaders.json).
fn loader_core_api(app: &tauri::AppHandle) -> Result<u32, String> {
    use tauri::Manager;
    let root = app
        .path()
        .resource_dir()
        .map_err(|e| format!("the app's resources could not be found: {e}"))?;
    let b = std::fs::read(root.join("loader").join("loaders.json")).map_err(|_| {
        "this app was built without the start-up loader's files (`npm run loader` makes them)"
            .to_string()
    })?;
    let v: Value =
        serde_json::from_slice(&b).map_err(|e| format!("loaders.json is not sound: {e}"))?;
    v.get("core_api")
        .and_then(Value::as_u64)
        .map(|n| n as u32)
        .ok_or_else(|| "loaders.json names no core interface".to_string())
}

fn top_folder(p: &Path) -> bool {
    p.parent().is_none()
        || cfg!(not(windows))
            && p.parent()
                .and_then(Path::parent)
                .is_some_and(|g| g.parent().is_none())
}

/// Make, check and write a card: the steps of `card_make`, with the key folder, the loader's core interface and the
/// clock handed in (so the tests run them).
pub fn make_card(
    store: &KeyStore,
    core_api: u32,
    req: &CardRequest,
    made_utc: u64,
) -> Result<CardMade, String> {
    let seed = store
        .seed()?
        .ok_or("there is no card key on this computer yet: make one first")?;
    let public = public_key(&seed);
    let dir = PathBuf::from(&req.dir);
    if !dir.is_dir() {
        return Err(format!(
            "{} is not a folder that can be opened",
            dir.display()
        ));
    }
    let path = dir.join(CARD_FILE);
    if path.exists() && !req.replace {
        return Err(format!(
            "{} has an {CARD_FILE} already: nothing was written",
            dir.display()
        ));
    }
    let sequence = store.last_sequence() + 1;
    let cat = catalogue_value()?;
    let spec = CardSpec {
        model: &req.model,
        firmware: &req.firmware,
        features: &req.features,
        sequence,
        made_utc,
        try_out: req.try_out,
    };
    let (src, body) = card_source(cat, &spec)?;
    let data =
        alpk_bundle::build(&src, &seed).map_err(|e| format!("the card could not be made: {e}"))?;
    let policy = alpk_bundle::Policy {
        model: req.model.clone(),
        firmware: body.version_txt,
        core_api,
        windows: body
            .windows
            .iter()
            .map(|&(lo, hi)| (SPACE_CP, lo, hi - lo))
            .collect(),
        app_files: APP_FILES.iter().map(|s| s.to_string()).collect(),
        try_ok: req.try_out,
    };
    let answer = alpk_bundle::check(&data, &public, &policy);
    if answer != 0 {
        return Err(format!(
            "the card made here does not pass the loader's own check for this camera (answer {answer}): nothing was written"
        ));
    }
    let tmp = dir.join("ALANTERN.TMP");
    std::fs::File::create(&tmp)
        .and_then(|mut f| f.write_all(&data).and_then(|_| f.sync_all()))
        .map_err(|e| {
            let _ = std::fs::remove_file(&tmp);
            format!("{CARD_FILE} could not be written to {}: {e}", dir.display())
        })?;
    if std::fs::read(&tmp).ok().as_deref() != Some(&data[..]) {
        let _ = std::fs::remove_file(&tmp);
        return Err(format!(
            "what was written to {} does not read back as written: no new {CARD_FILE} was put in place",
            dir.display()
        ));
    }
    // The number is kept before the card is in place: two cards never share one, and a number no card took does no harm.
    store.keep_sequence(sequence).inspect_err(|_| {
        let _ = std::fs::remove_file(&tmp);
    })?;
    std::fs::rename(&tmp, &path).map_err(|e| {
        let _ = std::fs::remove_file(&tmp);
        format!(
            "{CARD_FILE} could not be moved into place on {}: {e}",
            dir.display()
        )
    })?;
    if std::fs::read(&path).ok().as_deref() != Some(&data[..]) {
        return Err(format!(
            "{CARD_FILE} on {} does not read back as written",
            dir.display()
        ));
    }
    let modules = body.modules;
    Ok(CardMade {
        path: path.display().to_string(),
        bytes: data.len(),
        sha256: hex(&sha256(&data)),
        key_id: hex(&key_id(&public)),
        sequence,
        try_out: req.try_out,
        modules,
        top_folder: top_folder(&dir),
    })
}

/// What an ALANTERN.BIN in `dir` holds, when there is one.
pub fn read_card(store: &KeyStore, dir: &Path) -> Result<Option<CardFound>, String> {
    let data = match std::fs::read(dir.join(CARD_FILE)) {
        Ok(d) => d,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(format!("{CARD_FILE} could not be read: {e}")),
    };
    let v = alpk_bundle::inspect(&data)
        .map_err(|e| format!("{CARD_FILE} is not a card file this app can read: {e}"))?;
    let ours = store.public()?.map(|p| hex(&key_id(&p)));
    let kid = s(&v, "key_id").to_string();
    Ok(Some(CardFound {
        bytes: data.len(),
        sha256: hex(&sha256(&data)),
        ours: ours.as_deref() == Some(kid.as_str()),
        key_id: kid,
        sequence: v.get("sequence").and_then(Value::as_u64).unwrap_or(0),
        try_out: v.get("try").and_then(Value::as_bool).unwrap_or(false),
        targets: v
            .get("targets")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .map(|t| CardTarget {
                model: s(t, "model").to_string(),
                firmware: s(t, "firmware").to_string(),
                modules: t
                    .get("modules")
                    .and_then(Value::as_array)
                    .into_iter()
                    .flatten()
                    .map(|m| s(m, "name").to_string())
                    .collect(),
            })
            .collect(),
    }))
}

// ---------------------------------------------------------------- the commands

/// The card key's public half, when this computer has one.
#[tauri::command]
pub fn card_key_info(app: tauri::AppHandle) -> Result<Option<KeyInfo>, String> {
    KeyStore::of_app(&app)?.info()
}

/// Make this computer's card key (never replaces one).
#[tauri::command]
pub fn card_key_make(app: tauri::AppHandle) -> Result<KeyInfo, String> {
    KeyStore::of_app(&app)?.make()
}

/// Make a card for one camera and write it into a folder: the card's top folder.
#[tauri::command]
pub async fn card_make(app: tauri::AppHandle, request: CardRequest) -> Result<CardMade, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let store = KeyStore::of_app(&app)?;
        let core_api = loader_core_api(&app)?;
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        make_card(&store, core_api, &request, now)
    })
    .await
    .map_err(|e| format!("Making the card stopped: {e}"))?
}

/// What the ALANTERN.BIN in a folder holds, or null when there is none.
#[tauri::command]
pub fn card_read(app: tauri::AppHandle, dir: String) -> Result<Option<CardFound>, String> {
    read_card(&KeyStore::of_app(&app)?, Path::new(&dir))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("alpk-card-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    /// `catalogue.py card-vectors`, made by `npm run catalogue` from the same catalogue as the one built in.
    fn vectors() -> Option<Value> {
        let p = Path::new(env!("CARGO_MANIFEST_DIR")).join("../src/generated/card_vectors.json");
        let built_in = !catalogue::BYTES.is_empty();
        match std::fs::read(&p) {
            Ok(b) => {
                assert!(built_in, "card_vectors.json is there but no catalogue was built in: run `npm run catalogue`, then build again");
                Some(serde_json::from_slice(&b).unwrap())
            }
            Err(_) => {
                assert!(!built_in, "the catalogue is built in but card_vectors.json is missing: run `npm run catalogue`");
                None
            }
        }
    }

    #[test]
    fn every_card_is_the_one_catalogue_py_makes() {
        let Some(v) = vectors() else { return };
        let cat = catalogue_value().unwrap();
        assert_eq!(v["format"], "alcardvectors/1");
        assert_eq!(
            v["content"], cat["content"],
            "the cases are of another catalogue: run `npm run catalogue`"
        );
        let (seq, made) = (
            v["sequence"].as_u64().unwrap(),
            v["made_utc"].as_u64().unwrap(),
        );
        let cases = v["cases"].as_array().unwrap();
        assert!(cases.len() > 50);
        let (mut made_n, mut refused_n) = (0, 0);
        for c in cases {
            let features: Vec<String> = c["features"]
                .as_array()
                .unwrap()
                .iter()
                .map(|f| f.as_str().unwrap().into())
                .collect();
            let spec = CardSpec {
                model: c["model"].as_str().unwrap(),
                firmware: c["firmware"].as_str().unwrap(),
                features: &features,
                sequence: seq,
                made_utc: made,
                try_out: c["try"].as_bool().unwrap(),
            };
            let what = format!(
                "{} {} {:?} try {}",
                spec.model, spec.firmware, features, spec.try_out
            );
            match (card_source(cat, &spec), c.get("source"), c.get("refused")) {
                (Ok((src, _)), Some(want), None) => {
                    assert_eq!(&src, want, "{what}");
                    made_n += 1;
                }
                (Err(e), None, Some(want)) => {
                    assert_eq!(e, want.as_str().unwrap(), "{what}");
                    refused_n += 1;
                }
                (got, _, _) => panic!("{what}: {:?}", got.map(|g| g.0)),
            }
        }
        assert!(made_n > 0 && refused_n > 0);
    }

    #[test]
    fn a_feature_named_twice_or_unknown_is_refused() {
        if catalogue::BYTES.is_empty() {
            return;
        }
        let cat = catalogue_value().unwrap();
        let spec = |f: &'static [&str]| f.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        let twice = spec(&["big6", "big6"]);
        let none = spec(&["no-such-feature"]);
        let mk = |features| CardSpec {
            model: "ILCE-7M4",
            firmware: "6.02",
            features,
            sequence: 1,
            made_utc: 0,
            try_out: false,
        };
        assert_eq!(
            card_source(cat, &mk(&twice)).unwrap_err(),
            "a feature is named twice"
        );
        assert_eq!(
            card_source(cat, &mk(&none)).unwrap_err(),
            "the catalogue has no no-such-feature for ILCE-7M4 6.02"
        );
        let body = CardSpec {
            model: "ILCE-7M4",
            firmware: "9.99",
            features: &twice,
            sequence: 1,
            made_utc: 0,
            try_out: false,
        };
        assert_eq!(
            card_source(cat, &body).unwrap_err(),
            "the catalogue has no ILCE-7M4 9.99"
        );
    }

    #[test]
    fn the_blocks_must_fit_the_slots_of_the_core_asked_for() {
        let cat = json!({
            "features": [{"id": "big", "class": "code", "when": ["session"]}],
            "cores": [{"core_api": 1, "code": 65536, "data": 16384}, {"core_api": 3, "code": 65536, "data": 1048576}],
            "cameras": [{"model": "M", "firmware": [{"firmware": "1.00", "version_txt": "v", "loader": {"coprocessor": null},
                "features": {"big": {"target": {"core_api_min": 1, "allocs": [{"name": "d", "slot": "data", "bytes": 20000, "align": 4096}],
                    "modules": [{"name": "big_v1", "ops": []}]}}}}]}]
        });
        let f = vec!["big".to_string()];
        let spec = |try_out| CardSpec {
            model: "M",
            firmware: "1.00",
            features: &f,
            sequence: 1,
            made_utc: 0,
            try_out,
        };
        assert_eq!(
            card_source(&cat, &spec(false)).unwrap_err(),
            "the features' blocks need 20000 bytes of the data slot; a card for core API 1 may use 16384"
        );
        // A try-out card asks for core API 3, whose data slot is larger.
        let (src, _) = card_source(&cat, &spec(true)).unwrap();
        assert_eq!(src["targets"][0]["core_api_min"], 3);
        assert_eq!(src["try"], true);
    }

    #[test]
    fn the_key_is_made_once_and_its_secret_never_replaced() {
        let d = temp("key");
        let store = KeyStore::new(d.join("card-key"));
        assert_eq!(store.info().unwrap(), None);
        let k = store.make().unwrap();
        assert_eq!(k.public.len(), 64);
        assert_eq!(k.key_id.len(), 16);
        assert_eq!(store.info().unwrap(), Some(k.clone()));
        assert!(store.make().unwrap_err().contains("already has a card key"));
        assert_eq!(store.info().unwrap(), Some(k));
        std::fs::write(d.join("card-key").join("secret"), [1u8; 5]).unwrap();
        assert!(store.info().unwrap_err().contains("damaged"));
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn a_card_is_signed_checked_written_read_back_and_numbered() {
        if catalogue::BYTES.is_empty() {
            return;
        }
        let d = temp("make");
        let store = KeyStore::new(d.join("card-key"));
        let card = d.join("card");
        std::fs::create_dir_all(&card).unwrap();
        let mut req = CardRequest {
            model: "ILCE-7M4".into(),
            firmware: "6.02".into(),
            features: vec!["big6".into(), "open-gate-menu".into()],
            dir: card.display().to_string(),
            try_out: true,
            replace: false,
        };
        assert!(make_card(&store, 4, &req, 1)
            .unwrap_err()
            .contains("no card key"));
        let k = store.make().unwrap();
        let first = make_card(&store, 4, &req, 1765843200).unwrap();
        assert_eq!(
            (first.sequence, first.try_out, first.key_id.as_str()),
            (1, true, k.key_id.as_str())
        );
        assert!(first
            .modules
            .iter()
            .any(|m| m.name.starts_with("ogmenu") && m.feature == "open-gate-menu"));
        assert_eq!(first.modules[0].feature, "big6");
        // It is there, so a second card is written only when the person said to replace it.
        assert!(make_card(&store, 4, &req, 1765843201)
            .unwrap_err()
            .contains("already"));
        req.replace = true;
        req.try_out = false;
        let second = make_card(&store, 4, &req, 1765843201).unwrap();
        assert_eq!(second.sequence, 2);
        let found = read_card(&store, &card).unwrap().unwrap();
        assert!(found.ours && !found.try_out);
        assert_eq!(
            (found.sequence, found.sha256.as_str()),
            (2, second.sha256.as_str())
        );
        assert_eq!(found.targets[0].model, "ILCE-7M4");
        assert_eq!(
            found.targets[0].modules,
            second
                .modules
                .iter()
                .map(|m| m.name.clone())
                .collect::<Vec<_>>()
        );
        assert!(!card.join("ALANTERN.TMP").exists());
        // Another computer's key: read, but not ours.
        let other = KeyStore::new(d.join("other"));
        other.make().unwrap();
        assert!(!read_card(&other, &card).unwrap().unwrap().ours);
        assert!(read_card(&store, &d).unwrap().is_none());
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn a_write_that_fails_leaves_the_old_card_and_its_number() {
        if catalogue::BYTES.is_empty() {
            return;
        }
        let d = temp("whole");
        let store = KeyStore::new(d.join("card-key"));
        store.make().unwrap();
        let card = d.join("card");
        std::fs::create_dir_all(&card).unwrap();
        let mut req = CardRequest {
            model: "ILCE-7M4".into(),
            firmware: "6.02".into(),
            features: vec!["big6".into()],
            dir: card.display().to_string(),
            try_out: true,
            replace: false,
        };
        make_card(&store, 4, &req, 1).unwrap();
        let old = std::fs::read(card.join(CARD_FILE)).unwrap();
        req.replace = true;
        // A folder stands where the new file, then where the number's new file, would go: neither can be written.
        for (in_the_way, said) in [
            (card.join("ALANTERN.TMP"), "could not be written"),
            (
                d.join("card-key").join("sequence.tmp"),
                "number could not be kept",
            ),
        ] {
            std::fs::create_dir(&in_the_way).unwrap();
            let e = make_card(&store, 4, &req, 2).unwrap_err();
            assert!(e.contains(said), "{e}");
            std::fs::remove_dir(&in_the_way).unwrap();
            assert_eq!(std::fs::read(card.join(CARD_FILE)).unwrap(), old, "{said}");
            assert!(!card.join("ALANTERN.TMP").exists(), "{said}");
            assert_eq!(store.last_sequence(), 1, "{said}");
        }
        assert_eq!(make_card(&store, 4, &req, 3).unwrap().sequence, 2);
        assert_ne!(std::fs::read(card.join(CARD_FILE)).unwrap(), old);
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn a_card_the_loader_would_refuse_is_not_written() {
        if catalogue::BYTES.is_empty() {
            return;
        }
        let d = temp("refuse");
        let store = KeyStore::new(d.join("card-key"));
        store.make().unwrap();
        let req = CardRequest {
            model: "ILCE-7M4".into(),
            firmware: "6.02".into(),
            features: vec!["big6".into()],
            dir: d.display().to_string(),
            try_out: true,
            replace: false,
        };
        // A loader of core API 2 cannot take a try-out card (core API 3).
        let e = make_card(&store, 2, &req, 1).unwrap_err();
        assert!(e.contains("does not pass the loader's own check"), "{e}");
        assert!(!d.join(CARD_FILE).exists());
        assert_eq!(store.last_sequence(), 0);
        let _ = std::fs::remove_dir_all(d);
    }

    /// Both editions keep the card key in the full app's folder: KEY_HOME is its identifier, and the Setup edition's
    /// identifier is another (so the two install side by side).
    #[test]
    fn the_key_lives_in_the_full_apps_folder() {
        let read = |f: &str| -> Value {
            serde_json::from_str(
                &std::fs::read_to_string(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join(f))
                    .unwrap(),
            )
            .unwrap()
        };
        assert_eq!(read("tauri.conf.json")["identifier"], KEY_HOME);
        assert_ne!(read("tauri.setup.conf.json")["identifier"], KEY_HOME);
    }
}
