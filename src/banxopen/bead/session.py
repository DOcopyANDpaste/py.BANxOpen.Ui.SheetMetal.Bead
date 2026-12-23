"""The Bead dialog's NX session: reads the part and the selection, keeps the previews, and builds on Apply. Every
gesture returns a `BeadView` for the dialog to render; every decision is `logic.BeadToolLogic`'s. The dialog only reads
its blocks into `BeadControls` and writes the view back.

Each bead is a BA Bead custom feature (`feature`). The dialog is that custom feature's UI library: opened from the
menu it creates one BA Bead per Apply, on the curve block's Section; opened by Edit with Rollback it edits the one it
was opened on, whose own Section the curve block edits in place (Siemens' CompositeCurve sample)."""

# NX's Python stubs declare instance methods without `self`, type enum members as int and give collections no
# __iter__; these rules would only report those stub defects here. tests/test_imports.py imports this module, so a
# wrong import name still fails a test.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import NXOpen
import NXOpen.Features

from banxopen.bead import uf
from banxopen.bead.feature import create_block_section, destroy_section
from banxopen.bead.logic import BeadBody, BeadControls, BeadPart, BeadTarget, BeadToolLogic, BeadView, chain_error
from banxopen.bead.preview import BeadPreview, BeadPreviewService
from banxopen.bead.text import BeadText
from banxopen.foundation import CustomFeatureError, OperationResult
from banxopen.foundation.nx import (
    NxSessionContext,
    UndoScope,
    commit_custom_feature,
    create_custom_feature_data,
    expression_unlocked,
    find_expression,
    lock_expression,
    nx_error_detail,
    read_custom_attributes,
    write_custom_attributes,
)
from banxopen.sheetmetal import (
    BEAD_DOMAIN,
    NO_BEAD,
    BeadFeatureParameter,
    BeadSettings,
    BeadSpecRow,
    BeadSpecValidator,
    CurveEnds,
    SheetMetalCodes,
    StandardInfo,
    group_curve_chains,
    is_spec_data_failure,
    resolve_beads_on_body,
)
from banxopen.sheetmetal.nx import SheetMetalServices, inch_unit, read_body_profile
from banxopen.sheetmetal.nx_beads import (
    BEAD_SCHEMA,
    DIE_RADIUS,
    FLIPPED,
    HEIGHT,
    RADIUS,
    SECTION,
    BeadAttributes,
    Traceback,
    bead_curves,
    bead_section,
    feature_label,
    internal_bead,
    is_bead_feature,
    section_curves,
)

_log = logging.getLogger(__name__)


@dataclass(slots=True)
class _Line:
    item: SelectedItem
    traceback: Traceback
    target: BeadTarget


@dataclass(frozen=True, slots=True)
class BlockContents:
    """What the dialog's curve block should hold after lines were deleted."""

    curve_sections: tuple[NXOpen.TaggedObject, ...]


