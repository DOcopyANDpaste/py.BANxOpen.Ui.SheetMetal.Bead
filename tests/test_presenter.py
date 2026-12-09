"""The presenter turns blocks into BeadControls, calls one BeadTool gesture and renders the view; no decisions."""

from __future__ import annotations

from dataclasses import dataclass, replace

from banxopen.bead.logic import BeadControls, BeadView, SpecPreview
from banxopen.bead.presenter import BeadPresenter, same_spec, spec_rows
from banxopen.foundation import OperationResult
from banxopen.foundation.ui import CHECKED, UNCHECKED
from banxopen.sheetmetal import BeadSpecRow


def spec(spec_id: str, thickness: float = 0.02, workbook: str = "B1005010") -> BeadSpecRow:
    return BeadSpecRow("BAPS", workbook, spec_id, 0.245, 0.625, 0.625, 0.18751, thickness)


A = spec("B1005010-1")
B = spec("B1005010-2", 0.032)


def bead_view(controls: BeadControls, *rows: BeadSpecRow, info=None, kept=frozenset(), lines=("New bead",)) -> BeadView:
    picked = controls.picked_spec
    return BeadView(
        controls=controls,
        spec_rows=rows,
        kept_for_beads=frozenset(kept),
        spec_preview=SpecPreview(picked.radius_and_rad_s, picked.width, picked.height, picked.die_radius_p)
        if picked
        else None,
        selection_lines=lines,
        preference_summary="Sheet Metal Preferences: 2024-O_0.020, t 0.02",
        mode="New",
        blocking=None,
        warnings=None,
        info=info,
        direction=((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)) if lines else None,
    )


@dataclass
class Contents:
    curve_sections: tuple


class FakeTool:
    def __init__(self, rows=(A, B)):
        self.rows = rows
        self.calls: list[tuple] = []
        self.open_info: str | None = None
        self.prefill: BeadSpecRow | None = None
        self.apply_result: OperationResult[str] = OperationResult.success("Bead(s) created/updated.")
        self.closed = False
        self.fail_next = False
        self.edited = None
        self.empties = 0

    def _view(self, controls, info=None):
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("boom")
        if self.prefill is not None:
            controls = replace(controls, picked_spec=self.prefill, bead_spec="B1005010")
        return bead_view(controls, *self.rows, info=info)

    def open(self, controls, edited=None):
        self.calls.append(("open", controls, edited))
        self.edited = edited
        return self._view(controls, self.open_info)

    @property
    def is_editing(self):
        return self.edited is not None

    def initial_curve_sections(self):
        return (f"section of {self.edited}",) if self.edited is not None else self.empty_curve_sections()

    def empty_curve_sections(self):
        self.empties += 1
        return (f"empty section {self.empties}",)

    def selection_changed(self, curve_block_objects, controls):
        self.calls.append(("selection_changed", tuple(curve_block_objects), controls))
        return self._view(controls)

    def controls_changed(self, controls, *, bead_spec_changed=False):
        self.calls.append(("controls_changed", controls, bead_spec_changed))
        return self._view(controls, "No row matches" if bead_spec_changed else None)

    def delete_lines(self, indices):
        self.calls.append(("delete_lines", tuple(indices)))
        return Contents(("section",))

    def apply(self, controls):
        self.calls.append(("apply", controls))
        return self.apply_result

    def discard_previews(self):
        self.calls.append(("discard_previews",))

    def close(self):
        self.closed = True


class FakeView:
    def __init__(self):
        self.shown = False
        self.radio = "B1005010"
        self.flip = False
        self.preview = False
        self.curves = ["c1"]
        self.tree: list | None = None
        self.tree_builds = 0
        self.checked: list = []
        self.verified: list = []
        self.lines: list[str] = []
        self.summary = ""
        self.preview_values = None
        self.direction = None

    def mark_shown(self):
        self.shown = True

    def bead_spec_names(self):
        return ("B1005010", "S5010")

    def bead_spec(self):
        return self.radio

    def set_bead_spec(self, name):
        self.radio = name

    def flipped(self):
        return self.flip

    def set_flipped(self, flipped):
        self.flip = flipped

    def preview_on(self):
        return self.preview

    def curve_objects(self):
        return list(self.curves)

    def set_curve_sections(self, sections):
        self.curves = list(sections)

    def show_specs(self, columns, rows):
        self.tree = list(rows)
        self.tree_builds += 1

    def check_spec(self, picked):
        self.checked.append(picked)

    def verify_checks(self, picked, when):
        self.verified.append((picked, when))

    def set_selection_lines(self, lines):
        self.lines = list(lines)

    def set_preference_summary(self, text):
        self.summary = text

    def set_spec_preview(self, preview):
        self.preview_values = preview

    def set_direction(self, direction):
        self.direction = direction


