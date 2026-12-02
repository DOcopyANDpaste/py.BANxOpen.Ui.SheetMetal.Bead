# Changelog

## [Unreleased]

### Added
- **The dialog is the BA Bead custom feature's UI.** Each bead is now an NX custom feature, BA Bead (BANxOpen.SheetMetal). It shows as one `<SPEC>_BA Bead(n)` node and is changed with Edit with Rollback, which opens this dialog in Edit mode on that bead: its curves (a copy, so Cancel changes nothing), SPEC radio and row pre-filled.
  - `application/CustomFeatureConfiguration.xml` declares it (`FeatureLibrary="BeadCore"`, `FeatureUILibrary="Bead"`, `IsWithoutBody="true"`).
  - `application/BeadCore.py` is its core library.
  - Needs BANxOpen.Foundation (custom feature support) and BANxOpen.SheetMetal (BA Bead) from their `custom-feature` branches.
- `spike/custom_feature/`: the throwaway spike that proved the design on NX 2606. Delete it once the smoke checklist passes.

### Changed
- **Breaking:** the `Select Bead Feature` block (`selection0`) is gone from the dialog's behaviour, and hidden until it is removed from the .dlx in the Styler. An existing bead is changed through Edit with Rollback. In create mode, curves that already carry a bead block Apply. After a create Apply, the curve block is cleared.
- An edit takes exactly one chain.
- **Breaking:** targets NX 2606 (Designcenter) and its embedded CPython 3.12. `requires-python` is now `==3.12.*` (was `==3.11.*`), and the code uses 3.12+ syntax (type-parameter generics such as `class OperationResult[T]`), so it no longer runs on NX 2412's Python 3.11.
- Every module starts with `from __future__ import annotations`, enforced by ruff (`required-imports`). Python 3.12 evaluates annotations as soon as the code is run, so a class naming itself in an annotation, or a name imported only under `TYPE_CHECKING`, raised `NameError` on import (for example `from banxopen.foundation.nx import NxSessionContext`). Multi-exception `except` clauses are parenthesised again (`except A, B:` needs Python 3.14).

## [1.0.0] - 2026-10-28

### Added
- Python port of C# BANxOpen.Ui.SheetMetal.Bead for NX 2412 (CPython 3.11).
- Needs BANxOpen.Foundation 1.1.0 (ui-kit trees) and BANxOpen.SheetMetal 1.1.0 (`BeadTool` leaves out objects a
  cancelled sketch deleted).