class BeadTool:
    """One dialog session. Gestures, in the order a dialog calls them: `open` (initialize), `selection_changed`
    (dialog shown, and every curve block update), `controls_changed` (bead SPEC radio, SPEC tree, direction, preview),
    `delete_lines`, `apply`, `close` (however the dialog closed). Requirements are written only outside the dialog:
    `sync_requirements` before it opens, `write_requirements` after it closed (README: "Requirements")."""

    def __init__(self, services: SheetMetalServices) -> None:
        """Use `create`."""
        self._services = services
        self._context: NxSessionContext = services.context
        self._text = BeadText.DEFAULT
        self._previewer = BeadPreviewService(self._context, services.bead_settings)
        self._beads = BeadCustomFeatureService(self._context, services.bead_settings, self._text)
        self._logic = BeadToolLogic(
            BeadSpecValidator.standard(services.text),  # the shared SPEC rules say it the shared way
            services.spec_lookup.find_all,
            self._load_specs,
            self._text,
        )
        self._standards: tuple[StandardInfo, ...] = ()
        self._part = BeadPart(None, None, None)
        self._body: NXOpen.Body | None = None
        self._edited: NXOpen.Features.CustomFeature | None = None
        self._lines: list[_Line] = []
        self._previews: list[BeadPreview] = []
        self._block_sections: list[NXOpen.Section] = []
        self._last_status: str | None = None
        self._applied: dict[tuple[str, str], BeadSpecRow] = {}

    @staticmethod
    def create(services: SheetMetalServices) -> BeadTool:
        return BeadTool(services)

    # ---- gestures ----

    def open(self, controls: BeadControls, edited: NXOpen.Features.CustomFeature | None = None) -> BeadView:
        """Reads the Standards and the part. `edited` is the BA Bead Edit with Rollback opened the dialog on
        (`edited_bead()`), None to create beads.

        Writes nothing: the dialog framework holds undo marks that a write would erase. Editing, NX has also rolled
        the model back to before the bead. The SPEC and the flip come from the bead."""
        self._edited = edited
        self._logic.editing = feature_label(edited) if edited is not None else None
        try:
            self._standards = tuple(self._services.spec_cache.list_standards())
        except Exception as ex:
            if not is_spec_data_failure(ex) and not isinstance(ex, RuntimeError):
                raise
            _log.warning(self._text.standards_unlistable(str(ex)))
        self._read_part()
        if edited is not None:
            controls = self._as_edited(edited, controls)
        return self._view(controls, selection_changed=edited is not None, notify=True)

    def _as_edited(self, edited: NXOpen.Features.CustomFeature, controls: BeadControls) -> BeadControls:
        """The edited bead's SPEC (for the logic to pre-fill the radio and the row) and its flip. Read only."""
        stamp = BeadAttributes.read_stamp(edited)
        if stamp.found and stamp.standard_id is not None and stamp.spec_id is not None:
            self._logic.edited_spec = (stamp.standard_id, stamp.spec_id, stamp.bead_spec)
        try:
            flipped = bool(read_custom_attributes(edited, BEAD_SCHEMA)[FLIPPED])
        except (NXOpen.NXException, CustomFeatureError) as ex:
            _log.warning("The flip of bead '%s' could not be read; it shows unflipped: %s", feature_label(edited), ex)
            return controls
        return dataclasses.replace(controls, flipped=flipped)

    @property
    def is_editing(self) -> bool:
        return self._edited is not None

    def initial_curve_sections(self) -> tuple[NXOpen.TaggedObject, ...]:
        """What the curve block starts with, as Siemens' CompositeCurve dialog sets its section block in initialize:
        creating, a new empty Section for the block to fill (`empty_curve_sections`); editing, the edited bead's own
        stored Section, evaluated first, for the block to edit in place. Cancel is then NX's own rollback. The bead's
        Section is the feature's: it is never destroyed here. Raises NXException when the bead cannot be read."""
        edited = self._edited
        if edited is None:
            return self.empty_curve_sections()
        section = bead_section(edited)
        if section is None:
            _log.error("Bead '%s' stores no Section; its curves cannot be shown.", feature_label(edited))
            return ()
        curves = section_curves(section)  # EvaluateAndAskOutputEntities, as the sample does before handing it over
        if not curves:
            _log.error("The Section of bead '%s' gives no curves.", feature_label(edited))
        return (section,)

    def empty_curve_sections(self) -> tuple[NXOpen.TaggedObject, ...]:
        """A new empty Section for the curve block to fill: on open when creating, after Clear Selection, after a line
        is deleted and after a bead was created (its Section is the bead's now). Destroyed on `close` unless a bead took
        it."""
        section = create_block_section(self._context.work_part)
        self._block_sections.append(section)
        return (section,)

    def selection_changed(
        self, curve_block_objects: Sequence[NXOpen.NXObject], controls: BeadControls, *, notify: bool = False
    ) -> BeadView:
        """Pass what the curve block holds, as it holds it. Also after a sketch drawn on the fly in the curve block is
        finished or cancelled: the previews go first, since their builders must not outlive curves the sketch task
        rolled back, and objects the rollback deleted are left out (the block can still hand them out)."""
        self._close_previews()
        curves = self._not_deleted(curve_block_objects, "curve block")
        self._trace(expand_selection(self._context, curves))
        return self._view(controls, selection_changed=True, notify=notify)

    def controls_changed(self, controls: BeadControls, *, bead_spec_changed: bool = False) -> BeadView:
        return self._view(controls, notify=bead_spec_changed)

    def delete_lines(self, indices: Sequence[int]) -> BlockContents:
        """The selection list's delete button: the curve block starts over on a new empty Section. A bead stores the
        Section the block filled, so the remaining chains are not rebuilt in code; single curves are deselected in the
        block itself. Set the block from the result, then call `selection_changed`."""
        _log.debug("Selection list: line(s) %s deleted; the curve block starts over.", list(indices))
        self._close_previews()
        return BlockContents(self.empty_curve_sections())

    def apply(self, controls: BeadControls) -> OperationResult[str]:
        """Creates one BA Bead on the curve block's Section (one chain), or edits the one being edited, to the picked
        SPEC, and names and stamps it, in one undo mark: a failure takes it back. Its requirement is written when the
        dialog has closed (`write_requirements`). The material and the preferences are never touched. On success the
        value is the message to show.

        Afterwards: in create mode, give the curve block `empty_curve_sections` (its Section is the bead's now) and call
        `selection_changed`; in edit mode, re-render with `selection_changed`."""
        blocker = self._logic.apply_blocker(self._part, self._targets(), controls)
        spec = controls.picked_spec
        if blocker is not None or spec is None or self._part.body is None:
            return OperationResult.fail(SheetMetalCodes.BEAD_APPLY_BLOCKED, blocker or self._text.choose_spec_first)

        self._close_previews()  # their builders are open on the same curves
        with UndoScope(self._context.session, "Create/Update Bead") as undo:
            if not self._build_beads(spec, controls):
                return OperationResult.fail(SheetMetalCodes.BEAD_CREATE_FAILED, self._text.build_failed)
            undo.commit()
        self._applied[(spec.standard_id, spec.spec_id)] = spec

        # The beads own their Sections now: `close` must not destroy them.
        taken = {line.item.section.Tag for line in self._lines}
        self._block_sections = [s for s in self._block_sections if s.Tag not in taken]
        if self._edited is None:
            self._lines = []  # built: the dialog gives the block a new empty Section
        self._read_part()
        self._logic.reload_specs()
        return OperationResult.success(self._text.applied)

    def discard_previews(self) -> None:
        """Takes every preview down. For a dialog that failed half-way through a gesture and redraws an earlier state:
        a preview left up would show a bead for a SPEC the dialog no longer has picked."""
        self._close_previews()

    def close(self) -> None:
        """Removes any live preview and the empty Sections handed to the curve block that no bead took."""
        self._close_previews()
        for section in self._block_sections:
            destroy_section(self._context, section)
        self._block_sections.clear()

    # ---- the part ----

    def _read_part(self) -> None:
        services, text = self._services, self._text
        read = services.preferences.read_for_part()
        if read.preference is None:
            _log.warning("Could not read this part's Sheet Metal Preferences: %s.", read.read_error)
        self._body = None
        bodies = services.preferences.sheet_metal_bodies()
        part = BeadPart(read.preference, None, None, standards=self._standards)
        if len(bodies) != 1:
            self._part = dataclasses.replace(part, body_error=text.not_exactly_one_body(len(bodies)))
            _log.error(self._part.body_error)
            return
        profile = read_body_profile(self._context, services.preferences, bodies[0], services.text)
        if not profile.ok or profile.value is None:
            self._part = dataclasses.replace(part, body_error=profile.message or text.body_unreadable(bodies[0].Name))
            _log.error(self._part.body_error)
            return

        p = profile.value
        self._body = bodies[0]
        inventory = services.inventory.read(p.body_id)
        if inventory.read_error is not None:
            _log.warning(
                "The beads on this body could not be read, so they do not restrict the material: %s",
                inventory.read_error,
            )
            beads = ()
        else:
            beads = resolve_beads_on_body(inventory, services.spec_lookup, services.bead_settings)
        requirements, errors = services.requirement_reader.read_all()
        self._part = BeadPart(
            p.preference,
            BeadBody(p.body_id, p.name, p.thickness, p.physical_material),
            None,
            beads,
            tuple(r for r in requirements if r.domain == BEAD_DOMAIN and r.is_in_use),
            tuple(errors),
            self._standards,
        )

    def sync_requirements(self) -> None:
        """Before a create-mode dialog opens: brings the bead requirements up to date with the part's beads (beads
        undone or deleted since). Writes only on a difference. No undo mark: NX clears the undo list on any requirement
        write anyway."""
        self._read_part()
        body = self._part.body
        if body is None:
            return
        try:
            sync = self._services.requirements.sync_beads(body.body_id)
        except NXOpen.NXException as ex:
            _log.error("Bringing the bead requirements up to date failed: %s", nx_error_detail(ex))
            return
        if not sync.ok:
            _log.warning("The bead requirements could not be brought up to date: %s", sync.message)
        elif sync.value is not None and sync.value.changed:
            _log.info("The bead requirements were brought up to date with the beads in this part.")

    def write_requirements(self) -> OperationResult[None]:
        """After the dialog closed (README: "Requirements"): rewrites the requirements of the SPECs applied, which take
        the applied rows. Editing with nothing applied (Cancel), syncs them, which writes only on a difference. The
        message, if any, is for the user: a failure, or notes."""
        body = self._part.body
        if body is None or (self._edited is None and not self._applied):
            return OperationResult.success()
        try:
            if self._applied:
                refreshed = self._services.requirements.refresh_beads(body.body_id, dict(self._applied))
                failure = None if refreshed.ok else refreshed.message or ""
                notes = refreshed.value or ()
            else:
                synced = self._services.requirements.sync_beads(body.body_id)
                failure = None if synced.ok else synced.message or ""
                notes = synced.value.notes if synced.value is not None else ()
        except NXOpen.NXException as ex:
            failure, notes = nx_error_detail(ex), ()
        self._applied.clear()
        if failure is not None:
            _log.error("The bead requirements could not be brought up to date: %s", failure)
            return OperationResult.fail(
                SheetMetalCodes.REQUIREMENT_REFRESH_FAILED, self._text.requirement_write_failed(failure)
            )
        return OperationResult.success(message=self._text.requirements_written_with_notes(notes) if notes else None)

    def _load_specs(self, standard: StandardInfo, bead_spec: str) -> tuple[tuple[BeadSpecRow, ...], str | None]:
        text = self._text
        cache = self._services.spec_cache
        try:
            rows = cache.get_specs(standard, bead_spec)
            if rows:
                return rows, None
            if cache.find_workbook(standard, bead_spec) is None:
                return (), text.no_workbook_named(standard.bead_spec_folder, bead_spec)
            return (), text.workbook_lists_no_specs(bead_spec)
        except Exception as ex:
            if not is_spec_data_failure(ex):
                raise
            return (), text.workbook_unreadable_reason(str(ex))

    # ---- the selection ----

    def _trace(self, items: Sequence[SelectedItem]) -> None:
        other_beads = self._other_ba_beads() if items else []
        self._lines = [self._line_for(item, other_beads) for item in items]

    def _other_ba_beads(self) -> list[tuple[NXOpen.Features.CustomFeature, list[NXOpen.NXObject]]]:
        """Every BA Bead in the part but the edited one, with the curves it is built on. A bead whose curves cannot be
        read is left out with a warning: it then cannot block a crossing, and NX's own update says what is wrong."""
        edited = self._edited
        beads: list[tuple[NXOpen.Features.CustomFeature, list[NXOpen.NXObject]]] = []
        for feature in self._context.work_part.Features:
            if not is_bead_feature(feature) or (edited is not None and feature.Tag == edited.Tag):
                continue
            try:
                beads.append((feature, bead_curves(feature)))
            except NXOpen.NXException as ex:
                _log.warning(
                    "Could not read the curves of BA Bead '%s', so a crossing with it is not checked: %s",
                    feature_label(feature),
                    nx_error_detail(ex),
                )
        return beads

    def _crossed_beads(
        self,
        curves: Sequence[NXOpen.NXObject],
        other_beads: Sequence[tuple[NXOpen.Features.CustomFeature, list[NXOpen.NXObject]]],
        skip: set[str],
    ) -> list[str]:
        """The labels of the other BA Beads whose curves the chain crosses or touches. NX forms a junction only between
        the curves of one bead."""
        tolerance = self._context.work_part.Preferences.Modeling.DistanceToleranceData
        crossed: list[str] = []
        for feature, bead_curve_list in other_beads:
            if str(feature.Tag) in skip:
                continue
            if any(
                _curves_touch(self._context, picked, theirs, tolerance)
                for picked in curves
                for theirs in bead_curve_list
            ):
                crossed.append(feature_label(feature))
        return crossed

    def _line_for(
        self,
        item: SelectedItem,
        other_beads: Sequence[tuple[NXOpen.Features.CustomFeature, list[NXOpen.NXObject]]] = (),
    ) -> _Line:
        """A chain is a new bead, or in edit mode the edited bead's curves. Curves another bead is built on make the
        line an error: that bead is changed with its own Edit with Rollback. So do curves that cross or touch another
        BA Bead's: crossing curves belong in one BA Bead."""
        edited = self._edited
        others: dict[str, NXOpen.Features.Feature] = {}
        for curve in item.curves:
            bead = self._services.traceback.trace(curve).existing_feature
            if bead is not None and (edited is None or bead.Tag != edited.Tag):
                others.setdefault(str(bead.Tag), bead)
        crossed = [] if others else self._crossed_beads(item.curves, other_beads, set(others))
        error = chain_error([feature_label(b) for b in others.values()], self._text, crossed)
        trace = Traceback(edited, BeadAttributes.read_stamp(edited)) if edited is not None else Traceback(None, NO_BEAD)

        key = f"F:{edited.Tag}" if edited is not None else "C:" + ",".join(sorted(str(c.Tag) for c in item.curves))
        target = BeadTarget(
            key,
            self._label(item),
            item.curves[0].JournalIdentifier,
            trace.result,
            str(edited.Tag) if edited is not None else None,
            error,
        )
        if target.is_unstamped and edited is not None:
            # An unstamped bead was identified from its geometry when the part was read.
            on_body = next((b for b in self._part.beads if b.feature_key == str(edited.Tag)), None)
            target = dataclasses.replace(
                target,
                matched_spec=on_body.spec_family[0] if on_body is not None and on_body.spec_family else None,
                unmatched_reason=(
                    self._text.selection_not_among_body_beads
                    if on_body is None
                    else self._text.bead_unidentified_reason(on_body)
                ),
            )
        return _Line(item, trace, target)

    def _label(self, item: SelectedItem) -> str:
        text = self._text
        first = item.curves[0]
        label = first.Name or text.selection_unnamed(type(first).__name__, first.JournalIdentifier)
        if len(item.curves) > 1:
            label += text.selection_more_curves(len(item.curves) - 1)
        sketch = item.from_sketch
        return label if sketch is None else text.selection_from_sketch(label, sketch.Name or sketch.JournalIdentifier)

    def _not_deleted(self, objects: Sequence[NXOpen.NXObject], block: str) -> list[NXOpen.NXObject]:
        kept: list[NXOpen.NXObject] = []
        dropped: list[str] = []
        for obj in objects:
            if uf.is_deleted(self._context.uf, obj.Tag):
                dropped.append(f"{type(obj).__name__} tag {obj.Tag}")
            else:
                kept.append(obj)
        if dropped:
            _log.warning(
                "%s: %d selected object(s) no longer exist (e.g. a cancelled sketch) and were left out: %s.",
                block,
                len(dropped),
                ", ".join(dropped),
            )
        return kept

    def _targets(self) -> list[BeadTarget]:
        return [line.target for line in self._lines]

    # ---- rendering ----

    def _view(self, controls: BeadControls, *, selection_changed: bool = False, notify: bool = False) -> BeadView:
        view = self._logic.view(
            self._part, self._targets(), controls, selection_changed=selection_changed, notify=notify
        )
        failed = self._refresh_preview(view)
        if failed:
            warnings = " ".join(w for w in (view.warnings, *failed) if w)
            view = dataclasses.replace(view, warnings=warnings)
        view = dataclasses.replace(view, direction=self._direction())
        self._log(view)
        return view

    def _direction(self) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
        first = next((line for line in self._lines if line.target.chain_error is None), None)
        if first is None or self._body is None:
            return None
        return find_direction(self._context, first.item.curves, self._body)

    def _refresh_preview(self, view: BeadView) -> list[str]:
        """With Show Preview on and nothing blocking, previews every bead Apply would build. Returns a warning for each
        bead that could not be previewed, with NX's reason (e.g. curves NX cannot bead, such as a sharp corner), which
        the dialog shows: an absent preview alone would not say why."""
        self._close_previews()
        controls = view.controls
        spec = controls.picked_spec
        if not controls.preview_on or not self._lines:
            return []
        if view.blocking is not None or spec is None or self._part.row is None:
            _log.debug("Preview: not shown — %s", view.blocking or "choose a SPEC first")
            return []
        failed: list[str] = []
        for line in self._lines:
            preview = self._previewer.open_preview(line.item.section, spec, controls.flipped)
            if preview.ok and preview.value is not None:
                self._previews.append(preview.value)
            else:
                _log.warning("Preview of '%s' not shown: %s", line.target.label, preview.message)
                failed.append(self._text.warning_preview_failed(line.target.label, preview.message or ""))
        return failed

    def _close_previews(self) -> None:
        for preview in self._previews:
            preview.close()
        self._previews.clear()

    def _log(self, view: BeadView) -> None:
        """Only when something changed: an unchanged block on every click would bury the line that did change."""
        fingerprint = f"{view.status}|{view.blocking}|{view.warnings}"
        if fingerprint == self._last_status:
            return
        self._last_status = fingerprint
        _log.debug(view.status)
        if view.warnings:
            _log.warning(view.warnings)
        if view.blocking:
            _log.warning("Blocking: %s", view.blocking)

    def _build_beads(self, spec: BeadSpecRow, controls: BeadControls) -> bool:
        """False when any bead failed; each failure is logged, and the caller's undo mark takes back the rest."""
        bead_spec = self._logic.stamped_bead_spec(controls, spec)
        edited = self._edited
        all_built = True
        for line in self._lines:
            if edited is None:
                result = self._beads.create(line.item, spec, controls.flipped)
            else:
                result = self._beads.edit(edited, line.item, spec, controls.flipped)
            if not result.ok or result.value is None:
                all_built = False
                _log.error(
                    "Bead %s failed for '%s': %s",
                    "create" if edited is None else "edit",
                    line.target.label,
                    result.message,
                )
                continue
            # Named before it is stamped: the namer reads the previous SPEC id the stamp overwrites.
            apply_spec_name(result.value, spec.spec_id)
            BeadAttributes.stamp(result.value, spec.standard_id, bead_spec, spec.spec_id, is_new=edited is None)
        return all_built


