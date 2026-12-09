"""Every block ID of BLOCKUI_BEAD.dlx and every block read and write. When the Styler renames a block, only this file
changes. Implements the presenter's `View`, and turns the SPEC tree's checkbox and the selection list's delete button
(whose events do not reach update_cb) into presenter calls. Beads are picked only as curves: an existing bead is
changed through Edit with Rollback."""

# NX 2412's Python stubs declare instance methods without `self`, type enum members as int and give collections
# no __iter__; these rules would only report those stub defects here. Everything else is still checked.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Sequence
from typing import Any

import NXOpen
import NXOpen.BlockStyler

from banxopen.bead.logic import SpecPreview
from banxopen.bead.presenter import BeadPresenter, Column, Direction, same_spec
from banxopen.bead.text import UiText
from banxopen.foundation.nx import NxDialogText
from banxopen.foundation.ui import CHECKED, UNCHECKED, NxMessenger, TreeBinding, TreeRow, TreeUnavailableError
from banxopen.sheetmetal import BeadSpecRow

_log = logging.getLogger(__name__)

# ---- Block IDs, verbatim from BLOCKUI_BEAD.dlx (see docs/bead-dialog-blocks.md) ----
CURVES = "super_section0"
OBSOLETE_BEAD_FEATURES = "selection0"
"""The old "Select Bead Feature" block. A bead is now changed through Edit with Rollback, so the block is hidden until
it is removed from BLOCKUI_BEAD.dlx in the Styler (then delete this constant and `_hide_obsolete_feature_block`)."""
CLEAR_BUTTON = "btn_ClearAll"
SELECTION_LIST = "list_SelectedObjects"
PREFERENCE_LABEL = "label_currentPref"
BEAD_SPEC_ENUM = "enum_BABead"
SPEC_TREE = "BeadOptions"
RADIUS = "double_R"
WIDTH = "double_W"
HEIGHT = "double_H"
DIE_RADIUS = "double_PRAD"
DIRECTION = "direction0"
PREVIEW_TOGGLE = "togglePreview"
BEAD_IMAGE = "BeadImage"
"""A label whose balloon tooltip shows the bead illustration (it replaced the old drawing area)."""

BEAD_IMAGE_FILE = "BeadIllustration.bmp"
"""The illustration, static for now: one image for every SPEC. Deployed beside BLOCKUI_BEAD.dlx in `application\\`,
where NX finds it by name as it finds the .dlx."""


