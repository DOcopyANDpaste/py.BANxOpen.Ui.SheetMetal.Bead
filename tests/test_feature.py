"""The BA Bead's NX building, run under the NXOpen stand-in with plain fake NX objects: the parts that decide something
without needing a live part. The rest is checked in NX by scripts/smoke_bead.py."""

from __future__ import annotations

import importlib
from types import SimpleNamespace
from typing import Any

import pytest

from banxopen.foundation import OperationResult
from banxopen.foundation.testing import fake_nxopen


class _Options:
    SectionNormalSide = "normal side"
    SectionReverseNormalSide = "reverse side"


class _FakeBeadBuilder:
    """Stands in for NXOpen.Features.SheetMetal.BeadBuilder: the enum classes hang off the builder's type."""

    HeightSideOptions = _Options

    def __init__(self, validity: int = 0) -> None:
        self._validity = validity

    def ValidateBuilderData(self) -> int:  # noqa: N802  (NX's name)
        return self._validity


def _uf_session(messages: dict[int, str]) -> Any:
    return SimpleNamespace(Uf=SimpleNamespace(GetFailMessage=lambda code: messages[code]))


def test_the_height_side_comes_from_the_builders_own_type():
    with fake_nxopen():
        feature = importlib.import_module("banxopen.bead.feature")
        builder = _FakeBeadBuilder()
        assert feature.height_side(builder, flipped=False) == "normal side"
        assert feature.height_side(builder, flipped=True) == "reverse side"


def test_a_builder_nx_rejects_says_why_through_the_uf_fail_message():
    with fake_nxopen():
        feature = importlib.import_module("banxopen.bead.feature")
        assert feature.validation_problem(_uf_session({}), _FakeBeadBuilder(0)) is None
        problem = feature.validation_problem(_uf_session({42: "Section is empty"}), _FakeBeadBuilder(42))
        assert problem == "NX rejected the bead builder data (code 42): Section is empty"


def _committed_feature(owns_a_bead: bool) -> Any:
    bead = SimpleNamespace(Name="BANxOpenBead")
    constructions = [SimpleNamespace(GetFeature=lambda: bead)] if owns_a_bead else []
    return SimpleNamespace(
        JournalIdentifier="BA Bead(5)",
        GetFeatureErrorMessages=lambda: [],
        GetConstructionFeatures=lambda: constructions,
    )


def test_apply_fails_a_ba_bead_committed_without_its_native_bead():
    """What happened in NX 2606 when BeadCore could not load: NX committed the custom feature with nothing in it."""
    with fake_nxopen():
        session = importlib.import_module("banxopen.bead.session")
        text = importlib.import_module("banxopen.bead.text").BeadText.DEFAULT
        service = session.BeadCustomFeatureService(SimpleNamespace(), SimpleNamespace(), text)

        empty = service._checked(OperationResult.success(_committed_feature(owns_a_bead=False)))
        assert not empty.ok and empty.message == text.bead_not_built

        built = _committed_feature(owns_a_bead=True)
        assert service._checked(OperationResult.success(built)).value is built


class _FakeExpressions(list):
    """Stands in for NXOpen.ExpressionCollection: iterable, and records what is created with which unit."""

    def CreateNumberExpression(self, text: str, unit: Any) -> Any:  # noqa: N802  (NX's name)
        name, formula = text.split("=", 1)
        created = SimpleNamespace(Name=name, formula=formula, unit=unit, IsNoEdit=False)
        self.append(created)
        return created


def test_the_spec_expressions_are_written_in_inches_whatever_the_parts_units():
    """A metric part's base length unit is mm; SPEC values are inches. NX converts an Inch expression on use."""
    with fake_nxopen():
        session = importlib.import_module("banxopen.bead.session")
        units = SimpleNamespace(FindObject=lambda name: f"unit {name}", GetBase=lambda measure: "unit MilliMeter")
        part = SimpleNamespace(Expressions=_FakeExpressions(), UnitCollection=units)

        made = session.ensure_spec_expressions(SimpleNamespace(work_part=part), "BAPS", "B1005010-3", 0.0625, 0.25, 0.1)

        assert [(e.Name, e.formula, e.unit) for e in (made.depth, made.radius, made.die_radius)] == [
            ("Bead_B1005010_3_Depth", "0.0625", "unit Inch"),
            ("Bead_B1005010_3_Radius", "0.25", "unit Inch"),
            ("Bead_B1005010_3_DieRadius", "0.1", "unit Inch"),
        ]
        assert all(e.IsNoEdit for e in part.Expressions)


