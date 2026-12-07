"""SPIKE, throwaway. The core library (FeatureLibrary) of a custom feature that owns one native sheet metal Bead as a
construction feature. Plain NXOpen only, with no banxopen imports, so that only NX's behaviour is under test.

Follows the Siemens samples:
- Python CompositeCurve: how the class is registered, and the Section held in a Tag attribute.
- C++ TelescopeMirror:
  - PreUpdate creates the construction feature once, names it, and finds it again by that name.
  - InternalFeaturePreUpdate re-drives the builder and Destroy()s it without committing.
  - CreateFeatureGeometry checks the internal feature's errors.

Every callback writes a "[SpikeBead]" trace line to the syslog. A failure is written there in full, with its
traceback, logged on the feature with LogDiagnostic and returned nonzero. Nothing is hidden."""

# NX 2412's Python stubs declare instance methods without `self`, type enum members as int and refuse None for a null
# object; these rules would only report those stub defects (the same calls as banxopen.sheetmetal's features.py).
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportCallIssue=false

from __future__ import annotations

import traceback
from collections.abc import Callable

import NXOpen
import NXOpen.Features
import NXOpen.Features.SheetMetal

CLASS_NAME = "BANxOpen.CustomFeature.SpikeBead"  # = FeatureClass in CustomFeatureConfiguration.xml
BEAD_NAME = "SpikeBeadInternal"  # how the construction bead is found again (as TelescopeMirror does)
ATTR_SECTION = "section"
ATTR_HEIGHT = "height"
ATTR_RADIUS = "radius"
ATTR_DIE_RADIUS = "die_radius"
ATTR_FLIPPED = "flipped"


# ---- Tracing ----


def trace(message: str) -> None:
    NXOpen.Session.GetSession().LogFile.WriteLine(f"[SpikeBead] {message}")


def _guarded(name: str, event: NXOpen.Features.CustomFeatureEvent, body: Callable[[], int]) -> int:
    trace(f"{name}: enter")
    try:
        error = body()
    except Exception as ex:  # noqa: BLE001  (boundary: an exception must not escape into NX's update)
        trace(f"{name}: FAILED\n{traceback.format_exc()}")
        try:
            event.GetCustomFeature().LogDiagnostic(
                1, f"Spike Bead {name} failed: {ex}", NXOpen.Features.Feature.DiagnosticType.Warning
            )
        except Exception:  # noqa: BLE001  (traced in full)
            trace(f"{name}: LogDiagnostic failed too\n{traceback.format_exc()}")
        error = 1
    trace(f"{name}: exit {error}")
    event.ErrorCode = error  # deprecated in NX12.0.1, but the Python sample sets it as well as returning it
    return error


# ---- Reading the custom feature ----


def _work_part() -> NXOpen.Part:
    return NXOpen.Session.GetSession().Parts.Work


def _expression(cf: NXOpen.Features.CustomFeature, name: str) -> NXOpen.Expression:
    return cf.FeatureData.CustomExpressionAttributeByName(name).Value


def _flipped(cf: NXOpen.Features.CustomFeature) -> bool:
    return bool(cf.FeatureData.CustomLogicalAttributeByName(ATTR_FLIPPED).Value)


def _curves(cf: NXOpen.Features.CustomFeature) -> list[NXOpen.NXObject]:
    section = cf.FeatureData.CustomTagAttributeByName(ATTR_SECTION).Value
    curves = list(section.EvaluateAndAskOutputEntities())
    trace(f"section {section.Tag} -> {len(curves)} curve(s)")
    return curves


def _find_bead(constructions: list[NXOpen.Features.ConstructionFeatureData]) -> NXOpen.Features.Feature | None:
    names = [data.GetFeature().Name for data in constructions]
    trace(f"construction features: {names}")
    return next((d.GetFeature() for d in constructions if d.GetFeature().Name == BEAD_NAME), None)


def _height_side(flipped: bool) -> int:
    options = NXOpen.Features.SheetMetal.BeadBuilder.HeightSideOptions
    return options.SectionReverseNormalSide if flipped else options.SectionNormalSide


# ---- The bead's own Section (TelescopeMirror gives each construction feature its own) ----


def _create_section(part: NXOpen.Part, curves: list[NXOpen.NXObject]) -> NXOpen.Section:
    """As banxopen.sheetmetal's create_curve_section: a parameterless section has zero tolerances and fails
    validation."""
    modeling = part.Preferences.Modeling
    distance = modeling.DistanceToleranceData
    section = part.Sections.CreateSection(distance * 0.95, distance, modeling.AngleToleranceData)
    section.SetAllowedEntityTypes(NXOpen.Section.AllowTypes.OnlyCurves)
    section.AllowSelfIntersection(True)
    section.AllowDegenerateCurves(False)
    _add_curves(part, section, curves)
    return section


def _add_curves(part: NXOpen.Part, section: NXOpen.Section, curves: list[NXOpen.NXObject]) -> None:
    rule = part.ScRuleFactory.CreateRuleBaseCurveDumb(curves)
    section.AddToSection([rule], None, None, None, NXOpen.Point3d(0.0, 0.0, 0.0), NXOpen.Section.Mode.Create, False)


