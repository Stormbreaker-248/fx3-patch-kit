// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The RAM-only try's verdict, read from the gate's own final report, and the owner's rule for installing with the app
//! (loader/RULES.md section 5, "Installing with the app"): Install is offered on a camera only when that body's installed
//! build is published, this camera's own RAM-only try read back as worked (matched by the card key, never by a serial
//! number), the person marked it working and gave the link of the report they sent, and they typed the confirmation.
//!
//! The interface shows the rule; the core keeps it too. A try that worked with this computer's card key is kept here
//! (`card-key/tries.json`: body, firmware, key name, when, the report's SHA-256, and the camera application's process id
//! the try's report names), and an install with that key is refused without such a try and a report link. Loader 1.9's
//! install library takes that process id (its process-id field) and checks on the camera that it is the camera application
//! again: the installed gate finds the application by it. A card key typed in by hand is the maintainers' route (developer mode, their own
//! cameras, one go-ahead per install: section 5, item 7) and is not held to it.

use serde::{Deserialize, Serialize};
use std::path::PathBuf;

/// Where reports go: an issue of the app's own repository (src/build.ts REPO_URL; a test holds the two the same).
pub const ISSUES: &str = "https://github.com/Stormbreaker-248/fx3-patch-kit/issues/";
/// Local change: a report sent to the original project (Arcane Lantern's) before this version had its own repository still counts.
pub const UPSTREAM_ISSUES: &str =
    "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/";

/// The gate's last line when a RAM-only try applied its card (loader/core/algate.c).
pub const RAM_APPLIED: &str =
    "applied: see the modules above; RAM only: a battery pull puts the camera back to stock";

/// The same, from a gate that stays for the battery session to put the card's WAKE modules back after each switch-on
/// (a card with coprocessor modules, as the A7 IV's): it does not end, so its first report closes with this line and
/// no END line (loader/core/algate.c; on the camera 2026-12-14 and 2026-12-16).
pub const RAM_STAYS: &str = "applied: see the modules above; RAM only: a battery pull puts the camera back to stock. This gate stays for the battery session";

/// How the gate ends when it found no card file. It looks at the first 4,096 records of a card's top folder
/// (loader/core/fatro.c), and deleted files keep theirs: with some 1,300 of them it can miss a file that is there.
const NO_CARD_FILE: &str = "no ALANTERN.BIN on any card";

/// One module of the card, as the gate's report gives it. `outcome` is a report item's word (alreport/2): applied,
/// skipped, refused or failed.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ModuleOutcome {
    pub name: String,
    pub outcome: &'static str,
    pub text: String,
}

/// What the gate's final report says of the try.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TryVerdict {
    pub worked: bool,
    /// The card key the gate checked the card with (its 8-byte name), as the report gives it.
    pub key_id: Option<String>,
    /// That key is the one this try was started with.
    pub ours: bool,
    pub applied: u32,
    pub already: u32,
    pub skipped: u32,
    pub no_slot: u32,
    pub of: u32,
    /// The camera application's process id, as the gate found it ("camera application: process N, im.elf, parent 1").
    pub app_pid: Option<u32>,
    pub modules: Vec<ModuleOutcome>,
    /// The gate's END line, without "END: ", or the line a gate that stays closes its first report with (RAM_STAYS).
    pub end: Option<String>,
    /// In plain words, why it counts as worked or not.
    pub why: String,
}

/// A line without the gate's time stamp ("[12.34] ").
fn bare(line: &str) -> &str {
    let l = line.trim_start();
    match (l.starts_with('['), l.find("] ")) {
        (true, Some(i)) => &l[i + 2..],
        _ => l,
    }
}

fn numbers(text: &str) -> Vec<u32> {
    text.split(|c: char| !c.is_ascii_digit())
        .filter(|t| !t.is_empty())
        .filter_map(|t| t.parse().ok())
        .collect()
}