# ---- Apply: the BA Bead and the SPEC's shared expressions ----


class BeadCustomFeatureService:
    """Creates or edits one BA Bead from the dialog. Run inside the caller's undo mark: a failure leaves partial work
    (expressions, a Section) for that mark to take back."""

    def __init__(self, context: NxSessionContext, settings: BeadSettings, text: BeadText) -> None:
        self._context = context
        self._settings = settings
        self._text = text

    def create(
        self, item: SelectedItem, spec: BeadSpecRow, flipped: bool
    ) -> OperationResult[NXOpen.Features.CustomFeature]:
        """Stores the curve block's own Section (`item.section`) as the BA Bead's input, as Siemens' CompositeCurve
        dialog stores its section block's Section."""
        part = self._context.work_part
        try:
            formulas = self._formulas(spec)
            data = create_custom_feature_data(
                part,
                BEAD_SCHEMA,
                {SECTION: item.section, FLIPPED: flipped, **formulas},
            )
        except NXOpen.NXException as ex:
            _log.error("The BA Bead's data could not be created: %s", nx_error_detail(ex))
            return OperationResult.fail(SheetMetalCodes.BEAD_CREATE_FAILED, nx_error_detail(ex))
        return self._checked(commit_custom_feature(part, None, data))

    def edit(
        self,
        custom_feature: NXOpen.Features.CustomFeature,
        item: SelectedItem,
        spec: BeadSpecRow,
        flipped: bool,
    ) -> OperationResult[NXOpen.Features.CustomFeature]:
        """Writes the edited feature's own data in place (flip and SPEC formulas), as Siemens' BlockAndCylinder sample
        does, then commits the edit. The curve block edited the bead's own Section in place, so it is written only when
        the block holds another one (after Clear Selection or a deleted line gave it a new Section)."""
        part = self._context.work_part
        try:
            formulas = self._formulas(spec)
            values: dict[str, object] = {FLIPPED: flipped, **formulas}
            stored = bead_section(custom_feature)
            if stored is None or stored.Tag != item.section.Tag:
                values[SECTION] = item.section
            write_custom_attributes(custom_feature, BEAD_SCHEMA, values)
        except NXOpen.NXException as ex:
            _log.error(
                "The BA Bead '%s' could not be edited: %s", custom_feature.JournalIdentifier, nx_error_detail(ex)
            )
            return OperationResult.fail(SheetMetalCodes.BEAD_CREATE_FAILED, nx_error_detail(ex))
        return self._checked(commit_custom_feature(part, custom_feature))

    def _formulas(self, spec: BeadSpecRow) -> dict[str, str]:
        """Before any builder opens: the dialog never edits expressions with a builder open."""
        expressions = spec_expressions_for(self._context, self._settings, spec)
        return {
            HEIGHT: expressions.depth.Name,
            RADIUS: expressions.radius.Name,
            DIE_RADIUS: expressions.die_radius.Name,
        }

    def _checked(
        self, committed: OperationResult[NXOpen.Features.CustomFeature]
    ) -> OperationResult[NXOpen.Features.CustomFeature]:
        """A committed feature whose update failed is a failure too: its callbacks logged why on the feature. So is one
        that owns no native Bead: its core library did not run (it failed to load, or is not registered), and NX
        commits the custom feature anyway, with nothing logged on it."""
        feature = committed.value
        if not committed.ok or feature is None:
            return committed
        if internal_bead(feature) is None:
            _log.error(
                "BA Bead %s was committed without its native Bead: the BA Bead core library (BeadCore.py) did not run. "
                "Look for its import error further up the syslog.",
                feature.JournalIdentifier,
            )
            return OperationResult.fail(SheetMetalCodes.BEAD_CREATE_FAILED, self._text.bead_not_built)
        errors = list(feature.GetFeatureErrorMessages())
        if errors:
            _log.error("BA Bead %s failed to update: %s", feature.JournalIdentifier, " ".join(errors))
            return OperationResult.fail(SheetMetalCodes.BEAD_CREATE_FAILED, self._text.bead_update_failed(errors))
        return committed


