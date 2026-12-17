<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Vendored code

Vendored **code** goes in `addon/plinth/_vendor/<project>/`, one directory per
upstream project. Vendored data (textures, `.blend` libraries, thumbnails) goes
in `addon/plinth/assets/third_party/<project>/` instead.

Before vendoring anything, check `docs/REUSE.md`. The rule is
**import > vendor > write**: if Blender 5.2 ships it (`bpy_extras`,
`bl_app_override`, `bl_operators`, the glTF importer, Node Wrangler, bundled
Essentials assets), import it at runtime. Vendor only code we modify or code
that Blender does not bundle, and only after verifying its licence file.

## `VENDOR.toml` format

Every vendored project directory must contain a `VENDOR.toml`:

```toml
schema = 1                                   # required, always 1
project = "example-project"                  # required, project name
upstream_url = "https://github.com/owner/repo"   # required, exact source URL
commit = "0123456789abcdef0123456789abcdef01234567"  # required, exact commit taken
commit_date = "2026-12-17"                   # required, ISO-8601 date taken
spdx_license = "MIT"                         # required, SPDX identifier (e.g. MIT, Apache-2.0, GPL-3.0-or-later)
copyright = "Copyright (c) 2026 Example Authors"   # required, original copyright notice
files = ["example.py", "LICENSES/MIT.txt"]   # required, files taken from upstream (relative to this directory)
patches = ["patches/001-local-fix.diff"]     # required, unified diffs applied to the files above (may be [])

# Optional: binary blobs copied from a build (e.g. the official Blender 5.2.6 build).
[[assets]]
path = "example/data.bin"
sha256 = "<64 lowercase hex characters>"
```

Rules:

- Keep the upstream SPDX headers on every vendored file. Files we add are
  `GPL-3.0-or-later`.
- Put local modifications in `patches/*.diff` (unified diffs) and list them in
  `patches`. Never silently edit upstream files.
- Record the original copyright notice verbatim in `copyright`.
- Only vendor code from a project whose licence file has been verified. Do not
  vendor anything with an incompatible or unknown licence.
- Pin wheel hashes per platform when later stages bundle wheels.
- Do not vendor projects banned by `docs/REUSE.md` (for example Gaffer's
  `addon_updater.py` or anything from an unverified source).

`tools/gen_notices.py` scans `_vendor/*/VENDOR.toml` and
`assets/third_party/*/VENDOR.toml` to generate `THIRD_PARTY_NOTICES.md`. It
accepts zero entries.
