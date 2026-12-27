# Releasing the Patch Kit

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

A release is a tag `desktop-vX.Y.Z` on a commit where every check passes. The tag starts
[desktop-build.yml](../.github/workflows/desktop-build.yml), which builds both editions (the full app, and Arcane Lantern Setup)
on Windows, macOS and Linux and drafts a GitHub release with every installer and one `SHA256SUMS-<system>.txt` per system. The
maintainer reads the draft, and publishes it. Nothing is published by CI alone.

## What goes into an installer

| Part | Where it comes from |
|---|---|
| The app and its core | this repository, at the tag |
| The catalogue file (`alcatalogue/1`) | made from `catalogue/` by `npm run catalogue` at build time, with the release key's signature from `apps/desktop/release/catalogue.json.sig` |
| The start-up loader's files | built from `loader/` by `npm run loader` (`loader/build_all.py`), each body's build held to its expected list |
| The app's own read-only camera library | built from `apps/desktop/camera/` by `npm run camera` (`npm run loader` runs it too), held to the size and SHA-256 in `pin.json` |
| The camera's login constants | fetched by `scripts/fetch-login-keys.mjs` from Sony-PMCA-RE at the pinned commit, checked by SHA-256, packed with its licence |
| The list of third-party licences | `apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt`, made by `npm run licences` and checked by CI |

The repository holds no key, no login constant, no built loader file and none of Sony's files.

## Before the first release: the release key

The catalogue file and any `arcanelantern.*` extension count as Arcane Lantern's own only when a **release key** signed them.
While `RELEASE_KEYS` is empty in `tools/alext/lib.mjs` and in `apps/desktop/src-tauri/src/catalogue.rs`, the app says its
catalogue is unsigned. The maintainer makes the key once, on their own computer:

```sh
node tools/alext/alext.mjs keygen <a folder outside the repository>/release.key
```

- Keep `release.key` out of every repository, every CI secret and every chat with a person or an AI assistant. Back it up
  offline. Whoever holds it can sign a catalogue every copy of the app trusts.
- Put the public key that `keygen` prints (hex) into `RELEASE_KEYS` in **both** files, then run `cargo fmt` in
  `apps/desktop/src-tauri` (it wraps the longer line). In `lib.mjs` the list stays on its one line: a core test reads it there
  and holds the two lists the same.
- A new key later is added beside the old one; a key that was lost or exposed is taken out, and the app is released again.

## Each release

1. **Checks.** [check.yml](../.github/workflows/check.yml) passes on the commit: the app's checks, the core and both crates
   (format, clippy, tests), every body's loader build, the catalogue and its tests, `alext check` over every catalogue feature and
   the examples, and the third-party list. With the firmware files, also run `python catalogue/tools/catalogue.py check
   --firmware-root <folder>` by hand ([FIRMWARE.md](FIRMWARE.md)).
2. **The version** in `apps/desktop/package.json`, `index.html` (the page title), `src-tauri/Cargo.toml`,
   `src-tauri/tauri.conf.json` (the version and the window title), `src-tauri/tauri.setup.conf.json` (the window title) and
   `src/build.ts`, and the app's own entry in `package-lock.json` and `src-tauri/Cargo.lock`; a new build id in `src/build.ts`
   and `src-tauri/src/build_id.rs`. The window title always shows the version; `npm run check` fails when any of them differ.
   The version is also in words in the README's status line and its Download section, in [STATUS.md](STATUS.md) and in
   [GUIDE.md](GUIDE.md) ("Get the app"): read those four places again.
3. **Testers.** Run [desktop-build.yml](../.github/workflows/desktop-build.yml) by hand (Actions, "Run workflow"): it keeps each
   system's installers and checksums as the run's artifact for 30 days. If the app has changed since testers got a build of the
   same version, give it a new build id first: a report names the id, and nothing else tells the two builds apart. Testers on
   several bodies use the Setup edition: the camera, a RAM-only try with a card it wrote, the report. A test build needs no
   signature, and stops on one that belongs to another catalogue: take an older `apps/desktop/release/catalogue.json.sig` off that
   branch first. The app then shows its catalogue as unsigned. A try's report goes in as the loader's result for that body, never
   as a feature's run record ([catalogue/README.md](../catalogue/README.md#commands)); a feature's status changes only through its
   own run records.
4. **Sign the catalogue file**, on the maintainer's computer, from the commit to be tagged:

   ```sh
   cd apps/desktop
   npm run catalogue
   node ../../tools/alext/alext.mjs catalogue-sign src/generated/catalogue.json --key <path>/release.key
   node ../../tools/alext/alext.mjs catalogue-verify src/generated/catalogue.json --release
   mkdir -p release && cp src/generated/catalogue.json.sig release/catalogue.json.sig
   ```

   Commit `apps/desktop/release/catalogue.json.sig`. The build makes the catalogue file again from the same commit (the same bytes
   every time) and stops a tag build unless the signature is a release key's over exactly that file. Any change to `catalogue/`
   after signing means signing again.

   **Sign after the last change to `catalogue/` and before the tag.** The tag `desktop-v0.3.0` was pushed with the
   signature of 0.2.0's catalogue still in place: the build stopped on all three systems ("it is the signature of another
   file") and 0.3.0 has no installers. To see it before the tag, run the build by hand on the commit (step 3): a hand-run
   build checks the signature too when the file is there.
5. **Tag** the commit `desktop-vX.Y.Z` and push the tag. The build drafts the release.
6. **Read the draft**: both editions for each system, and the three `SHA256SUMS-*.txt` (the build stops if an edition lacks an
   installer the other has). Delete the two `*_universal.app.tar.gz` files tauri-action adds for macOS (they repeat the `.dmg` and no list covers them:
   `gh release delete-asset <tag> <name> --yes`). Put the notes on it with `gh release edit <tag> --notes-file docs/releases/<tag>.md`,
   then publish it.

## The installers are not code-signed

There is no code-signing certificate yet. Windows SmartScreen says the publisher is unknown, and macOS Gatekeeper refuses to
open the app until it is allowed in System Settings, Privacy and Security. The release notes say so, and every installer's
SHA-256 is in the `SHA256SUMS` file of its system. To check a download:

```powershell
Get-FileHash .\<installer> -Algorithm SHA256
```

```sh
shasum -a 256 <installer>      # macOS
sha256sum <installer>          # Linux
```

## Release notes

Each release's notes are a file in `docs/releases/`, named after its tag and committed before the tag. Keep them to what the
run records say. For each release:

- what is new, in a person's words;
- **the installers are not code-signed**, and how to check them against `SHA256SUMS`;
- what has run on which camera, from the catalogue's run records (`works` only where a camera run says so), and what is
  emulated or untested;
- the start-up loader: uninstall it before a firmware update, a settings reset or a service command;
- a line for people who want to support the project: https://ko-fi.com/arcanelantern;
- credit: the contributors whose work is in the release (by handle, as `NOTICE` names them), and Sony-PMCA-RE by ma1co, whose
  service protocol and login the app uses.