class BeadDialogView:
    def __init__(self, dialog: NXOpen.BlockStyler.BlockDialog, text: UiText) -> None:
        """Construct from initialize_cb, which is where the blocks exist. A Reset re-runs initialize_cb, so this is
        built again then, with the tree not ready until the dialog is shown."""
        self._top = dialog.TopBlock
        self._text = text
        self._shown = False
        self._curves = self._find(CURVES)
        self._list = self._find(SELECTION_LIST)
        self._preference_label = self._find(PREFERENCE_LABEL)
        self._bead_spec = self._find(BEAD_SPEC_ENUM)
        self._tree = self._find(SPEC_TREE)
        self._doubles = [self._find(i) for i in (RADIUS, WIDTH, HEIGHT, DIE_RADIUS)]
        self._direction = self._find(DIRECTION)
        self._preview = self._find(PREVIEW_TOGGLE)
        self._bead_image = self._find(BEAD_IMAGE)
        self._specs: TreeBinding[BeadSpecRow] | None = TreeBinding(self._tree) if self._tree is not None else None
        self._last_specs: tuple[Sequence[Column], Sequence[TreeRow[BeadSpecRow]]] | None = None

    @staticmethod
    def update_of(block: NXOpen.BlockStyler.UIBlock) -> str | None:
        """The block an update_cb is about, by ID."""
        return block.Name

    def connect(self, presenter: BeadPresenter) -> None:
        """Block setup the .dlx cannot carry, set here so a regeneration cannot lose it, and the handlers registered on
        the blocks themselves. Each setting on its own: one NX refuses must not skip the rest."""
        curves, selection_list = self._curves, self._list
        text = self._text
        self._hide_obsolete_feature_block()
        self._show_bead_image(BEAD_IMAGE_FILE)
        if curves is not None:
            _try("super_section0 label", lambda: setattr(curves, "LabelString", text.select_curves))
            _try("super_section0 tooltip", lambda: setattr(curves, "ToolTip", text.select_curves_tip))
        if selection_list is not None:
            _try("list_SelectedObjects delete button", lambda: setattr(selection_list, "ShowDeleteButton", True))

            def on_delete(list_box: Any) -> int:
                presenter.on_lines_deleted(list(list_box.GetSelectedItems()))
                return 0

            _try("list_SelectedObjects delete handler", lambda: selection_list.SetDeleteHandler(_guarded(on_delete, 0)))
        specs = self._specs
        if specs is not None and self._tree is not None:

            def on_state_change(_tree: Any, node: Any, state: int) -> None:
                row = specs.resolve(node)
                _log.debug(
                    "SPEC tree: state icon clicked on %s; NX passed state %s.", row.spec_id if row else "no row", state
                )
                presenter.on_spec_checked(row)

            # Tree events do not route through update_cb. The handler fires on a click of the state icon, not on
            # SetState.
            self._tree.SetOnStateChangeHandler(_guarded(on_state_change, None))

    def _hide_obsolete_feature_block(self) -> None:
        """Until BLOCKUI_BEAD.dlx loses `selection0`. Looked up directly: once it is gone, its absence is expected."""
        try:
            block = self._top.FindBlock(OBSOLETE_BEAD_FEATURES)
        except NXOpen.NXException:
            return
        if block is None:
            return
        _log.info("BLOCKUI_BEAD.dlx still has '%s'; it is hidden. Remove it in the Styler.", OBSOLETE_BEAD_FEATURES)
        _try("selection0 hidden", lambda: setattr(block, "Show", False))

    def _show_bead_image(self, image: str) -> None:
        """The illustration in `BeadImage`'s balloon tooltip. Set through the block's property list (the Styler's
        `BalloonTooltipImage`), so a value can be assigned at run time. A missing block or a refused image only loses
        the picture: logged, not shown."""
        block = self._bead_image
        if block is None:
            return

        def assign() -> None:
            properties = block.GetProperties()
            try:
                properties.SetString("BalloonTooltipImage", image)
            finally:
                properties.Dispose()
            _log.debug("Bead image: '%s' set on %s's balloon tooltip.", image, BEAD_IMAGE)

        _try(f"{BEAD_IMAGE} balloon tooltip image '{image}'", assign)

    def mark_shown(self) -> None:
        """From here on the tree accepts columns and rows."""
        self._shown = True

    # ---- Bead SPEC radio: its members are the .dlx's, so a third SPEC is a Styler edit and a workbook ----

    def bead_spec_names(self) -> tuple[str, ...]:
        return tuple(self._bead_spec.GetEnumMembers()) if self._bead_spec is not None else ()

    def bead_spec(self) -> str | None:
        return self._bead_spec.ValueAsString if self._bead_spec is not None else None

    def set_bead_spec(self, name: str) -> None:
        if self._bead_spec is not None:
            self._bead_spec.ValueAsString = name

    def flipped(self) -> bool:
        """False when the block is missing: beads are then built to the section's normal side."""
        return bool(self._direction.Flip) if self._direction is not None else False

    def set_flipped(self, flipped: bool) -> None:
        if self._direction is not None:
            self._direction.Flip = flipped

    def preview_on(self) -> bool:
        return bool(self._preview.Value) if self._preview is not None else False

    # ---- The curve block ----

    def curve_objects(self) -> list[Any]:
        return list(self._curves.GetSelectedObjects()) if self._curves is not None else []

    def set_curve_sections(self, sections: Sequence[Any]) -> None:
        """The curve block takes Sections, not curves ("Invalid object type")."""
        if self._curves is not None:
            self._curves.SetSelectedObjects(list(sections))

    def clear_selection(self) -> None:
        self.set_curve_sections(())

    def set_selection_lines(self, lines: Sequence[str]) -> None:
        if self._list is not None:
            self._list.SetListItems(list(lines))

    # ---- SPEC tree ----

    def show_specs(self, columns: Sequence[Column], rows: Sequence[TreeRow[BeadSpecRow]]) -> None:
        self._last_specs = (columns, rows)
        if not self._shown or self._tree is None or self._specs is None:
            return
        # Asked of the tree, not remembered: a Reset brings the same tree back with no columns.
        if self._tree.NumberOfColumns == 0:
            for column_id, title, width in columns:
                self._tree.InsertColumn(column_id, title, width)
                self._tree.SetColumnResizePolicy(column_id, NXOpen.BlockStyler.Tree.ColumnResizePolicy.ConstantWidth)
        try:
            self._specs.show(rows, expand_roots=False)
        except TreeUnavailableError as ex:
            _log.warning("The bead SPEC tree could not be rebuilt: %s", ex)

    def check_spec(self, picked: BeadSpecRow | None) -> None:
        """Exactly one row checked, the rest not. A tree whose nodes went with a cancelled sketch's rollback is shown
        again instead of written through."""
        specs = self._specs
        if specs is None:
            return
        if specs.is_stale():
            _log.warning("The bead SPEC tree no longer held its rows (e.g. after a cancelled sketch); rebuilding it.")
            if self._last_specs is not None:
                # With the pick as it is now: the rows were last shown with an older one.
                columns, rows = self._last_specs
                self.show_specs(
                    columns,
                    [
                        dataclasses.replace(r, state=_state_for(r.value, picked)) if r.state is not None else r
                        for r in rows
                    ],
                )
            return
        specs.set_states(lambda row: _state_for(row, picked))

    def verify_checks(self, picked: BeadSpecRow | None, when: str) -> None:
        """Reads back what the SPEC tree shows. A row that does not show what was written is a warning naming `when`:
        that is how a check lost after a callback shows up in the syslog."""
        specs = self._specs
        if not self._shown or specs is None or specs.is_stale():
            return
        wrong = [
            f"{row.spec_id} shows {state}, expected {expected}"
            for row, state in specs.read_states()
            if state != (expected := _state_for(row, picked))
        ]
        if wrong:
            _log.warning(
                "SPEC tree (%s): the checks NX shows are not the pick %s: %s.",
                when,
                picked.spec_id if picked else "(none)",
                "; ".join(wrong),
            )
        else:
            _log.debug("SPEC tree (%s): shows the pick %s.", when, picked.spec_id if picked else "(none)")

    # ---- Read-only values ----

    def set_preference_summary(self, text: str) -> None:
        if self._preference_label is not None:
            self._preference_label.Label = text

    def set_spec_preview(self, preview: SpecPreview | None) -> None:
        """The .dlx ships these insensitive; ReadOnlyValue keeps them read-only should a regeneration lose that."""
        values = (
            (preview.radius, preview.width, preview.height, preview.die_radius) if preview else (0.0, 0.0, 0.0, 0.0)
        )
        for block, value in zip(self._doubles, values, strict=True):
            if block is not None:
                block.Value = value
                block.ReadOnlyValue = True

    def set_direction(self, direction: Direction | None) -> None:
        """Places the arrow, or hides the block when there is nothing to point at."""
        block = self._direction
        if block is None:
            return
        if direction is None:
            block.Show = False
            return
        (ox, oy, oz), (dx, dy, dz) = direction
        block.Origin = NXOpen.Point3d(ox, oy, oz)
        block.Direction = NXOpen.Vector3d(dx, dy, dz)
        block.Show = True

    # ---- Lookup ----

    def _find(self, block_id: str) -> Any:
        try:
            block = self._top.FindBlock(block_id)
        except Exception as ex:  # noqa: BLE001  (any failure means the block is unavailable)
            _log.warning(
                "Dialog block '%s' could not be resolved (%s); the features that use it are off.", block_id, ex
            )
            return None
        if block is None:
            _log.warning("Dialog block '%s' is missing; the features that use it are off.", block_id)
        return block


def _state_for(row: BeadSpecRow | None, picked: BeadSpecRow | None) -> int:
    return CHECKED if same_spec(row, picked) else UNCHECKED


def _try(what: str, action: Callable[[], object]) -> None:
    """One piece of block setup. A failure only leaves a block looking or filtering differently: logged, not shown."""
    try:
        action()
    except Exception as ex:  # noqa: BLE001
        _log.warning("%s not applied: %s", what, ex)


def _guarded(handler: Callable[..., Any], fallback: Any) -> Callable[..., Any]:
    """A block handler whose errors are logged and shown rather than thrown."""

    def run(*args: Any) -> Any:
        try:
            return handler(*args)
        except Exception as ex:  # noqa: BLE001  (boundary: the last line of defence for an NX callback)
            _log.exception("A bead dialog block handler failed")
            NxMessenger(UiText.DEFAULT.title).show_error(NxDialogText.DEFAULT.handler_failed("Bead", str(ex)))
            return fallback

    return run
