"""When the Bead dialog writes requirements: only after it closed (README, "Requirements"). Run under the NXOpen
stand-in, on a BeadTool with only what `write_requirements` reads."""

from __future__ import annotations

import importlib
from types import SimpleNamespace
from typing import Any

from banxopen.foundation import OperationResult
from banxopen.foundation.testing import fake_nxopen


class _Requirements:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.refused: str | None = None

    def refresh_beads(self, body_id: Any, rebuilt: Any) -> OperationResult[tuple[str, ...]]:
        self.calls.append(("refresh", dict(rebuilt)))
        return OperationResult.fail("X", self.refused) if self.refused else OperationResult.success(())

    def sync_beads(self, body_id: Any) -> OperationResult[Any]:
        self.calls.append(("sync", None))
        return OperationResult.success(SimpleNamespace(changed=False, notes=()))

    def audit_beads(self) -> list[str]:
        return []


def _tool(session: Any, *, edited: Any = None, applied: dict | None = None) -> tuple[Any, _Requirements]:
    requirements = _Requirements()
    tool = object.__new__(session.BeadTool)
    tool._services = SimpleNamespace(requirements=requirements)
    tool._context = SimpleNamespace(session=SimpleNamespace(GetAllUndoMarks=lambda _v: []))
    tool._part = SimpleNamespace(body=SimpleNamespace(body_id="body"))
    tool._edited = edited
    tool._applied = dict(applied or {})
    tool._text = session.BeadText.DEFAULT
    return tool, requirements


def test_closing_after_applies_rewrites_the_applied_specs_once_and_forgets_them():
    with fake_nxopen():
        session = importlib.import_module("banxopen.bead.session")
        tool, requirements = _tool(session, applied={("STD", "S1"): "row 1", ("STD", "S2"): "row 2"})
        assert tool.write_requirements().ok
        assert requirements.calls == [("refresh", {("STD", "S1"): "row 1", ("STD", "S2"): "row 2"})]
        tool.write_requirements()
        assert len(requirements.calls) == 1


def test_closing_a_create_dialog_with_nothing_applied_writes_nothing():
    with fake_nxopen():
        session = importlib.import_module("banxopen.bead.session")
        tool, requirements = _tool(session)
        assert tool.write_requirements().ok
        assert requirements.calls == []


def test_closing_an_edit_with_nothing_applied_only_syncs():
    with fake_nxopen():
        session = importlib.import_module("banxopen.bead.session")
        tool, requirements = _tool(session, edited=object())
        assert tool.write_requirements().ok
        assert requirements.calls == [("sync", None)]


def test_a_failed_write_is_reported_and_the_beads_stay():
    with fake_nxopen():
        session = importlib.import_module("banxopen.bead.session")
        tool, requirements = _tool(session, applied={("STD", "S1"): "row 1"})
        requirements.refused = "NX said no"
        result = tool.write_requirements()
        assert not result.ok
        assert "NX said no" in (result.message or "")
