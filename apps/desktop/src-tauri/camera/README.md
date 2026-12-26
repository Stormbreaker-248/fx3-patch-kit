# The app's read-only camera library

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../../LICENSE) and [NOTICE](../../../../NOTICE).

This folder ships inside the app. It holds `libJit_alkeptlog.so`, the one library behind "Why did the camera restart?": it reads the
log that the camera's image processor keeps over a restart, and writes nothing to the camera but its own result on the RAM disk. It
is no part of the start-up loader.

Nothing here but this README is in the repository: the file is built from source ([camera/](../../camera/README.md)), never
committed. The build must give the file that `camera/pin.json` names (its size and SHA-256), and the app checks it against the
same pin before it sends it. To build it for a local build of the app:

```
pip install -r ../../../loader/requirements-build.txt
npm run camera            # in apps/desktop; "npm run loader" runs it too
```
