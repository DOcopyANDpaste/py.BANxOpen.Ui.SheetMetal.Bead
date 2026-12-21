"""What a BA Bead does in NX: the custom feature's update callbacks (its core library) and building the native Bead it
owns. Shared by the core library (`application/BeadCore.py`) and the dialog (`session`, `preview`).

The custom feature owns one native sheet metal Bead as a construction feature, as the spike proved on NX 2606:
- The custom feature's input is the Section the dialog's curve block filled (`SECTION`), as in Siemens' CompositeCurve
  sample; the update code takes its curves from that Section's output entities.
- **PreUpdate** creates the bead once, on a clone of that Section (its rules, a sketch's included: NX accepts a single
  line only through them), with Height, Radius and DieRadius bound by formula to the custom feature's expressions
  (whose own formulas name the SPEC's shared `Bead_<SPEC>_*` expressions).
- **InternalFeaturePreUpdate** re-drives the side, and the bead's Section from the stored Section's rules. As in the
  TelescopeMirror sample, the builder is destroyed, not committed: NX updates the bead right after.
- **CreateFeatureGeometry** reports the bead's own errors on the custom feature.
The update callbacks follow NX's rules: no rename, user attribute, undo mark or UI. Naming and stamping happen in the
dialog's Apply (`session`), inside its undo mark.

NX loads the core library in a Python interpreter of its own. This module therefore imports only NXOpen, Foundation's
custom-feature helpers, the BA Bead's identity (`banxopen.sheetmetal.nx_beads`) and the tool's own `text` and `uf`:
never the dialog's session, the preview or the sheet metal services (import-linter checks this). And it never imports
`NXOpen.Features.SheetMetal` (see `height_side`).
"""

# NX's Python stubs declare instance methods without `self` and type enum members as int; these rules would only
# report those stub defects here. tests/test_imports.py imports this module, so a wrong import name still fails a test.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import NXOpen
import NXOpen.Features

from banxopen.bead import uf
from banxopen.bead.text import BeadText
from banxopen.foundation import CustomFeatureError
from banxopen.foundation.nx import (
    NxSessionContext,
    add_curves_to_section,
    edited_custom_feature,
    ensure_construction_feature,
    find_construction_feature,
    nx_error_detail,
    read_custom_attributes,
    register_custom_feature_class,
    replace_section_curves,
)
from banxopen.sheetmetal import format_short
from banxopen.sheetmetal.nx_beads import (
    BEAD_CF_CLASS,
    BEAD_SCHEMA,
    DIE_RADIUS,
    FLIPPED,
    HEIGHT,
    INTERNAL_BEAD_NAME,
    RADIUS,
    SECTION,
    BeadAttributes,
    bead_curves,
    expression_in_inches,
    section_curves,
)

_log = logging.getLogger(__name__)


# ---- Building the native Bead (core library, preview and Apply alike) ----


def height_side(builder: Any, flipped: bool) -> Any:
    """The builder's `HeightSideOptions` member for the arrow as placed (False) or flipped (True). Read off the
    builder's own type: `NXOpen.Features.SheetMetal` has no .pyd of its own, and importing it fails in the core
    library's interpreter. VERIFY on a live part that unflipped (the arrow as placed, along the face normal) is
    SectionNormalSide; swap the two here if the preview shows the opposite."""
    options = type(builder).HeightSideOptions
    return options.SectionReverseNormalSide if flipped else options.SectionNormalSide


def create_block_section(work_part: NXOpen.Part) -> NXOpen.Section:
    """An empty Section for the dialog's curve block to fill, with the part's modeling tolerances (chaining = 0.95 x
    distance, as NX records it), allowing self-intersection: what Siemens' CompositeCurve and PatternCurve dialogs
    create in initialize and hand to their section block. The BA Bead stores the Section the block filled."""
    modeling = work_part.Preferences.Modeling
    distance = modeling.DistanceToleranceData
    section = work_part.Sections.CreateSection(distance * 0.95, distance, modeling.AngleToleranceData)
    section.AllowSelfIntersection(True)
    return section