def apply_spec_name(feature: NXOpen.Features.Feature, spec_id: str) -> bool:
    """Puts the SPEC in front of the feature's own name ("B1005010-2_BEAD(12)"), replacing a prefix this wrote for a
    previous SPEC (read off the stamp, so call it BEFORE `BeadAttributes.stamp`). Cosmetic: a refused rename is logged,
    never a reason to fail the bead."""
    try:
        current = feature.GetFeatureName()
    except NXOpen.NXException as ex:
        _log.warning("Could not read a bead's name to put SPEC %s in front of it: %s", spec_id, nx_error_detail(ex))
        return False
    try:
        previous = BeadAttributes.read(feature, BeadAttributes.SPEC_ID)
    except NXOpen.NXException:
        previous = None
    base = current
    if previous and current.upper().startswith(f"{previous}_".upper()):
        base = current[len(previous) + 1 :]
    name = f"{spec_id}_{base}"
    if name == current:
        return True
    try:
        feature.SetName(name)
        return True
    except NXOpen.NXException as ex:
        _log.warning(
            "Could not rename bead '%s' to '%s': %s. The bead itself is built and stamped with SPEC %s.",
            current,
            name,
            nx_error_detail(ex),
            spec_id,
        )
        return False


@dataclass(frozen=True, slots=True)
class SpecExpressions:
    depth: NXOpen.Expression
    radius: NXOpen.Expression
    die_radius: NXOpen.Expression