/// The process id of "camera application: process N, im.elf, parent 1, start time T": the gate's line once it found the
/// application named im.elf, child of process 1, at the id its starter handed it.
fn app_line(line: &str) -> Option<u32> {
    let rest = line.strip_prefix("camera application: process ")?;
    let (n, rest) = rest.split_once(", ")?;
    if !rest.starts_with("im.elf, parent 1, start time ") || n.starts_with('0') || n.len() > 5 {
        return None;
    }
    n.parse::<u32>().ok().filter(|v| (2..=32767).contains(v))
}

fn module_line(line: &str) -> Option<ModuleOutcome> {
    let rest = line.strip_prefix("module ")?;
    let (n, rest) = rest.split_once(' ')?;
    n.parse::<u32>().ok()?;
    let (name, text) = rest.split_once(": ")?;
    let outcome = if text == "applied"
        || text.starts_with("applied (")
        || text.starts_with("applied already")
    {
        "applied"
    } else if text.starts_with("skipped") {
        "skipped"
    } else if text.starts_with("FAILED") || text.starts_with("written in the same call") {
        "failed"
    } else {
        "refused"
    };
    Some(ModuleOutcome {
        name: name.to_string(),
        outcome,
        text: text.to_string(),
    })
}

/// Judge a RAM-only try from the gate's final report, for the card key named `key_id` (16 hex digits).
pub fn judge(report: &str, key_id: &str) -> TryVerdict {
    let mut v = TryVerdict::default();
    let mut alarm = None;
    let mut stayed = false;
    for raw in report.lines() {
        let line = bare(raw);
        if let Some(end) = line.strip_prefix("END: ") {
            v.end = Some(end.to_string());
        } else if line.starts_with(RAM_STAYS) {
            v.end = Some(line.to_string());
        } else if let Some(k) = line.strip_prefix("signed by key ") {
            v.key_id = Some(k.trim().to_string());
        } else if line.starts_with("applied ")
            && line.contains(", there already ")
            && line.contains(", of ")
        {
            if let [a, b, c, d, e] = numbers(line)[..] {
                (v.applied, v.already, v.skipped, v.no_slot, v.of) = (a, b, c, d, e);
            }
        } else if let Some(pid) = app_line(line) {
            v.app_pid.get_or_insert(pid);
        } else if let Some(m) = module_line(line) {
            v.modules.push(m);
        } else if line.starts_with("!!") || line.trim_start().starts_with("!!") {
            alarm.get_or_insert_with(|| {
                line.trim_start().trim_start_matches('!').trim().to_string()
            });
        } else if line.starts_with("the camera application stayed up 60 seconds") {
            stayed = true;
        }
    }
    v.ours = v.key_id.as_deref() == Some(key_id);
    let bad = v
        .modules
        .iter()
        .find(|m| m.outcome == "refused" || m.outcome == "failed");
    v.why = match &v.end {
        None => "the report has no end: the gate had not finished when it was read".into(),
        Some(e) if e.starts_with(NO_CARD_FILE) => {
            "the loader found no ALANTERN.BIN, so nothing was applied. Check that the card you wrote is in the camera and that the \
             file is in its top folder. If both are right, copy what you want to keep, format the card in the camera and write it \
             again: if many files were once deleted from the top folder, the loader can miss a new one there"
                .into()
        }
        Some(e) if e != RAM_APPLIED && !e.starts_with(RAM_STAYS) => {
            format!("the gate ended without applying the card: {e}")
        }
        Some(_) if v.key_id.is_none() => "the report does not name the card's key".into(),
        Some(_) if !v.ours => format!(
            "the card on the camera was signed by another key ({}), not this computer's",
            v.key_id.as_deref().unwrap_or_default()
        ),
        Some(_) if alarm.is_some() => {
            format!("the gate reported a problem: {}", alarm.unwrap_or_default())
        }
        Some(_) if bad.is_some() => {
            let m = bad.unwrap();
            format!("module {} was {}: {}", m.name, m.outcome, m.text)
        }
        Some(_) if v.no_slot > 0 => format!(
            "{} module(s) were not applied for want of the loader's slots",
            v.no_slot
        ),
        Some(_) if v.of == 0 || v.applied + v.already == 0 => {
            "nothing on the card was applied".into()
        }
        Some(_) if v.applied + v.already + v.skipped != v.of || v.modules.len() as u32 != v.of => {
            "the report's count of the modules does not add up".into()
        }
        Some(_) if !stayed => {
            "the report does not say the camera application stayed up a minute".into()
        }
        Some(_) if v.app_pid.is_none() => {
            "the report does not name the camera application's process (its line \"camera application: process N, im.elf, parent 1\")".into()
        }
        Some(_) => {
            v.worked = true;
            worked_words(v.applied + v.already, v.skipped)
        }
    };
    v
}