def create_curve_section(work_part: NXOpen.Part, chain: Sequence[NXOpen.NXObject]) -> NXOpen.Section:
    """A curves-only Section over one chain, built in code, with the part's modeling tolerances: a parameterless section
    carries zero tolerances and fails the bead builder's validation. For the native bead and the preview builders only;
    never a BA Bead's input (that is the curve block's own Section, `create_block_section`)."""
    if not chain:
        raise ValueError("A bead needs at least one curve.")
    modeling = work_part.Preferences.Modeling
    distance = modeling.DistanceToleranceData
    section = work_part.Sections.CreateSection(distance * 0.95, distance, modeling.AngleToleranceData)
    section.SetAllowedEntityTypes(NXOpen.Section.AllowTypes.OnlyCurves)
    section.AllowSelfIntersection(True)
    section.AllowDegenerateCurves(False)
    add_curves_to_section(work_part, section, chain)
    return section


def destroy_section(context: NxSessionContext, section: NXOpen.Section | None) -> None:
    """Destroys a Section no feature took, unless NX already freed it."""
    if section is None or not context.is_alive(section.Tag):
        return
    try:
        section.Destroy()
    except NXOpen.NXException as ex:
        _log.warning("Destroying an unused bead Section failed: %s", nx_error_detail(ex))


@dataclass(frozen=True, slots=True)
class BeadFormulas:
    """What the native bead's Height, Radius and DieRadius are set to: expression names, or literal values."""

    height: str
    radius: str
    die_radius: str


def bead_section_for(
    part: NXOpen.Part, chain: Sequence[NXOpen.NXObject], block_section: NXOpen.Section | None = None
) -> NXOpen.Section:
    """The native bead's own Section. Given the curve block's Section, a clone of it: its rules (a sketch's
    CurveFeatureChain rule included) tell NX that a single line belongs to a sketch, which a dumb rule over the bare
    line cannot ("Section with a single line can only be supported if the line is part of a sketch"). The block's own
    Section is never handed over: the caller destroys the clone should no feature take it. Without a block Section, or
    should NX refuse the clone, a Section built in code over `chain`."""
    if block_section is not None:
        try:
            clone = block_section.CloneSection()
            _log.debug(  # TRACE (temporary)
                "TRACE clone: Section %s cloned from block Section %s; block rules %s; clone rules %s",
                clone.Tag,
                block_section.Tag,
                trace_section_rules(block_section),
                trace_section_rules(clone),
            )
            return clone
        except NXOpen.NXException as ex:
            _log.debug(  # TRACE (temporary)
                "TRACE clone: CloneSection of block Section %s failed (%s); building a dumb curve Section instead",
                block_section.Tag,
                nx_error_detail(ex),
            )
    return create_curve_section(part, chain)


def configure_new_bead(
    part: NXOpen.Part,
    bead: Any,
    chain: Sequence[NXOpen.NXObject],
    flipped: bool,
    formulas: BeadFormulas,
    block_section: NXOpen.Section | None = None,
) -> NXOpen.Section:
    """Every setting of a new native bead, on a Section of its own (`bead_section_for`). Returns that Section for the
    caller to destroy should no feature take it (a committed feature owns it)."""
    builder_type = type(bead)  # not NXOpen.Features.SheetMetal.BeadBuilder: see height_side
    bead.IncludeRounding = True
    bead.CrossSectionType = builder_type.CrossSectionTypeOptions.Circular
    bead.EndType = builder_type.EndTypeOptions.Formed
    bead.HeightSide = height_side(bead, flipped)
    # Default true turns the previous sheet metal feature internal: hidden yet still building. The dialog sets it off.
    bead.ParentFeatureInternal = False
    # NX's own default for a new bead: linked to the preferences' Minimum Tool Clearance expression.
    bead.MinimumToolClearance.SetFormula(part.Preferences.SheetMetalPreferences.GetMinimumToolClearance().Name)
    bead.Sketch = None  # as the recorded journal: no slave sketch, then the Section assigned
    section = bead_section_for(part, chain, block_section)
    bead.Section = section
    bead.Height.SetFormula(formulas.height)
    bead.Radius.SetFormula(formulas.radius)
    bead.DieRadius.SetFormula(formulas.die_radius)
    return section


