# Changelog

## [1.0.0] - Unreleased (first release to users)

The first release of the Bead tool to users. From here on, versions follow semantic versioning.

### In this release
- **The BA Bead custom feature.** Each bead is an NX custom feature, BA Bead, that owns one native sheet metal Bead. It shows as one `<SPEC>_BA Bead(n)` node and is changed with Edit with Rollback, which opens this dialog on that bead with its curves, SPEC and flip; Cancel is NX's own rollback.
- **A BA Bead stores the Section the curve block filled,** as Siemens' installed CompositeCurve (Python) and PatternCurve (C++) samples do: the dialog hands the block a new empty Section on open, Apply stores it in the bead (a tag attribute with MandatoryInput), and Edit with Rollback hands the bead's own Section back to the block to edit in place. This replaces the development builds' tag array of curves, which read back as nulls in Edit with Rollback on NX 2606 ("First parameter is invalid" on open); recreate BA Beads made with it.
- **A single line from a sketch makes a bead,** from an existing sketch or one drawn on the fly. The native bead and the preview take a clone of the curve block's Section (`CloneSection`), which keeps the block's selection rules; a sketch's rule is how NX accepts a single line. A Section rebuilt from the bare curves was rejected ("Section with a single line can only be supported if the line is part of a sketch"). An update gives the native bead's Section the stored Section's rules, with old outputs mapped to new.
- **A second bead of a SPEC the part already holds applies.** Its requirement is edited in place (Foundation 1.1.0); it failed with "Requirement already exists".
- **Requirements are written when the dialog closes,** not during Apply. Writing one clears NX's undo list, the dialog's own marks included, so a second Apply crashed NX. The next launch syncs them with beads undone or deleted since; an edit closed with nothing applied syncs too.
- **Requirements follow edits.** Editing a bead to another SPEC turns the old SPEC's requirement into the new one, and the requirements of the beads after it are kept (SheetMetal 2.0.0, Foundation 1.1.0).
- **A bead on a sketch drawn on the fly applies.** NX re-entered the BA Bead's update and built a second native bead, so the first failed and left geometry with no feature (Foundation 1.1.0, Fixed).
- **One bead per Apply.** The curves must form one connected network, in create mode as in edit; more blocks Apply.
- **Intersecting beads.** Curves that cross, meet in a T, form a grid or branch at a shared end make one BA Bead, as NX's own Bead takes them: curves are joined by contact (NX's minimum distance between them, at the part's distance tolerance), no longer only by touching ends. Whether NX can bead the network (e.g. a sharp corner) is NX's call: a failed preview now shows NX's reason in the dialog's warnings instead of only the log. A new bead whose curves cross or touch another BA Bead is blocked; crossing curves go in one BA Bead, through its Edit with Rollback. Clear Selection, a deleted list line and a successful Apply give the curve block a new empty Section.
- **Metric parts work.** SPEC values are inches; NX's are in the part's units. The shared `Bead_<SPEC>_*` expressions are written with the Inch unit (an existing metric one is corrected on the next Apply), the preview converts its literal values to the part's units, and Information shows inches. Reading thickness is SheetMetal's (2.0.0, Fixed).
- **The bead illustration** shows as the `BeadImage` label's balloon tooltip (`BeadIllustration.bmp`, deployed beside the .dlx; static for now).
- **One-folder deployment,** as Material Assignment: the launchers (`Bead.py`, and `BeadCore.py` for the core library) put `<folder>\lib` first on `sys.path`.
- **Depends on** `banxopen-foundation>=1.1,<2` and `banxopen-sheetmetal>=2.0,<3`.

## Pre-release history

Development versions before the first release to users; kept for reference.

### Pre-release 2.0.0

#### Changed
- **The tool owns its code.** Package `banxopen.ui_bead` is now `banxopen.bead` (distribution `banxopen-bead`), and the code only this tool uses moved here from BANxOpen.SheetMetal (which becomes 2.0.0): the dialog's decisions (`logic.py`), its NX session and Apply (`session.py`), the preview (`preview.py`), the BA Bead's building and core library callbacks (`feature.py`), the UF calls (`uf.py`), and its messages (`text.BeadText`, 71 messages that were `SheetMetalText`). Needs `banxopen-sheetmetal>=2.0.0,<3`.
- `application/BeadCore.py` imports `banxopen.bead.feature` only.
- **The launchers find their libraries** (`application/Bead.py`, `BeadCore.py`): `<folder>\lib` goes first on `sys.path`, as in Material Assignment's one-folder deployment (`<folder>` is the `UGII_USER_DIR`). The core library needs it most: NX starts it in an interpreter of its own, which nothing the dialog set up reaches. From a repo checkout nothing changes. Both are tested (`tests/test_imports.py`).
- **Depends on** the released libraries: `banxopen-foundation>=1.1,<2` (custom features, on top of the 1.0.0 release) and `banxopen-sheetmetal>=2.0,<3`.

