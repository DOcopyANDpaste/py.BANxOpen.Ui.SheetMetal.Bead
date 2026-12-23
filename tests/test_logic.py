"""The Bead tool's decisions (moved from the C# presenter): what the dialog lists, pre-fills and blocks on."""

from __future__ import annotations

import dataclasses

import pytest

from banxopen.bead.logic import BeadBody, BeadControls, BeadPart, BeadTarget, BeadToolLogic, chain_error
from banxopen.foundation import BodyId
from banxopen.sheetmetal import (
    NO_BEAD,
    UNSTAMPED_BEAD,
    BeadSpecValidator,
    BeadTracebackResult,
    SheetMetalPartPreference,
    StandardInfo,
)

from builders import STANDARD, aluminum_table, requirement, spec_row, stamped, unmatched

TABLE = aluminum_table()
_ROW = TABLE.find("2024-O_0.020")
assert _ROW is not None
ROW = _ROW
STANDARDS = (StandardInfo(STANDARD, STANDARD, "folder"),)
S1 = spec_row("B1005010-1", 0.02, "2024-O")
S2 = spec_row("B1005010-2", 0.02, "5052-O")
S1_AT_032 = spec_row("B1005010-1", 0.032, "2024-O")
NAMES = ("B1005010", "S5010")


def part(row=ROW, thickness: float = 0.02, material: str | None = "Aluminum 2024-O", **changes) -> BeadPart:
    preference = SheetMetalPartPreference(row.name if row else None, True, 0.02, 1, row)
    base = BeadPart(preference, BeadBody(BodyId("b"), "SM_BODY", thickness, material), None, standards=STANDARDS)
    return dataclasses.replace(base, **changes)


LOADS: list[str] = []


def logic(rows=(S1, S2, S1_AT_032), reason: str | None = None, families=None) -> BeadToolLogic:
    loads = LOADS
    loads.clear()

    def load(standard, bead_spec):
        loads.append(bead_spec)
        return tuple(rows), reason

    return BeadToolLogic(
        BeadSpecValidator.standard(),
        lambda std, spec: (families or {}).get(spec, ()),
        load,
    )


def controls(**changes) -> BeadControls:
    return dataclasses.replace(BeadControls(NAMES, "B1005010"), **changes)


def new_chain(label: str = "Line 1", key: str = "C:1") -> BeadTarget:
    return BeadTarget(key, label, f"JID-{key}", NO_BEAD)


def existing(spec_id: str, key: str = "101", **changes) -> BeadTarget:
    stamp = BeadTracebackResult(True, False, STANDARD, spec_id, bead_spec="B1005010")
    return dataclasses.replace(BeadTarget(f"F:{key}", f"BEAD({key})", f"JID{key}", stamp, key), **changes)


def test_lists_the_specs_that_validate_against_the_preference_row():
    view = logic().view(part(), [], controls(picked_spec=S1))
    assert view.spec_rows == (S1,)
    assert view.mode == "Select curves or a sketch to begin."
    assert view.blocking is None


def test_a_picked_spec_carries_across_while_listed_and_previews_its_values():
    view = logic().view(part(), [new_chain()], controls(picked_spec=S1))
    assert view.controls.picked_spec is S1
    assert view.spec_preview is not None
    assert view.spec_preview.height == S1.height
    assert view.mode == "New bead(s): 1 chain(s) selected."
    assert view.selection_lines == ("Line 1 — New bead",)


def test_without_a_pick_the_dialog_asks_for_one():
    view = logic().view(part(), [new_chain()], controls())
    assert view.mode == "Choose a SPEC from the bead options."
    assert view.blocking is None


