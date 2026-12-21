# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Save hook probe: unsaved import cache moves next to the .blend and relativises."""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
from pathlib import Path


def main() -> int:
    import bpy

    module_name = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
    if module_name not in bpy.context.preferences.addons:
        result = bpy.ops.preferences.addon_enable(module=module_name)
        if result != {"FINISHED"}:
            raise RuntimeError(f"could not enable {module_name}: {result}")
    ops = importlib.import_module(module_name + ".ui.import_ops")
    file_compat = importlib.import_module(module_name + ".ui.file_compat")
    repo_root = Path(os.environ["PLINTH_REPO_ROOT"])
    source = repo_root / "tests" / "data" / "simple_box.step"
    blend_dir = Path(tempfile.mkdtemp(prefix="plinth-cache-save-"))
    blend_path = blend_dir / "cad_cache_test.blend"
    before = set(bpy.data.objects)
    try:
        ops.import_cad_into_scene(bpy.context, str(source), quality="draft")
        objects = [obj for obj in bpy.context.scene.objects if obj not in before]
        obj = next(item for item in objects if item.type == "MESH")
        sha = str(obj.get("plinth_brep_sha") or "")
        assert len(sha) == 40
        unsaved_path = Path(bpy.path.abspath(obj.plinth.brep_cache))
        assert unsaved_path.is_file()
        assert unsaved_path.parent.name == sha
        assert file_compat.brep_cache_available(obj) is True
        result = bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        assert result == {"FINISHED"}
        saved_cache = str(obj.plinth.brep_cache)
        assert saved_cache.startswith("//.plinth_cache/"), saved_cache
        assert saved_cache == f"//.plinth_cache/{sha}/{obj.plinth.part_key}.brep"
        resolved = Path(bpy.path.abspath(saved_cache)).resolve()
        assert resolved.is_file(), resolved
        assert resolved.is_relative_to(blend_dir.resolve()), (resolved, blend_dir)
        shutil.rmtree(blend_dir / ".plinth_cache", ignore_errors=True)
        assert file_compat.brep_cache_available(obj) is False
        assert file_compat.brep_cache_available(None) is False
        assert file_compat.brep_cache_available(object()) is False
        print("PLINTH_CACHE_SAVE_RESULT=ok", flush=True)
        return 0
    finally:
        for obj in list(bpy.data.objects):
            if obj not in before:
                try:
                    bpy.data.objects.remove(obj, do_unlink=True)
                except Exception:  # noqa: BLE001
                    pass
        shutil.rmtree(blend_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