def _token(value: str) -> str:
    """Punctuation becomes '_', so B1005010-3 and B10050103 stay distinct."""
    return "".join(c if c.isascii() and c.isalnum() else "_" for c in value)


def _sanitize(value: str) -> str:
    """The naming before the Standard was dropped: punctuation removed."""
    return "".join(c for c in value if c.isalnum())


def ensure_spec_expressions(
    context: NxSessionContext, standard_id: str, spec_id: str, depth: float, radius: float, die_radius: float
) -> SpecExpressions:
    """One named user expression per SPEC value, `Bead_<SPEC>_Depth/_Radius/_DieRadius`, shared by every bead on the
    SPEC. Expressions an earlier version named `Bead_<Standard>_<SPEC>_*` are renamed in place, so beads bound to
    them keep their link. Locked against hand edits: a value typed over would put every bead on the SPEC off-spec."""
    unit = inch_unit(context.work_part)  # SPEC values are inches whatever the part's units; NX converts on use
    prefix, legacy = f"Bead_{_token(spec_id)}", f"Bead_{_sanitize(standard_id)}_{_sanitize(spec_id)}"
    return SpecExpressions(
        _ensure_named(context, f"{prefix}_Depth", f"{legacy}_Depth", depth, unit),
        _ensure_named(context, f"{prefix}_Radius", f"{legacy}_Radius", radius, unit),
        _ensure_named(context, f"{prefix}_DieRadius", f"{legacy}_DieRadius", die_radius, unit),
    )