def trace_section_rules(section: NXOpen.Section) -> str:
    """TRACE (temporary): what a Section holds: each section data's rules and their types (SelectionIntentRule.RuleType,
    counted from EdgeDumb = 0: 12 CurveDumb, 13 CurveFeature, 14 CurveFeatureChain, 15 CurveFeatureTangent)."""
    try:
        described: list[str] = []
        for data in section.GetSectionData():
            rules = [f"{type(r).__name__}(type {getattr(r, 'Type', '?')})" for r in data.GetRules()]
            described.append(f"[{', '.join(rules)}]")
        return "; ".join(described) or "(no section data)"
    except Exception as ex:  # noqa: BLE001 - a trace must never fail
        return f"<{type(ex).__name__}: {ex}>"


def validation_problem(uf_session: Any, bead: Any) -> str | None:
    """Why NX refuses the builder's data, or None."""
    validity = bead.ValidateBuilderData()
    if validity == 0:
        return None
    return f"NX rejected the bead builder data (code {validity}): {uf.fail_message(uf_session, validity)}"


# ---- Core library ----


def register_bead_core() -> None:
    """`application/BeadCore.py`'s `main`: registers the BA Bead update callbacks for this NX session."""
    _log.debug("TRACE core library code: %s", trace_code_origin())  # TRACE (temporary)
    register_custom_feature_class(
        BEAD_CF_CLASS,
        pre_update=_pre_update,
        internal_pre_update=_internal_pre_update,
        create_geometry=_create_geometry,
        information=_information,
    )


def _pre_update(event: Any) -> None:
    custom_feature = event.GetCustomFeature()
    ensure_construction_feature(event, INTERNAL_BEAD_NAME, lambda: _create_native_bead(custom_feature))


def _create_native_bead(custom_feature: NXOpen.Features.CustomFeature) -> NXOpen.Features.Feature:
    part = custom_feature.OwningPart
    values = read_custom_attributes(custom_feature, BEAD_SCHEMA)
    formulas = BeadFormulas(values[HEIGHT].Name, values[RADIUS].Name, values[DIE_RADIUS].Name)
    builder: Any = part.Features.SheetmetalManager.CreateBeadFeatureBuilder(None)
    section: NXOpen.Section | None = None
    committed = False
    try:
        stored = values[SECTION]
        section = configure_new_bead(part, builder, _input_curves(stored), bool(values[FLIPPED]), formulas, stored)
        problem = validation_problem(_session_context().uf, builder)
        _log.debug(  # TRACE (temporary)
            "TRACE core native bead: bead Section %s (rules %s) from stored Section %s, validation %s",
            section.Tag,
            trace_section_rules(section),
            stored.Tag,
            problem or "ok",
        )
        if problem is not None:
            raise CustomFeatureError(problem)
        feature = builder.CommitFeature()
        committed = True
        _log.debug("Native bead created for %s: %s", custom_feature.JournalIdentifier, feature.JournalIdentifier)
        return feature
    finally:
        builder.Destroy()
        if not committed and section is not None:  # a committed bead owns its Section
            try:
                section.Destroy()
            except NXOpen.NXException as ex:
                _log.warning("Destroying the unused bead Section failed: %s", nx_error_detail(ex))


def _internal_pre_update(event: Any) -> None:
    feature = event.GetFeature()
    if feature.Name != INTERNAL_BEAD_NAME:
        return
    custom_feature = event.GetCustomFeature()
    part = custom_feature.OwningPart
    values = read_custom_attributes(custom_feature, BEAD_SCHEMA)
    builder: Any = part.Features.SheetmetalManager.CreateBeadFeatureBuilder(feature)
    try:
        builder.HeightSide = height_side(builder, bool(values[FLIPPED]))
        stored = values[SECTION]
        chain = _input_curves(stored)
        try:
            replace_section_rules(builder.Section, stored, chain)
        except NXOpen.NXException as ex:
            _log.debug(  # TRACE (temporary)
                "TRACE core update: copying the rules of stored Section %s failed (%s); re-adding its curves instead",
                stored.Tag,
                nx_error_detail(ex),
            )
            replace_section_curves(part, builder.Section, chain)
    finally:
        builder.Destroy()


