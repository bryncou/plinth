# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Documentation content required by Stage 00 (sections 6 and 8)."""

from __future__ import annotations

from helpers import REPO_ROOT

DOCS = REPO_ROOT / "docs"


def _read(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


EXPECTED_PROJECT_BRIEF = (
    "# Plinth project brief\n"
    "\n"
    "Plinth is a free, open-source product renderer for industrial designers, "
    "built on Blender 5.2 LTS + Cycles.\n"
    "\n"
    "**Users:**\n"
    "- consultancy industrial designers (CMF colourways, client reviews);\n"
    "- freelancers and students on MacBooks;\n"
    "- in-house CMF leads.\n"
    "\n"
    "**Principles:**\n"
    "1. The live path-traced view is the app. There is no preview-vs-render split.\n"
    "2. Drag-and-drop is the main verb.\n"
    "3. Place lights by result: click where the highlight should be.\n"
    "4. Progressive disclosure: swatch → simple finish (≤6 controls) → Advanced → node graph.\n"
    "5. Photographic language: EV, Kelvin, mm, f-stop.\n"
    "6. Import is a feature: STEP that just works, and update-geometry that never loses work.\n"
    '7. Never show Blender unless the user opens the "Open in Blender" escape hatch.\n'
    "\n"
    "**Layout:** top bar (Import, tools, search, Render) · left: Library (Finishes, "
    "Lighting, Backdrops, Textures) above the Scene tree · centre: live Cycles view "
    "with a small HUD · right: contextual Inspector · bottom: Shots filmstrip + "
    "Variants.\n"
    "\n"
    "**Licences:**\n"
    "- Code is GPL-3.0-or-later.\n"
    "- Assets are CC0 or self-made only, and recorded in `assets/LICENSES.md`.\n"
    "- OCCT (LGPL) runs in a separate importer process."
)


def test_brief_pastes_project_brief_verbatim_then_adds_context() -> None:
    text = _read("BRIEF.md")
    assert text.count(EXPECTED_PROJECT_BRIEF) == 1, (
        "the project brief must appear exactly once, verbatim, including its Markdown markers"
    )
    assert "Non-goals" not in text
    assert "Building any UI beyond the placeholder" not in text
    # Verbatim brief comes first, added context follows.
    brief_start = text.index(EXPECTED_PROJECT_BRIEF)
    assert text.index("## Additional context") > brief_start + len(EXPECTED_PROJECT_BRIEF)
    assert "Definition of done" in text


def test_conventions_cover_required_topics() -> None:
    text = _read("CONVENTIONS.md")
    required = [
        "PLINTH_",
        "plinth_",
        "No KeyShot names, terms or assets anywhere",
        "**Finish**",
        "**Backdrop**",
        "**Light Dome**",
        "**Shots**",
        "**Variants**",
        "**Softbox**",
        "**Place Highlight**",
        "**Finish Rules**",
        "**Output**",
        "Millimetres in the UI, metres internally",
        "mm_to_m",
        "undoable",
        "headless",
        "core/",
        "VENDOR.toml",
        "reuse lint",
        "Import > vendor > write",
    ]
    for needle in required:
        assert needle in text, f"CONVENTIONS.md is missing {needle!r}"


def test_architecture_has_diagram_stages_and_packaging_note() -> None:
    text = _read("ARCHITECTURE.md")
    for word in ("Cycles", "importer_service", "addon/plinth", "stdio", "screen_full_area"):
        assert word in text
    for stage in range(13):
        assert f"| {stage:02d} |" in text, f"stage {stage:02d} missing from stage table"
    assert "cannot contain app templates" in text
    assert "addon/plinth/app_template/plinth_studio/" in text
    assert "app_template/plinth_studio/" in text
    assert "Stage 01 installs" in text or "Stage 01" in text


def test_handback_template_matches_expected_sections() -> None:
    text = _read("HANDBACK_TEMPLATE.md")
    for needle in (
        "# Stage XX handback",
        "Commit: <sha>   Branch: <name>   CI run: <url>",
        "## Acceptance criteria",
        "| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence ",
        "## What I built (≤10 bullets)",
        "## Deviations from the prompt and why",
        "## Known issues / not done",
        "## Test output (make test, last 40 lines)",
        "## Screenshots (paths under handback/img/STAGE-XX/)",
        "## Questions for the PM",
    ):
        assert needle in text, f"HANDBACK_TEMPLATE.md is missing {needle!r}"


def test_reuse_map_is_present_and_intact() -> None:
    text = _read("REUSE.md")
    for needle in (
        "# Reuse map: what we take from Blender and other open source",
        "## The headline",
        "## Three findings that changed the plan",
        "## Per stage",
        "## Do not reuse",
        "## Vendoring rules (every stage)",
        "Import rather than copy",
        "## Pinned commits from the survey",
        "7ff2de0bb2c1",
    ):
        assert needle in text
    assert "__" not in text  # no leftover editing markers


def test_readme_and_docs_have_no_leftover_markers() -> None:
    for path in [REPO_ROOT / "README.md", *sorted(DOCS.glob("*.md"))]:
        text = path.read_text(encoding="utf-8")
        assert "__PART" not in text, path
        assert "__CONV" not in text, path
        assert "__BRIEF" not in text, path
        assert "__ARCH" not in text, path