def spec_expressions_for(context: NxSessionContext, settings: BeadSettings, spec: BeadSpecRow) -> SpecExpressions:
    """`ensure_spec_expressions` with the SPEC's values, through the bead settings' column mapping (the same mapping
    that identifies an unstamped bead, so what is written and what is later recognised cannot disagree)."""
    value = settings.spec_value_for
    return ensure_spec_expressions(
        context,
        spec.standard_id,
        spec.spec_id,
        value(spec, BeadFeatureParameter.HEIGHT),
        value(spec, BeadFeatureParameter.RADIUS),
        value(spec, BeadFeatureParameter.DIE_RADIUS),
    )


def _ensure_named(context: NxSessionContext, name: str, legacy_name: str, value: float, unit: Any) -> NXOpen.Expression:
    expressions = context.work_part.Expressions
    formula = repr(value)
    existing = find_expression(context.work_part, name)
    if existing is None and (legacy := find_expression(context.work_part, legacy_name)) is not None:
        with expression_unlocked(legacy):
            expressions.Rename(legacy, name)  # NX carries the rename into every formula that references it
        _log.debug("Expression '%s' renamed to '%s'.", legacy_name, name)
        existing = legacy
    if existing is not None:
        with expression_unlocked(existing):
            expressions.EditExpressionWithUnits(existing, unit, formula)
        lock_expression(existing)  # also locks one created before locking was introduced
        return existing
    created = expressions.CreateNumberExpression(f"{name}={formula}", unit)
    lock_expression(created)
    return created