/// A worked try in plain words. A card carries modules for more than one setting of the camera (a menu for NTSC and one
/// for PAL), and the camera takes its own: a count such as "9 of 10" read as a failure to the first testers, so the
/// sentence says that everything meant for this camera is in place, and names what was left out as left out on purpose.
pub fn worked_words(put: u32, left_out: u32) -> String {
    if left_out == 0 {
        format!("everything on the card was put in place ({put} module(s)); the camera stayed up a minute")
    } else {
        format!(
            "everything on the card for this camera was put in place ({put} module(s)); {left_out} left out, meant for \
             another setting such as the other video system; the camera stayed up a minute"
        )
    }
}

/// A report link the rule takes: an issue of the app's own repository.
pub fn is_report_link(url: &str) -> bool {
    let t = url.trim();
    t.strip_prefix(ISSUES)
        .or_else(|| t.strip_prefix(UPSTREAM_ISSUES))
        .map(|n| n.split(['#', '?', '/']).next().unwrap_or_default())
        .is_some_and(|n| {
            !n.is_empty()
                && n.len() < 10
                && n.bytes().all(|b| b.is_ascii_digit())
                && !n.starts_with('0')
        })
}

/// A try that worked on a camera with this computer's card key.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TryRecord {
    pub model: String,
    pub firmware: String,
    pub key_id: String,
    pub when_utc: u64,
    pub report_sha256: String,
    pub applied: u32,
    pub of: u32,
    /// The camera application's process id at the try (loader 1.9's install library takes it). A try kept by an earlier
    /// version of the app has none.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub app_pid: Option<u32>,
}

/// The tries kept in the card key's folder.
pub struct Tries {
    file: PathBuf,
}

impl Tries {
    pub fn new(key_dir: impl Into<PathBuf>) -> Self {
        Self {
            file: key_dir.into().join("tries.json"),
        }
    }

    pub fn all(&self) -> Vec<TryRecord> {
        std::fs::read(&self.file)
            .ok()
            .and_then(|b| serde_json::from_slice(&b).ok())
            .unwrap_or_default()
    }

    pub fn find(&self, model: &str, firmware: &str, key_id: &str) -> Option<TryRecord> {
        self.all()
            .into_iter()
            .find(|t| t.model == model && t.firmware == firmware && t.key_id == key_id)
    }

    /// Keep a try that worked (the newest one for its body, firmware and key).
    pub fn keep(&self, rec: TryRecord) -> Result<(), String> {
        let mut all: Vec<TryRecord> = self
            .all()
            .into_iter()
            .filter(|t| {
                !(t.model == rec.model && t.firmware == rec.firmware && t.key_id == rec.key_id)
            })
            .collect();
        all.push(rec);
        if let Some(d) = self.file.parent() {
            std::fs::create_dir_all(d).map_err(|e| format!("the try could not be kept: {e}"))?;
        }
        let text = serde_json::to_string_pretty(&all).map_err(|e| e.to_string())?;
        std::fs::write(&self.file, text + "\n")
            .map_err(|e| format!("the try could not be kept: {e}"))
    }
}