#### Fixed
- **Edit with Rollback could not show the bead's curves, and Cancel left the bead failing to update** ("Unable to redefine feature", `Missing section string`). The BA Bead stored a Section built in code, which NX cannot re-evaluate after rolling the model back. It now stores its curves (SheetMetal `CURVES`), so they are read rather than evaluated, as in Siemens' TelescopeMirror. The update code builds the native Bead's own Section from them. In edit mode the curve block gets a Section of ours over those curves; the bead is untouched until Apply writes them back. Delete and recreate BA Beads made before this change.
- **Edit with Rollback did not remember the bead, and Cancel left it broken** ("Error While Redefining Feature": its Section had no data). Opening the dialog ran the requirement sync, which set and rolled back an undo mark and forced an update while NX held the edit's own undo marks. NX then reported on Cancel that "the undo mark set for this dialog was erased", could not roll back, and left the bead half-edited. The sync also ran before the bead's curves were read, so the curve block came up empty, with no SPEC and no preview. Now, following Siemens' CompositeCurve sample:
  - In edit mode, opening writes nothing: no requirement sync, no undo mark, no update. Cancel is NX's own rollback.
  - The curve block starts with the bead's own Section (evaluated first), not a copy. Apply commits it as edited in place.
  - The SPEC radio, the row and the flip come from the bead itself (its stamp and its `flipped` value), so the dialog opens on the committed bead, preview included. The flip was never restored before.
- **The BA Bead's core library could not load in NX 2606, so a BA Bead was committed with no bead in it.**
  - It imported `NXOpen.Features.SheetMetal`. That namespace has no .pyd of its own (it lives inside NXOpen_Features.pyd), and importing it fails in the interpreter NX starts for a core library. The builder's enum types are now taken from the builder (`type(builder).HeightSideOptions`), and nothing imports that namespace.
  - It also imported `format_short` from `banxopen.sheetmetal`, which did not export it. SheetMetal 2.0.0 does.
  - `tests/test_imports.py` imports every module under Foundation's `fake_nxopen`, which refuses a namespace with no .pyd, so both are caught without NX. Import-linter keeps `feature.py` from importing the dialog, the session, the preview or the services.
- **Apply reported "created" for a BA Bead with no bead in it.** It now checks that the committed custom feature owns its native Bead. If it does not, Apply fails with `bead_not_built` and its undo takes the custom feature back.

### Pre-release, before 2.0.0

#### Added
- **The dialog is the BA Bead custom feature's UI.** Each bead is now an NX custom feature, BA Bead (BANxOpen.SheetMetal). It shows as one `<SPEC>_BA Bead(n)` node and is changed with Edit with Rollback, which opens this dialog in Edit mode on that bead: its curves (a copy, so Cancel changes nothing), SPEC radio and row pre-filled.
  - `application/CustomFeatureConfiguration.xml` declares it (`FeatureLibrary="BeadCore"`, `FeatureUILibrary="Bead"`, `IsWithoutBody="true"`).
  - `application/BeadCore.py` is its core library.
  - Needs BANxOpen.Foundation (custom feature support) and BANxOpen.SheetMetal (BA Bead) from their `custom-feature` branches.
- `spike/custom_feature/`: the throwaway spike that proved the design on NX 2606. Delete it once the smoke checklist passes.

#### Changed
- **Breaking:** the `Select Bead Feature` block (`selection0`) is gone from the dialog's behaviour, and hidden until it is removed from the .dlx in the Styler. An existing bead is changed through Edit with Rollback. In create mode, curves that already carry a bead block Apply. After a create Apply, the curve block is cleared.
- An edit takes exactly one chain.
- **Breaking:** targets NX 2606 (Designcenter) and its embedded CPython 3.12. `requires-python` is now `==3.12.*` (was `==3.11.*`), and the code uses 3.12+ syntax (type-parameter generics such as `class OperationResult[T]`), so it no longer runs on NX 2412's Python 3.11.
- Every module starts with `from __future__ import annotations`, enforced by ruff (`required-imports`). Python 3.12 evaluates annotations as soon as the code is run, so a class naming itself in an annotation, or a name imported only under `TYPE_CHECKING`, raised `NameError` on import (for example `from banxopen.foundation.nx import NxSessionContext`). Multi-exception `except` clauses are parenthesised again (`except A, B:` needs Python 3.14).

### Pre-release 1.0.0 - 2026-10-28

#### Added
- Python port of C# BANxOpen.Ui.SheetMetal.Bead for NX 2412 (CPython 3.11).
- Needs BANxOpen.Foundation 1.1.0 (ui-kit trees) and BANxOpen.SheetMetal 1.1.0 (`BeadTool` leaves out objects a
  cancelled sketch deleted).
