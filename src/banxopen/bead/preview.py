"""The Bead dialog's live preview: NX's own preview of a new bead over each chain, committing nothing."""

# NX's Python stubs declare instance methods without `self` and type enum members as int; these rules would only
# report those stub defects here. tests/test_imports.py imports this module, so a wrong import name still fails a test.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

import NXOpen

from banxopen.bead import uf
from banxopen.bead.feature import (
    BeadFormulas,
    configure_new_bead,
    destroy_section,
    trace_section_rules,
    validation_problem,
)
from banxopen.foundation import OperationResult
from banxopen.foundation.nx import NxSessionContext, nx_error_detail
from banxopen.sheetmetal import BeadFeatureParameter, BeadSettings, BeadSpecRow, SheetMetalCodes
from banxopen.sheetmetal.nx import inches_to_part

_log = logging.getLogger(__name__)


class BeadPreview:
    """One bead's live preview: the open builder NX draws it from. `close()` removes it and destroys the builder and
    its Section without committing. Safe to close twice."""

    def __init__(self, context: NxSessionContext, builder: Any, section: NXOpen.Section | None) -> None:
        self._context = context
        self._builder: Any = builder
        self._section = section

    def close(self) -> None:
        """On Cancel, NX undoes to the dialog's own marks before the dialog is disposed, and that deletes the builder
        and its preview: then there is nothing left to remove. Otherwise each step runs on its own, attribute reads
        included, so one failure cannot stop the rest."""
        builder, self._builder = self._builder, None
        if builder is None:
            return
        gone = _builder_gone(self._context, builder)
        _log.debug(  # TRACE (temporary)
            "TRACE preview close: builder already gone %s; its Section %s alive %s",
            gone,
            None if self._section is None else self._section.Tag,
            self._section is not None and self._context.is_alive(self._section.Tag),
        )
        if gone:
            _log.info("A bead preview was already removed by NX (the dialog's undo on Cancel deletes its builder).")
        else:
            for step, action in (
                ("Removing a bead preview", lambda: builder.PreviewBuilder.DeletePreview()),
                ("Destroying a bead preview builder", lambda: builder.Destroy()),
            ):
                try:
                    action()
                except NXOpen.NXException as ex:  # a preview NX already dropped must not stop the builder going
                    _log.warning("%s failed: %s", step, nx_error_detail(ex))
        destroy_section(self._context, self._section)
        self._section = None


def _builder_gone(context: NxSessionContext, builder: Any) -> bool:
    """Deleted, not merely "not alive": an open builder is a temporary object. A wrapper NX no longer backs can raise
    even when asked its tag; that counts as gone too."""
    try:
        tag = builder.Tag
    except NXOpen.NXException:
        return True
    return uf.is_deleted(context.uf, tag)


class BeadPreviewService:
    """NX's own preview of one bead over a chain, committing nothing. Values are literals: binding the named
    expressions would change the part just to show a preview. Used in create and edit mode alike: under Edit with
    Rollback the edited bead is rolled back, so the preview is always of a new bead."""

    def __init__(self, context: NxSessionContext, settings: BeadSettings) -> None:
        self._context = context
        self._settings = settings

    def open_preview(
        self,
        chain: Sequence[NXOpen.NXObject],
        spec: BeadSpecRow,
        flipped: bool,
        block_section: NXOpen.Section | None = None,
    ) -> OperationResult[BeadPreview]:
        """Over a clone of the curve block's `block_section` when given (its rules keep a single sketch line valid,
        `feature.bead_section_for`); never the block's own Section, which stays the block's."""
        try:
            bead: Any = self._context.work_part.Features.SheetmetalManager.CreateBeadFeatureBuilder(None)
        except NXOpen.NXException as ex:
            _log.error("CreateBeadFeatureBuilder failed: %s", nx_error_detail(ex))
            return OperationResult.fail(SheetMetalCodes.BEAD_BUILDER_CREATE_FAILED, nx_error_detail(ex))
        section: NXOpen.Section | None = None
        try:
            part = self._context.work_part

            def literal(parameter: BeadFeatureParameter) -> str:
                """The SPEC's value (inches) in the part's units: a literal formula is read in the part's units."""
                return repr(inches_to_part(part, self._settings.spec_value_for(spec, parameter)))

            formulas = BeadFormulas(
                literal(BeadFeatureParameter.HEIGHT),
                literal(BeadFeatureParameter.RADIUS),
                literal(BeadFeatureParameter.DIE_RADIUS),
            )
            section = configure_new_bead(part, bead, chain, flipped, formulas, block_section)
            invalid = validation_problem(self._context.uf, bead)
            _log.debug(  # TRACE (temporary)
                "TRACE preview: bead Section %s (rules %s; block Section %s) over %s, formulas %s, validation %s",
                section.Tag,
                trace_section_rules(section),
                None if block_section is None else block_section.Tag,
                [(type(c).__name__, c.Tag, c.JournalIdentifier) for c in chain],
                formulas,
                invalid or "ok",
            )
            if invalid is not None:
                BeadPreview(self._context, bead, section).close()
                return OperationResult.fail(SheetMetalCodes.BEAD_VALIDATION_FAILED, invalid)
            bead.PreviewBuilder.Preview()
            return OperationResult.success(BeadPreview(self._context, bead, section))
        except NXOpen.NXException as ex:
            BeadPreview(self._context, bead, section).close()
            return OperationResult.fail(SheetMetalCodes.BEAD_PREVIEW_FAILED, nx_error_detail(ex))
