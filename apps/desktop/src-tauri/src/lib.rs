// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

//! Arcane Lantern Patch Kit, desktop core.
//!
//! The commands: `app_info`, `save_text` (a report or log the person saves, to a path they chose in the save dialog),
//! the run journal (src/journal.rs: each run's events kept in a file on this computer as they happen, so a run that never
//! ended can still be reported at the next start),
//! and the read-only camera commands `find_cameras` and `driver_status` (src/usb.rs: they send nothing to a camera and
//! change nothing on the computer), and `identify_camera` (asks the camera its model and firmware with read-only
//! queries), and on Windows `driver_install`, `driver_replace` (developer mode) and `driver_restore`, the only commands that change the computer
//! (the camera's USB driver; the interface asks first and Windows asks for administrator rights).
//!
//! The catalogue: `catalogue_info` (src/catalogue.rs: the `alcatalogue/1` file built in, its SHA-256 and whether a
//! release key signed it). The start-up loader: `loader_run` (status, probe, the RAM-only try, install, remove) and
//! `loader_fetch` (the try's report read back), in src/loader.rs, each one service session of the loader's own packed
//! libraries through the engine; the interface asks the person first for every job that writes to the camera.
//! `keptlog_read` (src/keptlog.rs) reads the log the camera's image processor keeps over a restart and says whether the
//! camera restarted by itself, with one read-only library of the app's own (apps/desktop/camera).
//! The card: `card_key_info` and `card_key_make` (the person's own card key, made once and kept on this computer) and
//! `card_make` / `card_read` (ALANTERN.BIN made from the catalogue, signed, checked as the body's loader checks it, written
//! into the folder the person picked), in src/card.rs. One RAM patch over USB: `ram_run` (the FX3's battery patch: check, apply,
//! put back; src/ram.rs, a local addition). Applying the others over USB and Pico flashing are still stubs in the interface
//! (`src/lib/api.ts`) and will move here as real commands one at a time.

mod build_id;
mod card;
mod catalogue;
mod journal;
mod keptlog;
mod loader;
mod ram;
mod trial;
mod usb;

use serde::Serialize;

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct AppInfo {
    /// The build's product name (tauri.conf.json, or tauri.setup.conf.json in the Setup edition).
    product: String,
    version: &'static str,
    build_id: &'static str,
    os: &'static str,
    arch: &'static str,
    /// The engine's version (crates/engine): a report says which engine talked to the camera.
    engine: &'static str,
}

#[tauri::command]
fn app_info(app: tauri::AppHandle) -> AppInfo {
    AppInfo {
        product: app.package_info().name.clone(),
        version: env!("CARGO_PKG_VERSION"),
        build_id: build_id::BUILD_ID,
        os: std::env::consts::OS,
        arch: std::env::consts::ARCH,
        engine: alpk_engine::VERSION,
    }
}

/// Saves text the person asked to save (a report or logs) at the path they picked in the save dialog. Only .md and .txt.
#[tauri::command]
fn save_text(path: String, text: String) -> Result<(), String> {
    let p = std::path::Path::new(&path);
    let ext = p
        .extension()
        .and_then(|e| e.to_str())
        .map(str::to_ascii_lowercase);
    if !matches!(ext.as_deref(), Some("md" | "txt")) {
        return Err("Only .md and .txt files are saved here.".into());
    }
    std::fs::write(p, text).map_err(|e| format!("Could not save {}: {e}", p.display()))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // The elevated copy for a driver change does its one step and exits before any window opens.
    #[cfg(windows)]
    if let Some(code) = usb::elevated_driver_step() {
        std::process::exit(code);
    }

    let builder = tauri::Builder::default()
        .manage(loader::CancelFlag::default())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init());

    #[cfg(desktop)]
    let builder = builder.plugin(tauri_plugin_window_state::Builder::default().build());

    builder
        .invoke_handler(tauri::generate_handler![
            app_info,
            save_text,
            journal::journal_start,
            journal::journal_append,
            journal::journal_unfinished,
            journal::journal_dismiss,
            usb::find_cameras,
            usb::driver_status,
            usb::identify_camera,
            usb::driver_install,
            usb::driver_replace,
            usb::driver_restore,
            catalogue::catalogue_info,
            card::card_key_info,
            card::card_key_make,
            card::card_make,
            card::card_read,
            loader::loader_run,
            loader::loader_fetch,
            ram::ram_run,
            loader::loader_cancel,
            keptlog::keptlog_read
        ])
        .run(tauri::generate_context!())
        .expect("Arcane Lantern Patch Kit could not start");
}