def test_the_core_builds_from_the_stored_sections_curves_and_refuses_none(monkeypatch: pytest.MonkeyPatch):
    """The BA Bead stores the curve block's Section (Siemens' CompositeCurve sample); the core takes its curves."""
    with fake_nxopen():
        feature = importlib.import_module("banxopen.bead.feature")
        error = importlib.import_module("banxopen.foundation").CustomFeatureError
        curve = SimpleNamespace(Tag=7)
        given = {"full": [curve], "empty": []}
        monkeypatch.setattr(feature, "section_curves", lambda section: given[section.name])

        assert feature._input_curves(SimpleNamespace(name="full", Tag=1)) == [curve]
        with pytest.raises(error, match="gives no curves"):
            feature._input_curves(SimpleNamespace(name="empty", Tag=2))
        with pytest.raises(error, match="Section is missing"):
            feature._input_curves(None)


class _FakeSection(SimpleNamespace):
    """Stands in for NXOpen.Section: its clone is a new Section."""

    def CloneSection(self) -> Any:  # noqa: N802  (NX's name)
        return _FakeSection(Tag=self.Tag + 100)


class _FakeNewBead(SimpleNamespace):
    """Stands in for a new BeadBuilder: settable fields, NX's enum classes on its type, formula setters."""

    HeightSideOptions = _Options
    CrossSectionTypeOptions = SimpleNamespace(Circular="circular")
    EndTypeOptions = SimpleNamespace(Formed="formed")

    def __init__(self) -> None:
        formula = lambda: SimpleNamespace(SetFormula=lambda f: None)  # noqa: E731
        super().__init__(
            MinimumToolClearance=formula(), Height=formula(), Radius=formula(), DieRadius=formula(), Section=None
        )


def test_a_new_bead_takes_a_clone_of_the_block_section_never_the_block_section_itself():
    """A single sketch line is valid only through the block's own rules (a sketch's rule): a dumb rule over the bare
    line is rejected. The block keeps its own Section; the bead gets a clone."""
    with fake_nxopen():
        feature = importlib.import_module("banxopen.bead.feature")
        part = SimpleNamespace(
            Preferences=SimpleNamespace(
                SheetMetalPreferences=SimpleNamespace(GetMinimumToolClearance=lambda: SimpleNamespace(Name="MTC"))
            )
        )
        block = _FakeSection(Tag=1)
        bead = _FakeNewBead()

        section = feature.configure_new_bead(part, bead, block, False, feature.BeadFormulas("h", "r", "d"))

        assert section is bead.Section and section is not block and section.Tag == 101


class _RecordingSection(SimpleNamespace):
    """Stands in for the native bead's NXOpen.Section under update: records the TelescopeMirror mapping steps."""

    def __init__(self) -> None:
        super().__init__(Tag=50, calls=[])

    def __getattr__(self, name: str) -> Any:
        if name in ("GetOutputCurves", "GetOldOutputCurves"):
            return lambda: ["out"]
        if name == "GetSectionData":
            return lambda: []
        return lambda *args: self.calls.append((name, args))


def test_an_update_gives_the_bead_the_stored_sections_own_rules_with_outputs_mapped():
    with fake_nxopen():
        feature = importlib.import_module("banxopen.bead.feature")
        rules = ["sketch rule"]
        data = SimpleNamespace(GetRules=lambda: rules, GetStartConnector=lambda: None, GetEndConnector=lambda: None)
        stored = SimpleNamespace(Tag=1, GetSectionData=lambda: [data])
        section = _RecordingSection()

        feature.replace_section_rules(section, stored, ["seed curve"])

        names = [name for name, _ in section.calls]
        assert names == ["PrepareMappingData", "Clear", "AddToSection", "MapSectionElements", "CleanMappingData"]
        added = section.calls[2][1]
        assert added[0] == rules and added[1] == "seed curve"
