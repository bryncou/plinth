<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Third-party assets

Vendored **data** (textures, environment maps, reference `.blend` libraries,
thumbnails) goes in `assets/third_party/<project>/`, one directory per
upstream project. Do not put code here: code belongs in
`addon/plinth/_vendor/<project>/`.

Every project directory must contain a `VENDOR.toml` using the same schema as
vendored code, plus its `patches/*.diff` files and the upstream licence text if
the upstream project requires it to travel with the files.

## `VENDOR.toml` format

```toml
schema = 1                                   # required, always 1
project = "polyhaven-studio-01"              # required, short project / asset-pack name
upstream_url = "https://polyhaven.com/a/..." # required, exact source URL or repository
commit = "a279cb8..."                        # required, full or short commit / release id
commit_date = "2026-12-17"                   # required, ISO-8601 date the files were taken
spdx_license = "CC0-1.0"                     # required, SPDX identifier
copyright = "Copyright (c) 2026 Author"      # required, original copyright notice
files = ["studio_01_1k.exr"]                  # required, files taken from upstream (relative)
patches = []                                 # required, list of patches/*.diff applied locally
notes = "Taken from the official 5.2.6 build."   # optional free text

# Optional: binary assets must record the SHA-256 of the copied file.
[[assets]]
path = "studio_01_1k.exr"
sha256 = "<64 lowercase hex characters>"
```

Rules:

- Keep upstream SPDX headers and licence files. New files are `GPL-3.0-or-later`.
- `patches/*.diff` are unified diffs against the upstream files listed in `files`.
- Pin binaries by SHA-256, taken from the official Blender 5.2.6 build where relevant
  (Blender's git repo stores large binaries as LFS pointers).
- Only CC0-1.0 or self-made assets are permitted. Record the licence in
  `assets/LICENSES.md` as well as in `VENDOR.toml`.
- Verify the upstream licence before adding anything. If in doubt, leave it out.

`tools/gen_notices.py` scans `assets/third_party/*/VENDOR.toml` (and
`_vendor/*/VENDOR.toml`) to generate `THIRD_PARTY_NOTICES.md`. It accepts zero
entries.
