"""Everything the Bead tool puts in front of a user, in one place to change.

`UiText` is the text that exists because of the dialog's layout: its title, block labels and the SPEC tree's columns.
`BeadText` is what the tool says: the selection list, the preferences label, the mode, why Apply is blocked, the
warnings and the Apply message. Code that shows a message takes `text: BeadText | None` and falls back to `DEFAULT`.
Messages about the shared sheet metal rules (SPEC validation, the Material Table, requirements) stay in
`banxopen.sheetmetal.SheetMetalText`, so every tool says those alike.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import ClassVar

from banxopen.sheetmetal import BeadOnBody, BeadSpecStatus

_PARA = "\n\n"


class UiText:
    DEFAULT: ClassVar[UiText]

    title = "Bead"

    select_curves = "Select Curves or Sketch"
    select_curves_tip = "One connected chain of curves per bead; draw a sketch on the fly if needed"

    def open_failed(self, detail: str) -> str:
        return (
            "The Bead dialog could not read this part, so it shows nothing and cannot Apply. Close it and report this "
            f"(the syslog has the full traceback).\n\nDetails: {detail}"
        )

    column_spec = "SPEC"
    column_radius = "R"
    column_width = "W"
    column_height = "H"
    column_die_radius = "P RAD"
    column_thickness = "t"


UiText.DEFAULT = UiText()


class BeadText:
    DEFAULT: ClassVar[BeadText]

    def bead_unidentified_reason(self, bead: BeadOnBody) -> str | None:
        """Why an unstamped bead's SPEC is not known, as a clause; None when it is known or the bead is stamped."""
        match bead.status:
            case BeadSpecStatus.GEOMETRY_UNREADABLE:
                return "its geometry could not be read"
            case BeadSpecStatus.AMBIGUOUS:
                # Named by workbook and SPEC: two workbooks of a Standard could carry the same SpecId.
                names = ", ".join(f"{c.workbook_name}/{c.spec_id}" for c in bead.candidates)
                return f"its geometry matches several SPECs ({names})"
            case BeadSpecStatus.UNMATCHED:
                return "its geometry matches no SPEC in any Standard"
            case _:
                return None

    preferences_unreadable_reason = "Preferences could not be read"

    preferences_not_material_table_reason = "Preference Entry is not in Material Table"

    preferences_no_material_reason = "Preference has no material"

    def preferences_material_not_in_table_reason(self, material: str) -> str:
        return f"material '{material}' is not in the sheet metal material standards file"

    def preferences_standard_not_listed_reason(self, standard: str) -> str:
        return f"Standard '{standard}' is not one the standards file lists"

    preferences_no_row_reason = "Preference has no row in the standards file"

    preference_state_not_material_table = "Preference Entry is not in Material Table"

    preference_state_no_material = "Preference has no material"

    def preference_state_not_in_table(self, material: str) -> str:
        return f"'{material}' (not in the standards file)"

    def preference_state_material(self, material: str) -> str:
        return f"'{material}'"

    preference_state_unreadable = "Preferences could not be read"

    def standards_unlistable(self, detail: str) -> str:
        return f"Could not list the Standards in the sheet metal material standards file: {detail}"

    def not_exactly_one_body(self, count: int) -> str:
        return f"This part has {count} sheet metal bodies; the Bead tool needs exactly one."

    def body_unreadable(self, body: str) -> str:
        return f"Could not read the sheet metal of body '{body}'."

    def preferences_unusable(self, problem: str) -> str:
        return (
            f"This part's Sheet Metal Preferences cannot be used: {problem}. "
            "Set them to a Material Table entry from the sheet metal material standards file in NX, then reopen the "
            "Bead dialog."
        )

    def no_spec_allowed_under_standard(self, standard: str, reason: str) -> str:
        return f"No bead SPEC is allowed under Standard '{standard}': {reason}."

    def cannot_be_one_bead(self, target: str, error: str | None) -> str:
        return f"'{target}' cannot be one bead: {error or ''}."

    def with_alternatives(self, blocking_message: str | None, alternatives: Iterable[str]) -> str:
        names = list(alternatives)
        tail = (
            f" Valid alternatives under this bead SPEC: {', '.join(names)}."
            if names
            else " No SPECs under this bead SPEC currently validate against this sheet metal."
        )
        return (blocking_message or "") + tail

    _refusal_fix = (
        "Edit those beads (Edit with Rollback) to rebuild them to another SPEC, or change the Sheet Metal Preferences "
        "in NX."
    )

    def edit_takes_one_chain(self, bead: str, chains: int) -> str:
        return (
            f"Bead '{bead}' is one bead, but the curves form {chains} separate chains. Keep one connected chain, and "
            "create the other beads as new ones."
        )

    def create_takes_one_chain(self, chains: int) -> str:
        return (
            f"One Apply creates one bead, but the curves form {chains} separate chains. Keep one connected chain in "
            "the curve block, Apply, then select the next one."
        )

    def uncovered_item(self, spec: str, bead: str, coverage: str) -> str:
        return f"SPEC {spec} (bead '{bead}') covers {coverage}"

    def thickness_not_covered(self, thickness: str, items: Iterable[str]) -> str:
        return (
            f"This sheet is {thickness} in thick, which the bead(s) already on this body are not driven for: "
            f"{', '.join(items)}. {self._refusal_fix}"
        )

    def refusing_item(self, bead: str, spec: str) -> str:
        return f"'{bead}' (SPEC {spec})"

    def grade_refused_by_beads(self, row: str, grade: str, thickness: str, items: Iterable[str]) -> str:
        return (
            f"Sheet metal material '{row}' (grade '{grade}') from the Sheet Metal Preferences is not allowed at "
            f"{thickness} in by the bead(s) already on this body: {', '.join(items)}. {self._refusal_fix}"
        )

    choose_spec_first = "Choose a SPEC from the bead options first."

    nothing_selected = "Nothing is selected to build. Select curves or a sketch."

    build_failed = "One or more beads failed — see the listing window for details. No changes were committed."

    bead_not_built = (
        "The bead could not be built: the BA Bead's update code (BeadCore) did not run, so nothing was created. "
        "Restart NX and try again; if it happens again, report it (the syslog has the error)."
    )

    def bead_update_failed(self, errors: Iterable[str]) -> str:
        return f"The bead was created but failed to update: {' '.join(errors)}"

    def bead_information(
        self,
        standard_id: str | None,
        spec_id: str | None,
        values: Mapping[str, tuple[str, str]],
        flipped: bool,
    ) -> str:
        """The custom feature's Information: its SPEC and each driving value as (formula, formatted value)."""
        lines = [
            "BA Bead",
            f"Standard: {standard_id or '(not stamped)'}",
            f"SPEC: {spec_id or '(not stamped)'}",
            *(f"{name}: {formula} = {value}" for name, (formula, value) in values.items()),
            f"Side: {'flipped' if flipped else 'section normal'}",
        ]
        return "\n".join(lines)

    def requirement_write_failed(self, detail: str | None) -> str:
        return (
            "The beads were built, but their requirements could not be brought up to date: "
            f"{detail or ''}{_PARA}They are brought up to date the next time the Bead tool opens."
        )

    def requirements_written_with_notes(self, notes: Iterable[str]) -> str:
        return f"The bead requirements were brought up to date.{_PARA}{chr(10).join(notes)}"

    def no_specs(self, bead_spec: str, reason: str) -> str:
        return f"Bead SPEC '{bead_spec}' offers no SPECs: {reason}."

    def no_row_matches(self, bead_spec: str, thickness: str, grade: str | None, covered: Iterable[str]) -> str:
        return (
            f"No row of bead SPEC '{bead_spec}' matches the Sheet Metal Preferences: thickness {thickness} in, grade "
            f"'{grade or ''}'.{_PARA}Thicknesses this bead SPEC covers: {', '.join(covered)} in."
            f"{_PARA}Change the Sheet Metal Preferences in NX, or choose another bead SPEC."
        )

    applied = "Bead(s) created/updated."

    def applied_with_notes(self, notes: Iterable[str]) -> str:
        return f"{self.applied}{_PARA}{chr(10).join(notes)}"

    no_bead_spec = "(none)"

    no_bead_spec_selected = "no bead SPEC is selected"

    def no_workbook_named(self, folder: str, bead_spec: str) -> str:
        return f"no workbook in '{folder}' is named for bead SPEC '{bead_spec}'"

    def workbook_lists_no_specs(self, bead_spec: str) -> str:
        return f"bead SPEC workbook:'{bead_spec}' lists no SPECs"

    def workbook_unreadable_reason(self, detail: str) -> str:
        return f"its bead SPEC workbook could not be read: {detail}"

    mode_begin = "Select curves or a sketch to begin."

    def mode_editing_bead(self, bead: str) -> str:
        return f"Editing bead '{bead}'."

    mode_choose_spec = "Choose a SPEC from the bead options."

    def mode_new(self, chains: int) -> str:
        return f"New bead(s): {chains} chain(s) selected."

    def mode_editing(self, beads: int) -> str:
        return f"Editing existing bead(s): {beads}."

    def mode_mixed(self, new: int, existing: int) -> str:
        return f"Mixed: {new} new, {existing} existing bead(s) to update."

    def selection_line(self, label: str, status: str) -> str:
        return f"{label} — {status}"

    def selection_error(self, error: str) -> str:
        return f"ERROR: {error}"

    def selection_unstamped_matched(self, spec: str) -> str:
        return f"Not created by this tool; geometry matches SPEC {spec} — Apply records it"

    def selection_unstamped_unmatched(self, reason: str | None) -> str:
        return f"WARNING: not created by this tool, {reason or ''} — choose a SPEC and Apply to update it"

    def selection_editing_via_pattern(self, spec: str | None) -> str:
        return f"Editing SPEC {spec or ''} (via pattern)"

    def selection_editing(self, spec: str | None) -> str:
        return f"Editing SPEC {spec or ''}"

    selection_new_bead = "New bead"

    def selection_unnamed(self, kind: str, journal_id: str) -> str:
        return f"{kind} {journal_id}"

    def selection_more_curves(self, count: int) -> str:
        return f" +{count} curve(s)"

    def selection_from_sketch(self, label: str, sketch: str) -> str:
        return f"{label} (from {sketch})"

    def selection_disambiguated(self, label: str, journal_id: str) -> str:
        return f"{label} [{journal_id}]"

    selection_not_among_body_beads = "it is not among the beads read from this part's body"

    def selection_crosses_beads(self, beads: Iterable[str]) -> str:
        return (
            f"its curves cross or touch bead(s) {', '.join(beads)} — curves that cross must be in one BA Bead: add "
            "them to that bead with Edit with Rollback"
        )

    def selection_curves_in_beads(self, beads: Iterable[str]) -> str:
        return (
            f"its curves already carry bead(s) {', '.join(beads)} — to change a bead, right-click it in the Part "
            "Navigator and use Edit with Rollback"
        )

    def preference_summary(self, state: str, thickness: str, grade: str | None, standard: str | None) -> str:
        tail = "" if grade is None else f", grade {grade} (Standard {standard or ''})"
        return f"Sheet Metal Preferences: {state}, t {thickness}{tail}"

    def preference_summary_unreadable(self, state: str) -> str:
        return f"Sheet Metal Preferences: {state}"

    def preference_summary_not_usable(self, summary: str, problem: str) -> str:
        return f"{summary}\nNot usable: {problem} — fix them in NX"

    def warning_body_has_no_material(self, body: str, physical_material: str) -> str:
        return (
            f"Body '{body}' has no physical material; the Sheet Metal Preferences name '{physical_material}'. This "
            "dialog does not assign materials."
        )

    def warning_body_material_differs(self, body: str, body_material: str, physical_material: str) -> str:
        return (
            f"Body '{body}' is '{body_material}', but the Sheet Metal Preferences name '{physical_material}'. This "
            "dialog does not change the material."
        )

    def warning_unmatched_selected(self, count: int) -> str:
        return (
            f"{count} selected bead(s) were not created by this tool and could not be matched to a SPEC (see the "
            "selection list). Choose a SPEC and Apply to update them to it; the SPEC is then recorded on the bead."
        )

    def warning_other_standards(self, standards: Iterable[str], standard: str) -> str:
        return (
            f"Selected bead(s) were built to Standard {', '.join(standards)}, not '{standard}'. Apply updates them to "
            "the chosen SPEC in this Standard."
        )

    def warning_unresolved_bead_specs(self, specs: Iterable[str]) -> str:
        return (
            f"SPEC {', '.join(specs)} could not be matched to one of this dialog's bead SPECs — the bead was stamped "
            "before the bead SPEC was recorded, and its SPEC id is no longer in exactly one workbook. Choose the bead "
            "SPEC yourself; Apply then records it."
        )

    def warning_preview_failed(self, label: str, reason: str) -> str:
        return f"NX cannot preview a bead on '{label}': {reason}"

    def warning_unknown_beads(self, beads: Iterable[str]) -> str:
        return (
            f"The SPEC of bead(s) {', '.join(beads)} on this body is not known, so they do not restrict the material. "
            "Select them and Apply to record a SPEC."
        )

    def warning_requirements_unreadable(self, errors: str) -> str:
        return f"This part's bead requirements could not be read: {errors}"

    def warning_requirement_refuses(self, requirement: str, grade: str, sheet: str, allowed: str) -> str:
        return (
            f"{requirement} does not allow '{grade}' at {sheet} in from the Sheet Metal Preferences (allowed: "
            f"{allowed}); its NX requirement check fails until its beads are selected and re-applied with a SPEC that "
            "allows it."
        )

    def warning_requirement_rebuild(self, requirement: str, built: str, sheet: str) -> str:
        return (
            f"Beads of {requirement} were built at {built} in, but the sheet is now {sheet} in — select them and Apply "
            "to rebuild their geometry at the current sheet."
        )

    def warning_requirement_workbook_changed(self, requirement: str, recorded: str) -> str:
        return (
            f"{requirement}: its workbook has changed since the beads were applied; the part still records "
            f"{recorded}. Re-apply the beads to bring the requirement up to date."
        )


BeadText.DEFAULT = BeadText()