@pytest.mark.parametrize(
    ("preference", "expected"),
    [
        (None, "Preferences could not be read"),
        (SheetMetalPartPreference("x", False, 0.02, 1), "Preference Entry is not in Material Table"),
        (SheetMetalPartPreference(None, True, 0.02, 1), "Preference has no material"),
        (SheetMetalPartPreference("Retired", True, 0.02, 1), "material 'Retired' is not in"),
    ],
)
def test_preferences_that_cannot_drive_the_dialog_block_and_say_why(preference, expected: str):
    view = logic().view(part(preference=preference), [new_chain()], controls(picked_spec=S1))
    assert view.blocking is not None
    assert expected in view.blocking
    assert not view.spec_rows


def test_a_standard_the_table_does_not_list_blocks():
    view = logic().view(part(standards=()), [], controls())
    assert "Standard 'XX_Standard' is not one the standards file lists" in (view.blocking or "")


def test_the_body_error_blocks_first():
    view = logic().view(part(body=None, body_error="This part has 2 sheet metal bodies"), [], controls())
    assert view.blocking == "This part has 2 sheet metal bodies"


def test_beads_on_the_body_that_refuse_the_grade_block_unless_selected():
    refusing = stamped("101", "BEAD(1)", "B1005010-2", S2)
    tool = logic()
    blocked = tool.view(part(beads=(refusing,)), [new_chain()], controls(picked_spec=S1))
    assert "is not allowed at 0.02 in" in (blocked.blocking or "")
    assert "'BEAD(1)' (SPEC B1005010-2)" in (blocked.blocking or "")
    selected = tool.view(part(beads=(refusing,)), [existing("B1005010-2")], controls(picked_spec=S1))
    assert selected.blocking is None


def test_a_bead_not_driven_for_the_sheet_is_reported_first_with_its_coverage():
    bead = stamped("101", "BEAD(1)", "B1005010-1", S1_AT_032)
    view = logic().view(part(beads=(bead,)), [], controls())
    assert "not driven for: SPEC B1005010-1 (bead 'BEAD(1)') covers 0.032" in (view.blocking or "")


def test_a_bead_spec_with_no_rows_blocks_with_its_reason_and_tells_once():
    tool = logic(rows=(), reason="no workbook in 'folder' is named for bead SPEC 'B1005010'")
    first = tool.view(part(), [], controls(), notify=True)
    assert "No bead SPEC is allowed under Standard 'XX_Standard'" in (first.blocking or "")
    assert (
        first.info == "Bead SPEC 'B1005010' offers no SPECs: no workbook in 'folder' is named for bead SPEC 'B1005010'."
    )
    assert tool.view(part(), [], controls(), notify=True).info is None


def test_no_row_matching_the_sheet_is_told_with_the_thicknesses_covered():
    tool = logic(rows=(S1_AT_032,))
    view = tool.view(part(), [], controls(), notify=True)
    assert "No row of bead SPEC 'B1005010' matches" in (view.info or "")
    assert "covers: 0.032 in" in (view.info or "")


def test_curves_another_bead_carries_block_and_point_to_edit_with_rollback():
    error = chain_error(["BA Bead(1)"])
    broken = dataclasses.replace(new_chain(), chain_error=error)
    view = logic().view(part(), [broken], controls(picked_spec=S1))
    assert view.blocking == f"'Line 1' cannot be one bead: {error}."
    assert view.selection_lines[0].startswith("Line 1 — ERROR: its curves already carry bead(s) BA Bead(1)")
    assert "Edit with Rollback" in (error or "")
    assert chain_error([]) is None
    assert "bead(s) BA Bead(1), BA Bead(2)" in (chain_error(["BA Bead(1)", "BA Bead(2)"]) or "")


def editing_logic(label: str = "B1005010-1_BA Bead(3)") -> BeadToolLogic:
    tool = logic()
    tool.editing = label
    return tool


def test_an_edit_says_which_bead_it_edits_and_prefills_its_spec():
    view = editing_logic().view(part(), [existing("B1005010-1")], controls(), selection_changed=True)
    assert view.mode == "Editing bead 'B1005010-1_BA Bead(3)'."
    assert view.controls.picked_spec == S1
    assert view.blocking is None
    assert view.selection_lines == ("BEAD(101) — Editing SPEC B1005010-1",)