/// The install rule as the core keeps it, for an install with this computer's own card key: the body's installed build is
/// in the catalogue (checked where the job is prepared), and here the try that worked and the report's link. The answer is
/// the camera application's process id the kept try names, which the install library is given.
pub fn install_allowed(
    tries: &Tries,
    model: &str,
    firmware: &str,
    key_id: &str,
    report_link: Option<&str>,
) -> Result<u32, String> {
    let Some(kept) = tries.find(model, firmware, key_id) else {
        return Err(format!(
            "Install opens after this camera's own RAM-only try worked with this computer's card key: no such try of {model} {firmware} is \
             kept here. Try it in RAM, read its report back, mark it working and send the report. Nothing was sent."
        ));
    };
    if !report_link.is_some_and(is_report_link) {
        return Err(format!(
            "Install opens once you gave the link of the report you sent ({ISSUES}…). Nothing was sent."
        ));
    }
    kept.app_pid.ok_or_else(|| {
        format!(
            "The kept try of {model} {firmware} was read back by an earlier version of this app and does not hold the camera application's \
             process id, which the installed loader needs. Try it in RAM once more, read its report back and mark it working. Nothing was sent."
        )
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const KEY: &str = "d2714b4f491a8f0c";

    fn report(modules: &str, counts: &str, end: &str) -> String {
        format!(
            "algate 1.9\n[99160.02] camera application: process 514, handed over by the starter (it runs inside the application)\n\
             [99160.02] camera application: process 514, im.elf, parent 1, start time 4121\n\
             [99164.41] bundle check: 0 = sound, and for this camera\nsigned by key {KEY}\nbundle sequence 2, modules for this camera: 3, a TRY-OUT bundle\n\
             [99164.72] landed: every module's writes, in the modules' order\n{modules}[99164.72] {counts}\n\
             [99224.79] the camera application stayed up 60 seconds: try notes cleared\n[99224.79] END: {end}\n== done, bytes written before this line: 4352\n"
        )
    }

    const GOOD: &str = "module 1 ppitems-blk-a1-v1: applied (to write 7, there already 0, other 0, written 7)\n\
                        module 2 ppitems-a1-v1: applied already: nothing to do (to write 0, there already 9, other 0, written 0)\n\
                        module 3 emu-state-b-v1: skipped: for another state of the camera (its WHEN record does not hold); nothing written (to write 0, there already 0, other 0, written 0)\n";
    const COUNTS: &str = "applied 1, there already 1, skipped (for another state of the camera) 1, not applied for want of the slots 0, of 3";

    #[test]
    fn a_try_that_applied_its_card_worked() {
        let v = judge(&report(GOOD, COUNTS, RAM_APPLIED), KEY);
        assert!(v.worked, "{}", v.why);
        assert!(v.ours);
        assert_eq!(v.app_pid, Some(514));
        assert_eq!(
            (v.applied, v.already, v.skipped, v.no_slot, v.of),
            (1, 1, 1, 0, 3)
        );
        assert_eq!(
            v.modules.iter().map(|m| m.outcome).collect::<Vec<_>>(),
            ["applied", "applied", "skipped"]
        );
        assert_eq!(v.why, "everything on the card for this camera was put in place (2 module(s)); 1 left out, meant for another setting such as the other video system; the camera stayed up a minute");
    }

    /// The line a gate that stays (its card has WAKE modules) closes its first report with, as the A7 IV wrote it on
    /// 2026-12-16; there is no END line after it.
    const STAYS: &str = "[148.98] applied: see the modules above; RAM only: a battery pull puts the camera back to stock. \
                         This gate stays for the battery session: after each switch-on it puts back the 3 module(s) its \
                         bundle marks WAKE (the coprocessor starts again with its own memory when the camera wakes)";

    #[test]
    fn a_try_whose_gate_stays_for_the_battery_session_worked() {
        let r = report(GOOD, COUNTS, RAM_APPLIED)
            .replace(&format!("[99224.79] END: {RAM_APPLIED}"), STAYS);
        assert!(!r.contains("END: "));
        let v = judge(&r, KEY);
        assert!(v.worked, "{}", v.why);
        assert!(v.end.as_deref().is_some_and(|e| e.starts_with(RAM_STAYS)));
        assert_eq!(v.why, "everything on the card for this camera was put in place (2 module(s)); 1 left out, meant for another setting such as the other video system; the camera stayed up a minute");
        // The installed gate's form of that line is no RAM-only try's end.
        let installed = r.replace(
            "RAM only: a battery pull puts the camera back to stock.",
            "the loader stays installed.",
        );
        assert!(!judge(&installed, KEY).worked);
        // Nor is a report cut before it.
        let cut = &r[..r.find("[148.98]").unwrap()];
        assert!(judge(cut, KEY).why.contains("no end"));
    }

    #[test]
    fn the_emulated_try_of_a_body_worked() {
        // The A1's whole emulation, its RAM-only try (loader/emu: the card's key d2714b4f491a8f0c).
        let p = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../../loader/out/emu/ILCE-1/4.00/run/t4_try/report.txt");
        let Ok(text) = std::fs::read_to_string(&p) else {
            return;
        };
        let v = judge(&text, KEY);
        assert!(v.worked, "{}", v.why);
        assert_eq!((v.applied, v.skipped, v.of), (6, 1, 7));
    }

    #[test]
    fn a_try_is_not_counted_as_worked_when() {
        let not = |r: String, key: &str| {
            let v = judge(&r, key);
            assert!(!v.worked);
            v.why
        };
        assert!(not(report(GOOD, COUNTS, RAM_APPLIED), "0000000000000000").contains("another key"));
        assert!(not(
            report(GOOD, COUNTS, "no ALANTERN.BIN on any card: nothing applied"),
            KEY
        )
        .contains("format the card in the camera"));
        assert!(
            not(report(GOOD, COUNTS, "no file: nothing applied"), KEY).contains("without applying")
        );
        assert!(not(
            report(GOOD, COUNTS, RAM_APPLIED).replace("[99224.79] END", "[99224.79] NOT"),
            KEY
        )
        .contains("no end"));
        let refused = GOOD.replace(
            "applied already: nothing to do",
            "not applied: a guard does not hold (another state or firmware than the module is for)",
        );
        assert!(not(report(&refused, COUNTS, RAM_APPLIED), KEY)
            .contains("module ppitems-a1-v1 was refused"));
        let alarm = format!("{GOOD}!! a write failed; that module was put back\n");
        assert!(not(report(&alarm, COUNTS, RAM_APPLIED), KEY).contains("a write failed"));
        let slots = COUNTS.replace("slots 0", "slots 1");
        assert!(
            not(report(GOOD, &slots, RAM_APPLIED), KEY).contains("for want of the loader's slots")
        );
        let none = "applied 0, there already 0, skipped (for another state of the camera) 3, not applied for want of the slots 0, of 3";
        assert!(
            not(report(GOOD, none, RAM_APPLIED), KEY).contains("nothing on the card was applied")
        );
        assert!(not(
            report(GOOD, &COUNTS.replace("of 3", "of 4"), RAM_APPLIED),
            KEY
        )
        .contains("does not add up"));
        assert!(not(
            report(GOOD, COUNTS, RAM_APPLIED).replace("stayed up 60 seconds", "is gone"),
            KEY
        )
        .contains("stayed up a minute"));
        // No line naming the camera application found at its id (im.elf, parent 1), or one that names no usable id.
        for bad in [", im.elf, parent 1", "process 514, im.elf"] {
            let r = report(GOOD, COUNTS, RAM_APPLIED).replace(bad, ", other");
            assert!(
                not(r, KEY).contains("does not name the camera application's process"),
                "{bad}"
            );
        }
        for pid in ["0514", "1", "32768", "123456", "51x"] {
            let r = report(GOOD, COUNTS, RAM_APPLIED)
                .replace("process 514, im.elf", &format!("process {pid}, im.elf"));
            assert!(
                not(r, KEY).contains("does not name the camera application's process"),
                "{pid}"
            );
        }
    }

    /// The first testers read "applied 9 of 10 module(s) (1 for another state of the camera)" as a failure (two filed it
    /// as a problem): a worked try never reads as a part of the card.
    #[test]
    fn a_worked_try_never_reads_as_a_part_of_the_card() {
        let all = worked_words(9, 0);
        assert_eq!(
            all,
            "everything on the card was put in place (9 module(s)); the camera stayed up a minute"
        );
        let some = worked_words(9, 1);
        assert!(some.starts_with("everything on the card for this camera was put in place (9 module(s)); 1 left out, meant for another setting"));
        for words in [all, some] {
            assert!(
                !words.contains(" of ")
                    && !words.contains("skipped")
                    && !words.contains("another state")
            );
            assert!(words.ends_with("the camera stayed up a minute"));
        }
    }

    #[test]
    fn a_report_link_is_an_issue_of_the_apps_repository() {
        assert!(is_report_link(
            "https://github.com/Stormbreaker-248/fx3-patch-kit/issues/1"
        ));
        assert!(!is_report_link(
            "https://github.com/Stormbreaker-248/fx3-patch-kit/issues/"
        ));
        assert!(is_report_link(
            "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/12"
        ));
        assert!(is_report_link(
            " https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/7#issuecomment-1 "
        ));
        for bad in [
            "",
            "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/",
            "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/new",
            "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/012",
            "https://github.com/someone/arcane-lantern-patch-kit/issues/12",
            "http://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/12",
            "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/pull/12",
        ] {
            assert!(!is_report_link(bad), "{bad}");
        }
    }

    #[test]
    fn the_issues_link_is_the_interfaces() {
        let build = std::fs::read_to_string(
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../src/build.ts"),
        )
        .unwrap();
        let repo = ISSUES.trim_end_matches("/issues/");
        assert!(
            build.contains(&format!("\"{repo}\"")),
            "src/build.ts REPO_URL is not {repo}"
        );
    }

    #[test]
    fn install_needs_the_kept_try_and_the_report_link() {
        let d = std::env::temp_dir().join(format!("alpk-tries-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        let t = Tries::new(&d);
        let link = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/3";
        assert!(install_allowed(&t, "ILCE-7M4", "6.02", KEY, Some(link))
            .unwrap_err()
            .contains("no such try"));
        let rec = TryRecord {
            model: "ILCE-7M4".into(),
            firmware: "6.02".into(),
            key_id: KEY.into(),
            when_utc: 1,
            report_sha256: "00".into(),
            applied: 9,
            of: 10,
            app_pid: Some(514),
        };
        t.keep(rec.clone()).unwrap();
        t.keep(TryRecord {
            when_utc: 2,
            ..rec.clone()
        })
        .unwrap();
        assert_eq!(t.all().len(), 1);
        assert_eq!(t.find("ILCE-7M4", "6.02", KEY).unwrap().when_utc, 2);
        assert!(install_allowed(&t, "ILCE-7M4", "6.02", KEY, None)
            .unwrap_err()
            .contains("link"));
        assert!(install_allowed(
            &t,
            "ILCE-7M4",
            "6.02",
            KEY,
            Some("https://example.com/issues/3")
        )
        .is_err());
        assert_eq!(
            install_allowed(&t, "ILCE-7M4", "6.02", KEY, Some(link)),
            Ok(514)
        );
        // A try kept by an earlier version of the app (no process id in tries.json): a new try first.
        std::fs::write(
            d.join("tries.json"),
            r#"[{"model":"ILCE-7M4","firmware":"6.02","keyId":"d2714b4f491a8f0c","whenUtc":3,"reportSha256":"00","applied":9,"of":10}]"#,
        )
        .unwrap();
        assert_eq!(t.find("ILCE-7M4", "6.02", KEY).unwrap().app_pid, None);
        assert!(install_allowed(&t, "ILCE-7M4", "6.02", KEY, Some(link))
            .unwrap_err()
            .contains("Try it in RAM once more"));
        t.keep(rec.clone()).unwrap();
        // Another key or another firmware: no.
        assert!(install_allowed(&t, "ILCE-7M4", "6.02", "1111111111111111", Some(link)).is_err());
        assert!(install_allowed(&t, "ILCE-7M4", "6.01", KEY, Some(link)).is_err());
        let _ = std::fs::remove_dir_all(d);
    }
}