class FakeMessenger:
    def __init__(self, answer=True):
        self.shown: list[tuple[OperationResult, str | None]] = []

    def show_result(self, result, success_message=None):
        self.shown.append((result, success_message))

    def ask(self, question):
        return True


def started(tool=None, edited=None):
    tool, view, messenger = tool or FakeTool(), FakeView(), FakeMessenger()
    presenter = BeadPresenter(tool, view, messenger, edited=edited)
    presenter.on_initialize()
    presenter.on_shown()
    return presenter, tool, view, messenger


def test_initialize_reads_the_part_and_dialog_shown_fills_the_tree():
    tool, view, messenger = FakeTool(), FakeView(), FakeMessenger()
    p = BeadPresenter(tool, view, messenger)

    p.on_initialize()
    assert view.tree_builds == 0  # NX refuses tree columns before the dialog is shown
    assert view.summary.startswith("Sheet Metal Preferences")

    p.on_shown()
    assert view.tree is not None
    assert [r.text for r in view.tree] == ["B1005010-1", "B1005010-2"]
    assert tool.calls[0][0] == "open" and tool.calls[1][0] == "selection_changed"
    # Creating, the curve block starts on a new empty Section of ours (Siemens' CompositeCurve sample).
    assert tool.calls[1][1] == ("empty section 1",)


def test_the_message_from_open_is_shown_once_the_dialog_is_up():
    tool = FakeTool()
    tool.open_info = "Bead SPEC 'B1005010' offers no SPECs"
    _, _, _, messenger = started(tool)

    assert [m for _, m in messenger.shown] == ["Bead SPEC 'B1005010' offers no SPECs"]


def test_the_controls_carry_the_blocks_and_the_checked_row():
    p, tool, view, _ = started()
    view.flip, view.preview = True, True

    p.on_spec_checked(B)

    _, controls, _ = tool.calls[-1]
    assert controls == BeadControls(("B1005010", "S5010"), "B1005010", B, True, True)
    assert view.checked[-1] is B


def test_a_click_that_resolves_to_no_row_keeps_the_pick():
    p, tool, view, _ = started()
    p.on_spec_checked(A)
    calls = len(tool.calls)

    p.on_spec_checked(None)

    assert view.checked[-1] is A
    assert len(tool.calls) == calls  # nothing changed, nothing asked


def test_the_tree_is_only_rebuilt_when_its_rows_change():
    p, _, view, _ = started()
    builds = view.tree_builds

    p.on_controls_changed()

    assert view.tree_builds == builds
    assert view.checked  # the check is re-asserted instead


def test_the_library_prefill_is_written_back_to_the_blocks():
    tool = FakeTool()
    p, _, view, _ = started(tool)
    view.radio = "S5010"
    tool.prefill = B

    p.on_selection_changed()

    assert view.radio == "B1005010"
    assert view.checked[-1] is B  # same rows: the check is moved, the tree is not rebuilt


def test_spec_rows_check_the_picked_row_and_warn_on_kept_ones():
    view = bead_view(BeadControls(picked_spec=A), A, B, kept=frozenset({B}))

    rows = spec_rows(view)

    assert [r.state for r in rows] == [CHECKED, UNCHECKED]
    assert [r.warning for r in rows] == [False, True]
    assert rows[0].columns[4] == "0.1875"  # 0.#### as the C# dialog showed it


def test_the_same_spec_id_in_another_workbook_is_another_row():
    assert same_spec(A, spec("b1005010-1"))
    assert not same_spec(A, spec("B1005010-1", workbook="B1005010_rev2"))


def test_a_new_bead_spec_shows_the_librarys_message():
    p, tool, _, messenger = started()

    p.on_bead_spec_changed()

    assert tool.calls[-1][2] is True
    assert messenger.shown[-1][1] == "No row matches"


def test_deleting_lines_sets_the_curve_block_from_the_tool_then_refreshes():
    p, tool, view, _ = started()

    p.on_lines_deleted([0])

    assert tool.calls[-2] == ("delete_lines", (0,))
    assert view.curves == ["section"]
    assert tool.calls[-1][0] == "selection_changed"


def test_clear_gives_the_curve_block_a_new_empty_section():
    p, tool, _, _ = started()

    p.on_clear()

    assert tool.calls[-1][1] == ("empty section 2",)