def test_an_edit_opens_on_the_edited_beads_spec_before_any_curve_is_traced():
    """Editing, the dialog shows the bead's SPEC from its stamp even when its curves have not been traced (yet)."""
    tool = editing_logic()
    tool.edited_spec = (STANDARD, "B1005010-1", "B1005010")
    view = tool.view(part(), [], controls(bead_spec="S5010"), selection_changed=True)
    assert view.controls.bead_spec == "B1005010"
    assert view.controls.picked_spec == S1


def test_an_edit_takes_exactly_one_chain():
    targets = [existing("B1005010-1"), existing("B1005010-1", key="102")]
    tool = editing_logic()
    view = tool.view(part(), targets, controls(picked_spec=S1))
    assert view.blocking == (
        "Bead 'B1005010-1_BA Bead(3)' is one bead, but the curves form 2 separate chains. Keep one connected chain, "
        "and create the other beads as new ones."
    )
    assert tool.apply_blocker(part(), targets, controls(picked_spec=S1)) == view.blocking


def test_creating_takes_exactly_one_chain():
    """One BA Bead stores the curve block's one Section (Siemens' CompositeCurve sample)."""
    targets = [new_chain(), new_chain("Line 2", "C:2")]
    tool = logic()
    view = tool.view(part(), targets, controls(picked_spec=S1))
    assert view.blocking == (
        "One Apply creates one bead, but the curves form 2 separate chains. Keep one connected chain in the curve "
        "block, Apply, then select the next one."
    )
    assert tool.apply_blocker(part(), targets, controls(picked_spec=S1)) == view.blocking
    assert tool.view(part(), [new_chain()], controls(picked_spec=S1)).blocking is None


def test_the_edited_bead_does_not_constrain_its_own_rebuild():
    refusing = stamped("101", "BEAD(1)", "B1005010-2", S2)
    view = editing_logic().view(part(beads=(refusing,)), [existing("B1005010-2")], controls(picked_spec=S1))
    assert view.blocking is None


def test_a_spec_that_does_not_validate_blocks_with_the_alternatives():
    view = logic().view(part(), [existing("B1005010-2")], controls(picked_spec=S2))
    assert "not allowed on material grade '2024-O'" in (view.blocking or "")
    assert "Valid alternatives under this bead SPEC: B1005010-1." in (view.blocking or "")
    assert S2 in view.kept_for_beads  # kept for the selected bead, coloured as a warning


def test_a_selected_stamped_bead_prefills_its_bead_spec_and_row():
    tool = logic()
    view = tool.view(part(), [existing("B1005010-1")], controls(bead_spec="S5010"), selection_changed=True)
    assert view.controls.bead_spec == "B1005010"
    assert view.controls.picked_spec == S1
    assert view.selection_lines == ("BEAD(101) — Editing SPEC B1005010-1",)
    assert view.mode == "Editing existing bead(s): 1."


def test_an_older_stamp_resolves_its_bead_spec_from_the_spec_id_or_warns():
    old = existing("B1005010-1", traceback=BeadTracebackResult(True, False, STANDARD, "B1005010-1"))
    resolved = logic(families={"B1005010-1": (S1,)}).view(
        part(), [old], controls(bead_spec=None), selection_changed=True
    )
    assert resolved.controls.bead_spec == "B1005010"
    unresolved = logic().view(part(), [old], controls(bead_spec=None), selection_changed=True)
    assert "could not be matched to one of this dialog's bead SPECs" in (unresolved.warnings or "")