# ---- The selection: chains of curves, and where the direction arrow goes ----


def find_direction(
    context: NxSessionContext, chain: Sequence[NXOpen.NXObject], body: NXOpen.Body
) -> tuple[uf.Point, uf.Point] | None:
    """Where the direction arrow goes: the start of the chain's first curve, along the normal of the body face it lies
    on. Only places the arrow; every failure hides it rather than stopping the dialog."""
    try:
        if not chain:
            return None
        point = uf.curve_point(context.uf, chain[0].Tag, 0.0)
        normal = uf.nearest_face_normal(context.uf, [f.Tag for f in body.GetFaces()], point)
        return (point, normal) if normal is not None else None
    except (NXOpen.NXException, TypeError, IndexError, ValueError) as ex:
        _log.warning("Could not place the direction arrow: %s", ex)
        return None


@dataclass(frozen=True, slots=True)
class SelectedItem:
    """One chain of curves: one bead to build, on `section`, the curve block's Section the chain came from (what the
    BA Bead stores)."""

    curves: tuple[NXOpen.NXObject, ...]
    from_sketch: NXOpen.Sketch | None
    section: NXOpen.Section


def expand_selection(
    context: NxSessionContext, curve_block_objects: Sequence[NXOpen.NXObject]
) -> tuple[SelectedItem, ...]:
    """The curve block (Sections) split into connected chains, one bead each. In selection order, no chain twice.
    What cannot be built from is left out and traced."""
    items: list[SelectedItem] = []
    seen_chains: set[tuple[str, ...]] = set()
    sketch_of_curve: dict[str, NXOpen.Sketch] | None = None
    for obj in curve_block_objects:
        if not isinstance(obj, NXOpen.Section):
            _log.debug("Left out (not a curve section): %s", obj.JournalIdentifier)
            continue
        curves = section_curves(obj)
        if not curves:
            _log.debug("Section %s: no curves", obj.JournalIdentifier)
            continue
        for chain in _split_into_chains(context, curves):
            key = tuple(sorted(str(c.Tag) for c in chain))
            if key in seen_chains:
                continue
            seen_chains.add(key)
            if sketch_of_curve is None:
                sketch_of_curve = _sketch_of_every_curve(context)
            items.append(SelectedItem(tuple(chain), _sketch_holding_all(chain, sketch_of_curve), obj))
    return tuple(items)


