// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The catalogue the app ships: one file of format `alcatalogue/1`, made from the checked catalogue by
//! `catalogue/tools/catalogue.py compile` (`npm run catalogue`) and built into the core by build.rs. The interface reads
//! the same file for what it shows; the core takes from it what the loader commands check (src/loader.rs): which bodies
//! and firmware have a start-up loader, whether it can be installed there, and the DeviceInfo.xml the service mode gives.
//!
//! A release signs the file (`node tools/alext/alext.mjs catalogue-sign`): Ed25519 over a domain of its own followed by
//! the SHA-256 of the file's exact bytes, in `catalogue.json.sig` beside it. Only a signature by a release key counts as
//! signed. A file without one (no release key listed, or no signature) counts as unsigned, and `catalogue_info` says so.

use alpk_engine::guard::sha256_hex;
use serde::{Deserialize, Serialize};
use std::sync::OnceLock;

pub const BYTES: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/catalogue.json"));
const SIG: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/catalogue.json.sig"));

pub const FORMAT: &str = "alcatalogue/1";
pub const SIG_FORMAT: &str = "alcatalogue-sig/1";
/// What a catalogue signature signs first: `CATALOGUE_SIG_DOMAIN` in tools/alext/lib.mjs (a test holds the two the same).
/// An extension's signature has another domain, so neither passes as the other.
pub const SIG_DOMAIN: [u8; 16] = [
    0xfc, 0x50, 0xb7, 0x99, 0x98, 0x87, 0x9f, 0xac, 0x9f, 0xb9, 0xf5, 0x6f, 0x29, 0x6f, 0x7f, 0x5b,
];
/// The release keys (Ed25519 public keys, hex): `RELEASE_KEYS` in tools/alext/lib.mjs (a test holds the two the same;
/// docs/RELEASING.md says how a key is made and listed).
pub const RELEASE_KEYS: &[&str] =
    &["e126e2e4960106949a9ee55bc7cb413efe13bb6729bd7e8fc22989df70ae3bac"];

#[derive(Debug, Deserialize)]
pub struct Catalogue {
    pub format: String,
    pub content: String,
    /// Only counted here: the interface reads the features from its own copy of the file.
    pub features: Vec<serde::de::IgnoredAny>,
    pub cameras: Vec<Camera>,
}

#[derive(Debug, Deserialize)]
pub struct Camera {
    pub model: String,
    pub name: String,
    pub firmware: Vec<Firmware>,
}

#[derive(Debug, Deserialize)]
pub struct Firmware {
    pub firmware: String,
    /// Every name this firmware's own files give the body, when they give more than its model: the FX6's update also
    /// holds the stored settings of the ILME-FX6V and the ILME-FX6T, and a camera says the one it was sold as.
    #[serde(default)]
    pub names: Vec<String>,
    /// The DeviceInfo.xml the camera's service mode gives at the start of every session. It is the same file on every
    /// body and firmware read so far: it shows the service mode answers as the kits expect, not which body it is.
    pub deviceinfo: Option<FileFacts>,
    /// The start-up loader, when this body and firmware has one.
    pub loader: Option<LoaderFacts>,
}

#[derive(Debug, Deserialize)]
pub struct FileFacts {
    pub sha256: String,
}

#[derive(Debug, Deserialize)]
pub struct LoaderFacts {
    /// The facts an installed loader needs are known (else it has the RAM-only try only).
    pub installable: bool,
}

/// The catalogue in these bytes, or why not.
pub fn parse(bytes: &[u8]) -> Result<Catalogue, String> {
    if bytes.is_empty() {
        return Err(
            "no catalogue file was built into this app (`npm run catalogue` makes it)".into(),
        );
    }
    let c: Catalogue = serde_json::from_slice(bytes)
        .map_err(|e| format!("the catalogue file is not sound: {e}"))?;
    if c.format != FORMAT {
        return Err(format!("the catalogue file is {}, not {FORMAT}", c.format));
    }
    Ok(c)
}

/// The catalogue built into this app.
pub fn built_in() -> Result<&'static Catalogue, String> {
    static C: OnceLock<Result<Catalogue, String>> = OnceLock::new();
    C.get_or_init(|| parse(BYTES))
        .as_ref()
        .map_err(Clone::clone)
}

impl Catalogue {
    /// One body and firmware, or why the catalogue has none.
    pub fn firmware(&self, model: &str, firmware: &str) -> Result<&Firmware, String> {
        let cam = self
            .cameras
            .iter()
            .find(|c| c.model == model)
            .ok_or_else(|| format!("the catalogue has no {model}"))?;
        cam.firmware
            .iter()
            .find(|f| f.firmware == firmware)
            .ok_or_else(|| format!("the catalogue has no {} on firmware {firmware}", cam.name))
    }
}