def test_unstamped_and_unknown_beads_are_warned_about():
    unstamped = existing("x", traceback=UNSTAMPED_BEAD, unmatched_reason="its geometry matches no SPEC in any Standard")
    view = logic().view(part(beads=(unmatched("7", "BEAD(7)"),)), [unstamped], controls())
    assert view.selection_lines[0].startswith("BEAD(101) — WARNING: not created by this tool, its geometry")
    assert "1 selected bead(s) were not created by this tool" in (view.warnings or "")
    assert "The SPEC of bead(s) 'BEAD(7)' on this body is not known" in (view.warnings or "")


def test_body_material_disagreeing_with_the_preferences_is_an_advisory():
    assert "has no physical material" in (logic().view(part(material=None), [], controls()).warnings or "")
    differs = logic().view(part(material="Aluminum 5052-O"), [], controls()).warnings
    assert "is 'Aluminum 5052-O', but the Sheet Metal Preferences name 'Aluminum 2024-O'" in (differs or "")


def test_stale_requirements_are_warned_about():
    refusing = requirement("B1005010-2", 0.02, "5052-O")
    rebuild = requirement(
        "B1005010-3", 0.032, spec_row("B1005010-3", 0.02, "2024-O"), spec_row("B1005010-3", 0.032, "2024-O")
    )
    view = logic().view(part(requirements=(refusing, rebuild), requirement_errors=("NX 1",)), [], controls())
    warnings = view.warnings or ""
    assert "bead requirements could not be read: NX 1" in warnings
    assert (
        "Bead SPEC B1005010-2 (Standard XX) does not allow '2024-O'" in warnings
        or "does not allow '2024-O'" in warnings
    )
    assert "were built at 0.032 in, but the sheet is now 0.02 in" in warnings


def test_a_revised_workbook_is_reported_not_rewritten():
    bead = stamped("101", "BEAD(1)", "B1005010-1", S1)
    recorded = requirement("B1005010-1", 0.02, "2024-O", "5052-O")
    assert "its workbook has changed" in (
        logic().view(part(beads=(bead,), requirements=(recorded,)), [], controls()).warnings or ""
    )


def test_shared_labels_are_made_distinct_and_the_preference_summary_names_the_row():
    view = logic().view(part(), [new_chain("Line 1", "C:1"), new_chain("Line 1", "C:2")], controls())
    assert view.selection_lines == ("Line 1 [JID-C:1] — New bead", "Line 1 [JID-C:2] — New bead")
    assert (
        view.preference_summary
        == "Sheet Metal Preferences: '2024-O_0.020', t 0.02, grade 2024-O (Standard XX_Standard)"
    )
    assert "Body: SM_BODY" in view.status


def test_apply_is_refused_with_the_view_blocker_or_a_missing_pick_or_selection():
    tool = logic()
    assert tool.apply_blocker(part(), [new_chain()], controls()) == "Choose a SPEC from the bead options first."
    assert tool.apply_blocker(part(), [], controls(picked_spec=S1)) is not None
    assert tool.apply_blocker(part(), [new_chain()], controls(picked_spec=S1)) is None
    assert tool.stamped_bead_spec(controls(), dataclasses.replace(S1, workbook_name="BA_B1005010_revC")) == "B1005010"


def test_the_workbook_is_loaded_once_per_standard_and_bead_spec():
    tool = logic()
    tool.view(part(), [], controls())
    tool.view(part(), [], controls())
    tool.view(part(), [], controls(bead_spec="S5010"))
    assert LOADS == ["B1005010", "S5010"]


def test_a_chain_crossing_another_ba_bead_cannot_be_one_bead():
    error = chain_error([], crossed_labels=["BA Bead(3)"]) or ""
    assert "cross or touch bead(s) BA Bead(3)" in error
    broken = dataclasses.replace(new_chain(), chain_error=error)
    view = logic().view(part(), [broken], controls(picked_spec=S1))
    assert view.blocking == f"'Line 1' cannot be one bead: {error}."


def test_curves_in_another_bead_are_reported_before_a_crossing():
    error = chain_error(["BA Bead(1)"], crossed_labels=["BA Bead(1)"]) or ""
    assert "already carry" in error