def _split_into_chains(context: NxSessionContext, curves: Sequence[NXOpen.NXObject]) -> list[list[NXOpen.NXObject]]:
    """By contact at the part's distance tolerance: curves meeting at their ends, in a T or crossing are one chain, as
    NX's own bead takes them (whether NX can form that bead, e.g. at a sharp corner, its builder says). A curve whose
    ends cannot be read stays a chain of its own: the user picked it, and the builder then says why it cannot be
    used."""
    if len(curves) == 1:
        return [list(curves)]
    ends: list[CurveEnds] = []
    unreadable: list[NXOpen.NXObject] = []
    for i, curve in enumerate(curves):
        try:
            ends.append(
                CurveEnds(i, uf.curve_point(context.uf, curve.Tag, 0.0), uf.curve_point(context.uf, curve.Tag, 1.0))
            )
        except (NXOpen.NXException, TypeError, IndexError) as ex:
            _log.warning("Could not read the end points of '%s': %s", curve.JournalIdentifier, ex)
            unreadable.append(curve)
    tolerance = context.work_part.Preferences.Modeling.DistanceToleranceData
    readable = [curves[e.id] for e in ends]

    def meet_partway(i: int, j: int) -> bool:
        return _curves_touch(context, readable[i], readable[j], tolerance)

    chains = [[curves[i] for i in chain] for chain in group_curve_chains(ends, tolerance, meet_partway)]
    return chains + [[c] for c in unreadable]


def _curves_touch(context: NxSessionContext, a: NXOpen.NXObject, b: NXOpen.NXObject, tolerance: float) -> bool:
    """Whether two curves meet anywhere: a T, a cross, or touching ends. When NX cannot say, they are taken as apart
    and a warning names them: the dialog then lists them as separate chains, which blocks Apply visibly."""
    try:
        return uf.curves_touch(context.uf, a.Tag, b.Tag, tolerance)
    except (NXOpen.NXException, TypeError, IndexError, ValueError) as ex:
        _log.warning(
            "Could not measure whether '%s' and '%s' meet; they are treated as separate chains: %s",
            a.JournalIdentifier,
            b.JournalIdentifier,
            ex,
        )
        return False


def _sketch_of_every_curve(context: NxSessionContext) -> dict[str, NXOpen.Sketch]:
    owners: dict[str, NXOpen.Sketch] = {}
    for sketch in context.work_part.Sketches:
        try:
            for geometry in sketch.GetAllGeometry():
                owners[str(geometry.Tag)] = sketch
        except NXOpen.NXException:
            pass  # a sketch that cannot be read names no chain
    return owners


def _sketch_holding_all(chain: Sequence[NXOpen.NXObject], owners: dict[str, NXOpen.Sketch]) -> NXOpen.Sketch | None:
    sketch: NXOpen.Sketch | None = None
    for curve in chain:
        owner = owners.get(str(curve.Tag))
        if owner is None or (sketch is not None and sketch.Tag != owner.Tag):
            return None
        sketch = owner
    return sketch