def test_apply_shows_the_librarys_message_gives_the_block_a_new_section_and_rereads():
    p, tool, view, messenger = started()

    assert p.on_apply() == 0

    result, message = messenger.shown[-1]
    assert result.ok and message == "Bead(s) created/updated."
    assert view.curves == ["empty section 2"]  # the one it filled is the new bead's input now
    assert tool.calls[-1][:2] == ("selection_changed", ("empty section 2",))


def test_a_failure_redrawing_after_a_successful_apply_does_not_report_the_apply_as_failed():
    tool = FakeTool()
    p, _, _, messenger = started(tool)
    tool.fail_next = True  # the re-read after Apply raises; the beads are already committed

    assert p.on_apply() == 0
    assert messenger.shown[-1][0].ok


def test_a_spec_click_checks_the_tree_after_the_preview_and_the_next_callback_checks_it_again():
    p, _, view, _ = started()

    p.on_spec_checked(B)
    assert view.verified[-1] == (B, "end of the SPEC click")

    p.on_controls_changed()
    assert (B, "before [direction / preview]") in view.verified


def test_creating_opens_the_tool_with_no_edited_bead_and_a_new_empty_section():
    _, tool, view, _ = started()

    assert tool.calls[0][2] is None
    assert view.curves == ["empty section 1"]


def test_editing_opens_the_tool_on_the_bead_and_gives_the_block_its_own_section():
    """As Siemens' CompositeCurve dialog: the stored Section itself, for the block to edit in place."""
    _, tool, view, _ = started(edited="BA Bead(3)")

    assert tool.calls[0][2] == "BA Bead(3)"
    assert view.curves == ["section of BA Bead(3)"]
    assert tool.calls[1][:2] == ("selection_changed", ("section of BA Bead(3)",))
    assert tool.empties == 0


def test_a_flip_the_library_restores_is_written_to_the_direction_block():
    tool = FakeTool()
    p, _, view, _ = started(tool)
    original = tool._view
    tool._view = lambda controls, info=None: original(replace(controls, flipped=True), info)

    p.on_controls_changed()

    assert view.flip is True


def test_an_edit_apply_keeps_the_beads_section_in_the_block():
    p, tool, view, _ = started(edited="BA Bead(3)")

    assert p.on_apply() == 0

    assert view.curves == ["section of BA Bead(3)"]
    assert tool.calls[-1][:2] == ("selection_changed", ("section of BA Bead(3)",))
    assert tool.empties == 0


def test_a_blocked_apply_keeps_the_dialog_open_with_the_librarys_reason():
    tool = FakeTool()
    tool.apply_result = OperationResult.fail("BEAD_APPLY_BLOCKED", "Choose a SPEC from the bead options first.")
    p, _, _, messenger = started(tool)

    assert p.on_apply() == 1
    assert messenger.shown[-1][0].message == "Choose a SPEC from the bead options first."


def test_a_failing_gesture_redraws_from_the_last_view():
    tool = FakeTool()
    p, _, view, _ = started(tool)
    builds = view.tree_builds
    tool.fail_next = True

    p.on_selection_changed()

    assert view.tree_builds == builds + 1  # the tree is rebuilt, not left empty


def test_a_failing_gesture_takes_the_previews_down_before_redrawing():
    tool = FakeTool()
    p, _, view, _ = started(tool)
    view.preview = True
    tool.fail_next = True

    p.on_spec_checked(A)

    assert ("discard_previews",) in tool.calls
    # The redraw shows the state before the click, with no row checked, and no preview for A is left up.
    assert view.tree is not None and all(r.state == UNCHECKED for r in view.tree)


def test_a_failed_open_is_shown_with_its_error_and_nothing_is_made_up():
    tool, view, messenger = FakeTool(), FakeView(), FakeMessenger()
    tool.fail_next = True  # open raises, as an AttributeError from a half-synced library did in NX
    p = BeadPresenter(tool, view, messenger)

    p.on_initialize()
    p.on_shown()
    p.on_selection_changed()

    assert [c[0] for c in tool.calls] == ["open"]  # nothing ran against the unread part
    assert view.summary == "" and view.tree is None  # no made-up "preferences could not be read" view
    result, _ = messenger.shown[-1]
    assert not result.ok and result.error_code == "BEAD_DIALOG_OPEN_FAILED"
    assert "RuntimeError: boom" in (result.message or "")
    assert p.on_apply() == 1
    assert ("apply",) not in [c[:1] for c in tool.calls]


def test_close_takes_the_preview_down():
    p, tool, _, _ = started()

    p.on_close()

    assert tool.closed