/// Whether a catalogue file is signed, and by whom.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "state", rename_all = "kebab-case")]
pub enum Signed {
    /// No signature file.
    Unsigned,
    /// A sound signature by a release key.
    Release { key: String },
    /// A sound signature by a key that is not a release key: counted as unsigned.
    OtherKey { key: String },
    /// A signature file that is not sound for these bytes.
    Bad { problem: String },
}

fn unhex<const N: usize>(text: &str) -> Option<[u8; N]> {
    if text.len() != 2 * N
        || !text
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return None;
    }
    let mut out = [0u8; N];
    for (i, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&text[2 * i..2 * i + 2], 16).ok()?;
    }
    Some(out)
}

/// The signature file `sig` (empty when there is none) of the catalogue file `bytes`, as tools/alext/lib.mjs
/// `verifyCatalogue` reads it.
pub fn signature(bytes: &[u8], sig: &[u8], release_keys: &[&str]) -> Signed {
    let bad = |p: &str| Signed::Bad { problem: p.into() };
    if sig.is_empty() {
        return Signed::Unsigned;
    }
    let Ok(serde_json::Value::Object(s)) = serde_json::from_slice::<serde_json::Value>(sig) else {
        return bad("the signature file is not JSON");
    };
    let text = |k: &str| s.get(k).and_then(|v| v.as_str()).unwrap_or_default();
    if s.len() != 4 || text("format") != SIG_FORMAT {
        return bad("the signature file is not alcatalogue-sig/1");
    }
    let Some(key) = unhex::<32>(text("key")) else {
        return bad("the key is not 64 hex digits");
    };
    let sha = alpk_bundle::key::sha256(bytes);
    if text("sha256") != sha256_hex(bytes) {
        return bad("it is the signature of another file (SHA-256)");
    }
    let Some(signature) = unhex::<64>(text("signature")) else {
        return bad("the signature is not 128 hex digits");
    };
    let mut msg = SIG_DOMAIN.to_vec();
    msg.extend_from_slice(&sha);
    if !alpk_bundle::key::verify(&key, &msg, &signature) {
        return bad("the signature doesn't match this file");
    }
    let key = text("key").to_string();
    if release_keys.contains(&key.as_str()) {
        Signed::Release { key }
    } else {
        Signed::OtherKey { key }
    }
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CatalogueInfo {
    /// A catalogue file was built in and reads as alcatalogue/1.
    pub built_in: bool,
    pub content: Option<String>,
    pub bytes: usize,
    pub sha256: String,
    pub signed: Signed,
    pub cameras: usize,
    pub features: usize,
    /// Bodies and firmware with a start-up loader, as "MODEL FIRMWARE".
    pub loaders: Vec<String>,
    pub problem: Option<String>,
}

pub fn info(bytes: &[u8], sig: &[u8], release_keys: &[&str]) -> CatalogueInfo {
    let parsed = parse(bytes);
    let c = parsed.as_ref().ok();
    CatalogueInfo {
        built_in: c.is_some(),
        content: c.map(|c| c.content.clone()),
        bytes: bytes.len(),
        sha256: sha256_hex(bytes),
        signed: signature(bytes, sig, release_keys),
        cameras: c.map_or(0, |c| c.cameras.len()),
        features: c.map_or(0, |c| c.features.len()),
        loaders: c.map_or_else(Vec::new, |c| {
            c.cameras
                .iter()
                .flat_map(|cam| {
                    cam.firmware
                        .iter()
                        .filter(|f| f.loader.is_some())
                        .map(move |f| format!("{} {}", cam.model, f.firmware))
                })
                .collect()
        }),
        problem: parsed.err(),
    }
}

/// The built-in catalogue: what it holds, its SHA-256, and whether a release key signed it.
#[tauri::command]
pub fn catalogue_info() -> CatalogueInfo {
    info(BYTES, SIG, RELEASE_KEYS)
}

#[cfg(test)]
mod tests {
    use super::*;

    const ALEXT: &str = include_str!("../../../../tools/alext/lib.mjs");

    // The test vector of tools/alext/selftest.mjs ("the catalogue file: …"): RFC 8032 section 7.1 TEST 1's key.
    const VECTOR: &[u8] = b"{\"format\":\"alcatalogue/1\",\"features\":[],\"cameras\":[],\"content\":\"0000000000000000\"}\n";
    const VECTOR_KEY: &str = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a";
    const VECTOR_SIG: &str = "5e057833e1296aa2241091bc4285ef5b904c5c183ed105ed7ddc38fe5c6d5f2d203c793484f8b8a6f16ab6071290d4b999092f5fc6b53a0d68673d90bdfa5208";

    fn sig_file(key: &str, sha: &str, signature: &str) -> Vec<u8> {
        format!("{{\"format\":\"alcatalogue-sig/1\",\"key\":\"{key}\",\"sha256\":\"{sha}\",\"signature\":\"{signature}\"}}\n").into_bytes()
    }

    #[test]
    fn the_domain_and_the_release_keys_are_alexts() {
        let domain: String = SIG_DOMAIN.iter().map(|b| format!("{b:02x}")).collect();
        assert!(ALEXT.contains(&format!(
            "CATALOGUE_SIG_DOMAIN = Buffer.from(\"{domain}\", \"hex\")"
        )));
        let line = ALEXT
            .lines()
            .find(|l| l.starts_with("export const RELEASE_KEYS"))
            .expect("lib.mjs lists its release keys");
        let listed: Vec<&str> = line.split('"').skip(1).step_by(2).collect();
        assert_eq!(listed, RELEASE_KEYS, "{line}");
    }

    #[test]
    fn the_test_vector_is_a_sound_signature_but_not_a_release_one() {
        let sig = sig_file(VECTOR_KEY, &sha256_hex(VECTOR), VECTOR_SIG);
        assert_eq!(
            signature(VECTOR, &sig, RELEASE_KEYS),
            Signed::OtherKey {
                key: VECTOR_KEY.into()
            }
        );
        assert_eq!(
            signature(VECTOR, &sig, &[VECTOR_KEY]),
            Signed::Release {
                key: VECTOR_KEY.into()
            }
        );
        assert_eq!(signature(VECTOR, b"", &[VECTOR_KEY]), Signed::Unsigned);
    }

    #[test]
    fn a_changed_byte_or_a_damaged_signature_file_is_refused() {
        let mut changed = VECTOR.to_vec();
        let n = changed.len() - 3;
        changed[n] ^= 1;
        let sig = sig_file(VECTOR_KEY, &sha256_hex(VECTOR), VECTOR_SIG);
        assert!(matches!(
            signature(&changed, &sig, &[VECTOR_KEY]),
            Signed::Bad { .. }
        ));
        let forged = sig_file(VECTOR_KEY, &sha256_hex(&changed), VECTOR_SIG);
        assert_eq!(
            signature(&changed, &forged, &[VECTOR_KEY]),
            Signed::Bad {
                problem: "the signature doesn't match this file".into()
            }
        );
        for broken in [
            b"x".to_vec(),
            b"{}".to_vec(),
            sig_file(&VECTOR_KEY.to_uppercase(), &sha256_hex(VECTOR), VECTOR_SIG),
            sig_file(VECTOR_KEY, &sha256_hex(VECTOR), &VECTOR_SIG[2..]),
        ] {
            assert!(matches!(
                signature(VECTOR, &broken, &[VECTOR_KEY]),
                Signed::Bad { .. }
            ));
        }
    }

    #[test]
    fn the_info_names_the_bodies_with_a_loader() {
        let text = br#"{"format":"alcatalogue/1","content":"abc","features":[{"id":"big6"}],"cameras":[
            {"model":"M-1","name":"One","firmware":[{"firmware":"1.00","version_txt":"v","names":["M-1","M-1V"],"deviceinfo":null,"loader":{"installable":true,"recipe":"r"}},
                                                    {"firmware":"2.00","version_txt":"v","deviceinfo":null,"loader":null}]}]}"#;
        let i = info(text, b"", RELEASE_KEYS);
        assert!(i.built_in && i.problem.is_none());
        assert_eq!(
            (i.cameras, i.features, i.loaders.clone()),
            (1, 1, vec!["M-1 1.00".to_string()])
        );
        assert_eq!(i.signed, Signed::Unsigned);
        let c = parse(text).unwrap();
        assert!(c.firmware("M-1", "2.00").unwrap().loader.is_none());
        assert_eq!(
            c.firmware("M-1", "3.00").unwrap_err(),
            "the catalogue has no One on firmware 3.00"
        );
        assert!(parse(b"").is_err() && parse(br#"{"format":"alsites/1"}"#).is_err());
        assert!(!info(b"", b"", RELEASE_KEYS).built_in);
    }

    #[test]
    fn the_built_in_catalogue_reads_when_it_was_made() {
        if BYTES.is_empty() {
            return; // `npm run catalogue` has not made it in this tree
        }
        let c = built_in().expect("the built-in catalogue reads");
        assert!(!c.cameras.is_empty());
        let i = catalogue_info();
        assert!(i.built_in, "{:?}", i.problem);
        assert_ne!(
            i.signed,
            Signed::Bad {
                problem: String::new()
            }
        );
    }
}
