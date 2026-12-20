# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python Stage 02 tests: quality, units, keys, protocol helpers and client."""

from __future__ import annotations

import hashlib
import io
import json
import math

import pytest
from helpers import IMPORTER_ROOT, REPO_ROOT
from plinth_importer import keys, quality, units, worker

DATA = REPO_ROOT / "tests" / "data"


def test_expected_json_and_fixtures_exist() -> None:
    expected = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
    assert expected["generator"] == "tests/data/gen_cad.py"
    for name in (
        "simple_box.step",
        "simple_box.igs",
        "assembly_colours.step",
        "units_inch.step",
        "fillets_smooth.step",
        "big_assembly.step",
    ):
        assert name in expected["files"]
        assert (DATA / name).is_file()
        assert (DATA / name).stat().st_size > 100


def test_quality_presets_and_overrides() -> None:
    draft_linear, draft_angle = quality.preset_values("draft")
    ultra_linear, ultra_angle = quality.preset_values("ultra")
    assert ultra_linear < draft_linear
    assert ultra_angle < draft_angle
    linear, angle = quality.deflection_for_part((0.1, 0.2, 0.05), "draft")
    assert linear == pytest.approx(draft_linear * 0.2)
    assert angle == pytest.approx(math.radians(draft_angle))
    override_linear, override_angle = quality.deflection_for_part(
        (0.1, 0.2, 0.05), "standard", linear_mm=0.25, angular_deg=12.0
    )
    assert override_linear == pytest.approx(0.00025)
    assert override_angle == pytest.approx(math.radians(12.0))
    assert quality.angular_deg_for_part("high") == quality.QUALITY_PRESETS["high"][1]
    with pytest.raises(ValueError):
        quality.preset_values("bogus")
    with pytest.raises(ValueError):
        quality.deflection_for_part((1.0, 1.0, 1.0), "standard", angular_deg=0.0)


def test_units_parser_reads_fixtures() -> None:
    assert units.read_step_units(DATA / "simple_box.step")["name"] == "mm"
    iges = units.read_step_units(DATA / "simple_box.igs")
    assert iges["name"] == "mm"
    assert iges["mm_per_unit"] == pytest.approx(1.0)
    inch = units.read_step_units(DATA / "units_inch.step")
    assert inch["name"] == "inch"
    assert inch["mm_per_unit"] == pytest.approx(25.4)
    assert units.read_step_units(DATA / "fillets_smooth.step")["mm_per_unit"] == 1.0


def test_units_parser_synthetic_headers() -> None:
    assert units._from_text("SI_UNIT(.CENTI.,.METRE.)") == ("cm", 10.0)
    assert units._from_text("SI_UNIT(.MILLI.,.METRE.)") == ("mm", 1.0)
    assert units._from_text("SI_UNIT($,.METRE.)") == ("m", 1000.0)
    text = (
        "CONVERSION_BASED_UNIT('FOOT',#7) LENGTH_UNIT();"
        "#7 = LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(304.8),#8);"
        "#8 = (LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));"
    )
    assert units._from_text(text) == ("foot", 304.8)


def test_keys_and_names() -> None:
    first = keys.part_key("Assembly/Clamp", 0)
    second = keys.part_key("Assembly/Clamp", 1)
    assert first == hashlib.sha1(b"Assembly/Clamp0").hexdigest()
    assert first != second
    assert keys.part_key("Assembly/Clamp", 0) == first
    assert keys.cad_color_name((192, 57, 43)) == "CAD #C0392B"
    assert keys.cad_color_name((-10, 300, 12.4)) == "CAD #00FF0C"
    assert keys.clean_name("=>[0:1:1:2]", "Clamp") == "Clamp"
    assert keys.clean_name("A/B\\C", "") == "A-B-C"
    assert keys.clean_name("", "") == "Part"
    assert keys.unique_name("Box", {"Box"}) == "Box 2"
    assert keys.unique_name("Box", {"Box", "Box 2"}) == "Box 3"

    class FakeColor:
        def Red(self):
            return 0.25

        def Green(self):
            return 0.5

        def Blue(self):
            return 0.75

    assert keys.rgb_from_quantity(FakeColor()) == (64, 128, 191)


def test_worker_protocol_handles_ping_errors_and_shutdown_without_occt() -> None:
    stream = io.StringIO(
        '{"id":"p1","command":"ping"}\n'
        "{not json}\n"
        '{"id":"u1","command":"bogus"}\n'
        '{"id":"m1","command":"import"}\n'
        '{"id":"s1","command":"shutdown"}\n'
    )
    output = io.StringIO()
    assert worker.serve_stdio(stream, output) == 0
    lines = [json.loads(line) for line in output.getvalue().splitlines() if line.strip()]
    assert len(lines) == 5
    assert lines[0]["ok"] is True and lines[0]["id"] == "p1"
    assert lines[0]["capabilities"]["glb_extension"] == "TM_brep_faces"
    assert lines[1]["ok"] is False
    assert lines[1]["error"]["code"] == "invalid_json"
    assert lines[2]["ok"] is False
    assert lines[2]["error"]["code"] == "unknown_command"
    assert lines[3]["ok"] is False
    assert lines[3]["error"]["code"] == "bad_request"
    assert lines[4]["ok"] is True and lines[4]["shutdown"] is True


def test_client_helpers_without_starting_a_worker() -> None:
    from plinth.importers import client
    assert client.importer_service_dir() == IMPORTER_ROOT
    command = client.worker_command("python-test")
    assert command[:2] == ["python-test", "-m"]
    assert command[-1] == "--stdio"
    parsed = client._decode_response('OCCT noise\n{"ok": true, "id": "x"}\n')
    assert parsed == {"ok": True, "id": "x"}
    with pytest.raises(client.WorkerError):
        client._decode_response("no json here\n")