def replace_section_rules(section: NXOpen.Section, source: NXOpen.Section, chain: Sequence[NXOpen.NXObject]) -> None:
    """The native bead's Section takes the stored Section's own rules (a sketch's rule included: a dumb rule over a
    single bare line is rejected), with the old outputs mapped to the new so downstream references survive, as
    Foundation's `replace_section_curves` does after Siemens' TelescopeMirror EditSection. `chain` (the stored
    Section's curves) gives the seed."""
    section.PrepareMappingData()
    section.Clear()
    for data in source.GetSectionData():
        section.AddToSection(
            list(data.GetRules()),
            chain[0],
            data.GetStartConnector(),
            data.GetEndConnector(),
            NXOpen.Point3d(0.0, 0.0, 0.0),
            NXOpen.Section.Mode.Create,
            False,
        )
    new, old = list(section.GetOutputCurves()), list(section.GetOldOutputCurves())
    _log.debug(  # TRACE (temporary)
        "TRACE core update: bead Section %s took rules %s from stored Section %s; outputs old %d -> new %d",
        section.Tag,
        trace_section_rules(section),
        source.Tag,
        len(old),
        len(new),
    )
    for old_curve, new_curve in zip(old, new, strict=False):
        section.MapSectionElements(old_curve, new_curve)
    section.CleanMappingData()


def _create_geometry(event: Any) -> None:
    """The custom feature makes no geometry of its own (IsWithoutBody): the native bead forms the sheet."""
    bead = find_construction_feature(event, INTERNAL_BEAD_NAME)
    if bead is None:
        raise CustomFeatureError("The bead feature it owns is missing.")
    errors = list(bead.GetFeatureErrorMessages())
    if errors:
        raise CustomFeatureError(f"The bead failed to update: {' '.join(errors)}")


def _information(event: Any) -> None:
    custom_feature = event.GetCustomFeature()
    stamp = BeadAttributes.read_stamp(custom_feature)
    values = read_custom_attributes(custom_feature, BEAD_SCHEMA)
    event.SetInformation(
        BeadText.DEFAULT.bead_information(
            stamp.standard_id,
            stamp.spec_id,
            {
                name: (
                    values[name].RightHandSide,
                    format_short(expression_in_inches(custom_feature.OwningPart, values[name])),
                )
                for name in (HEIGHT, RADIUS, DIE_RADIUS)
            },
            bool(values[FLIPPED]),
        )
    )


def _session_context() -> NxSessionContext:
    started = NxSessionContext.try_initialize()
    if not started.ok or started.value is None:
        raise CustomFeatureError(started.message or "No NX session.")
    return started.value


def _input_curves(section: Any) -> list[NXOpen.NXObject]:
    """The curves of the custom feature's stored Section (the one the dialog's curve block filled), as the native bead
    takes them: its output entities, as Siemens' CompositeCurve core evaluates its stored Section."""
    if section is None:
        raise CustomFeatureError("Its input Section is missing.")
    curves = section_curves(section)
    _log.debug(  # TRACE (temporary)
        "TRACE core input: Section %s gives curves %s",
        getattr(section, "Tag", "?"),
        [(type(c).__name__, c.Tag) for c in curves],
    )
    if not curves:
        raise CustomFeatureError("Its input Section gives no curves (they were deleted, or none were selected).")
    return curves


def trace_code_origin() -> str:
    """TRACE (temporary): which files this interpreter's BA Bead code was loaded from, and the schema it reads with.
    The core library and the dialog each load their own copy, and the core library keeps its copy for the whole NX
    session."""
    import sys

    files = {
        name: getattr(sys.modules.get(name), "__file__", "?")
        for name in ("banxopen.bead.feature", "banxopen.sheetmetal.nx_beads", "banxopen.foundation")
    }
    return f"{files}; BEAD_SCHEMA attributes {[a.name for a in BEAD_SCHEMA.attributes]}"


# ---- For the dialog ----


def edited_bead() -> NXOpen.Features.CustomFeature | None:
    """The BA Bead NX is editing (Edit with Rollback), or None when the dialog creates."""
    return edited_custom_feature(BEAD_CF_CLASS)


def bead_chain(custom_feature: NXOpen.Features.CustomFeature) -> list[NXOpen.NXObject]:
    """The curves a BA Bead is built on, as the dialog's curve block should show them."""
    return bead_curves(custom_feature)