def _edit_section(part: NXOpen.Part, section: NXOpen.Section, curves: list[NXOpen.NXObject]) -> None:
    """TelescopeMirror's EditSection: replace the curves and map the old outputs to the new."""
    section.PrepareMappingData()
    section.Clear()
    _add_curves(part, section, curves)
    new, old = list(section.GetOutputCurves()), list(section.GetOldOutputCurves())
    if len(new) != len(old):
        trace(f"section curve count changed {len(old)} -> {len(new)}; only the common ones are mapped (as the sample)")
    for old_curve, new_curve in zip(old, new, strict=False):
        section.MapSectionElements(old_curve, new_curve)
    section.CleanMappingData()


# ---- Callbacks ----


def pre_update(event: NXOpen.Features.CustomFeaturePreUpdateEvent) -> int:
    """Creates the bead once, then hands NX the full list of construction features every time (any left out are
    deleted)."""

    def body() -> int:
        cf = event.GetCustomFeature()
        bead = _find_bead(list(event.GetConstructionFeatures()))
        if bead is None:
            bead = _create_bead(cf)
        data = event.CreateConstructionFeatureData(bead)
        data.ShowInGraphicView = True
        event.SetConstructionFeatures([data])
        return 0

    return _guarded("pre_update", event, body)


def _create_bead(cf: NXOpen.Features.CustomFeature) -> NXOpen.Features.Feature:
    """The settings of banxopen.sheetmetal's BeadFeatureService._configure. Height, Radius and DieRadius are bound
    once, by formula, to the custom feature's expressions. After that, NX carries any edit of those expressions."""
    part = _work_part()
    bead = part.Features.SheetmetalManager.CreateBeadFeatureBuilder(None)
    try:
        options = NXOpen.Features.SheetMetal.BeadBuilder
        bead.IncludeRounding = True
        bead.CrossSectionType = options.CrossSectionTypeOptions.Circular
        bead.EndType = options.EndTypeOptions.Formed
        bead.HeightSide = _height_side(_flipped(cf))
        bead.ParentFeatureInternal = False
        bead.MinimumToolClearance.SetFormula(part.Preferences.SheetMetalPreferences.GetMinimumToolClearance().Name)
        bead.Sketch = None
        bead.Section = _create_section(part, _curves(cf))
        bead.Height.SetFormula(_expression(cf, ATTR_HEIGHT).Name)
        bead.Radius.SetFormula(_expression(cf, ATTR_RADIUS).Name)
        bead.DieRadius.SetFormula(_expression(cf, ATTR_DIE_RADIUS).Name)
        validity = bead.ValidateBuilderData()
        if validity != 0:
            raise RuntimeError(f"BeadBuilder.ValidateBuilderData returned {validity}")
        feature = bead.CommitFeature()
        feature.SetName(BEAD_NAME)
        trace(f"bead created: {feature.JournalIdentifier} ({feature.FeatureType})")
        return feature
    finally:
        bead.Destroy()


def internal_pre_update(event: NXOpen.Features.CustomFeatureInternalFeaturePreUpdateEvent) -> int:
    """Re-drives the bead from the custom feature: the side, and the curves of the CF's Section. As TelescopeMirror
    does, the builder is destroyed, not committed: NX updates the feature right after this callback."""

    def body() -> int:
        feature = event.GetFeature()
        trace(f"internal_pre_update for {feature.Name}")
        if feature.Name != BEAD_NAME:
            return 0
        cf = event.GetCustomFeature()
        part = _work_part()
        bead = part.Features.SheetmetalManager.CreateBeadFeatureBuilder(feature)
        try:
            bead.HeightSide = _height_side(_flipped(cf))
            _edit_section(part, bead.Section, _curves(cf))
        finally:
            bead.Destroy()
        return 0

    return _guarded("internal_pre_update", event, body)


def create_geometry(event: NXOpen.Features.CustomFeatureCreateFeatureGeometryEvent) -> int:
    """No geometry of its own: the bead modifies the sheet metal body. Reports the bead's errors on the CF."""

    def body() -> int:
        bead = _find_bead(list(event.GetConstructionFeatures()))
        if bead is None:
            raise RuntimeError("The custom feature has no construction bead.")
        errors = list(bead.GetFeatureErrorMessages())
        if errors:
            raise RuntimeError(f"The construction bead failed: {errors}")
        return 0

    return _guarded("create_geometry", event, body)


def information(event: NXOpen.Features.CustomFeatureInformationEvent) -> int:
    def body() -> int:
        cf = event.GetCustomFeature()
        values = ", ".join(
            f"{name}={_expression(cf, name).RightHandSide}" for name in (ATTR_HEIGHT, ATTR_RADIUS, ATTR_DIE_RADIUS)
        )
        event.SetInformation(f"Spike Bead: {values}, flipped={_flipped(cf)}")
        return 0

    return _guarded("information", event, body)


# ---- Registration ----


def main() -> None:
    session = NXOpen.Session.GetSession()
    cf_class = session.CustomFeatureClassManager.GetClassFromName(CLASS_NAME)
    cf_class.AddPreUpdateHandler(pre_update)
    cf_class.AddInternalFeaturePreUpdateHandler(internal_pre_update)
    cf_class.AddCreateFeatureGeometryHandler(create_geometry)
    cf_class.AddInformationHandler(information)
    trace("core registered")


def GetUnloadOption(arg: str) -> int:  # noqa: N802  (the name NX looks for)
    """The handlers must live as long as the session. LibraryUnloadOption is missing from the NX 2412 stubs."""
    return int(NXOpen.Session.LibraryUnloadOption.AtTermination)  # pyright: ignore[reportAttributeAccessIssue]


if __name__ == "__main__":
    main()
