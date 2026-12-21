# BANxOpen.Ui.SheetMetal.Bead (Python): the Bead tool

The NX Block UI dialog that builds beads to a bead SPEC. Each bead is a **BA Bead** NX custom feature: one node in the
Part Navigator, changed with **Edit with Rollback**, which reopens this dialog on it. It is the Python port of the C#
`BANxOpen.Ui.SheetMetal.Bead` for NX 2606 (Designcenter), whose embedded Python is CPython 3.12.

The tool owns all of its code: the dialog, its decisions, the selection, the preview, Apply, and the BA Bead's
update code. What every tool must judge alike comes from [BANxOpen.SheetMetal](https://github.com/DOcopyANDpaste/py.BANxOpen.SheetMetal):
the SPEC rules, the Material Table and preferences, the requirements, and what a BA Bead *is*
(`banxopen.sheetmetal.nx_beads`). A shared rule change reaches this tool by installing the new SheetMetal; a change
to this dialog touches nothing shared.

## Layout

One flat package, `banxopen.bead`. The one boundary that matters is NX-free (unit-tested) versus NX (smoke-tested).

| Module | Role | NX |
|---|---|---|
| `logic.py` | Every decision: which SPECs are offered, the pre-fill, what blocks Apply, the warnings, the selection list, the preferences label (`BeadToolLogic` → `BeadView`) | no |
| `presenter.py` | Blocks → `BeadControls` → one `BeadTool` gesture → render the `BeadView`; owns the checked SPEC row | no |
| `text.py` | Everything the tool says: the block labels and columns (`UiText`) and its messages (`BeadText`) | no |
| `session.py` | The dialog's NX gestures (`BeadTool`): reads the part and the selection, splits it into chains, places the direction arrow, and on Apply creates or edits the BA Bead, its SPEC expressions, name and stamp; writes the requirements outside the dialog | yes |
| `preview.py` | NX's own preview of each bead, committing nothing | yes |
| `feature.py` | The BA Bead's NX building and its core library callbacks. Thin imports: NX loads it in an interpreter of its own (see below) | yes |
| `uf.py` | Every `NXOpen.UF` call, with the class that owns it in Python | yes |
| `view.py`, `dialog.py`, `bead_generated.py` | The Block UI blocks, the dialog's callbacks, and the Styler's output (never edited) | yes |
| `entry.py`, `application/Bead.py` | The file NX runs: the menu entry and the custom feature's UI library (Edit with Rollback) | yes |
| `application/BeadCore.py` | The custom feature's core library: imports `banxopen.bead.feature` only, registers the update callbacks | yes |
| `application/CustomFeatureConfiguration.xml` | Declares the BA Bead custom feature to NX (read at NX startup) | yes |

[docs/bead-dialog-blocks.md](docs/bead-dialog-blocks.md) has the block roster and what each block does, the
read-only Sheet Metal Preferences, the requirements, and the checkbox tree.

### The core library's interpreter

NX loads `BeadCore.py` in a Python interpreter of its own, the first time a part needs the BA Bead class (on the first
Apply, or when a part with BA Beads opens). Two consequences, both enforced:
- `feature.py` imports only NXOpen, Foundation's custom-feature helpers, `banxopen.sheetmetal.nx_beads` and this
  tool's `text` and `uf`: never the dialog, the session, the preview or the sheet metal services (import-linter).
- It never imports an NXOpen namespace that has no .pyd of its own. `NXOpen.Features.SheetMetal` lives inside
  NXOpen_Features.pyd: importing it works in the dialog's interpreter and fails in this one, which is how the first
  BA Bead was committed with no bead in it. Its types are taken from the builder (`type(builder).HeightSideOptions`).
  `tests/test_imports.py` imports every module under `banxopen.foundation.testing.fake_nxopen`, which refuses such a
  namespace, so this is caught without NX.

If BeadCore does not run, Apply now fails ("the BA Bead's update code did not run") and its undo takes the custom
feature back, instead of reporting a bead that has nothing in it.

### Requirements

The bead requirements are written when the dialog closes, never during Apply. Writing an NX requirement clears NX's
undo list, and the dialog needs its own undo marks: written in Apply, they were lost and NX crashed on the next Apply.

So a bead can be undone with Ctrl+Z only while it has no requirement yet. If a bead is undone or deleted after that,
the next launch of the dialog brings the requirements back in line.

## Changing messages

Everything the tool says is `text.py` (`UiText`, `BeadText`). Messages about the shared rules (a SPEC not allowed on a
grade, the Material Table, requirements) are `SheetMetalText` (BANxOpen.SheetMetal), so every tool says those alike.
Message box titles and the unexpected-error text are `NxDialogText` (BANxOpen.Foundation).

## Running in NX

1. Put the repos' `src` folders on `UGII_PYTHONPATH`, and this repo's root on NX's custom directories list
   (`UGII_CUSTOM_DIRECTORY_FILE`) so NX finds `application\` with the dialog, `BeadCore.py` and
   `CustomFeatureConfiguration.xml`. **Restart NX** after changing the XML: NX reads it at startup.
2. Alt+F8, `application\Bead.py` (or the ribbon button) to create beads. Right-click a BA Bead → Edit with Rollback to
   change one. With `BANXOPEN_DEV=1` the packages are reloaded on every dialog run; the BA Bead's update code
   (`BeadCore.py`) keeps what it was loaded with until NX restarts.
3. Take the spike folder (`spike\custom_feature`) off the custom directories list, if it is still on it.
4. Run `scripts\smoke_bead.py` (Alt+F8) on a part with a BA Bead: step [3] shows whether each BA Bead owns its native
   Bead. One that shows MISSING was built while BeadCore could not load: delete it.

`bead_generated.py` was transcribed from the C# Styler output, not generated. Regenerate it from
`BLOCKUI_BEAD.dlx` with the Styler's Python language, rename it, and overwrite it.

### Smoke checklist

1. Open a sheet metal part with one sheet metal body. The preferences label shows its Sheet Metal Preferences, and the
   SPEC tree lists the rows they allow. The `Select Bead Feature` block is not shown.
2. Select two separate chains of curves. The list shows two "New bead" lines, and Apply is blocked: one Apply creates
   one bead.
3. Keep one chain. Check a SPEC row. R / W / H / P RAD show its values; the direction arrow sits on the first curve.
   Show Preview previews the bead, and flipping the direction flips it.
4. Apply. A `<SPEC>_BA Bead(n)` node appears, the bead formed in the sheet; the curve block is empty again. **One**
   Apply again on another chain: the dialog keeps working. Information lists its parents.
5. Select a chain that already carries a bead. The line is an error pointing to Edit with Rollback, and Apply is
   blocked.
6. Right-click a BA Bead → Edit with Rollback. This dialog opens with the bead's curves, its SPEC radio and checked
   row. Change the SPEC and flip → OK. The bead follows; its name prefix and Information show the new SPEC.
7. Edit with Rollback again, add a second, separate chain. Apply is blocked (one chain per bead). Cancel: the bead is
   as it was.
8. Edit the parent curve of a BA Bead. The bead follows.
9. Save, exit NX, start NX, open the part. It updates with no error; the log shows the BA Bead class registered once.
   Edit with Rollback on a BA Bead still shows its curves.
10. Delete a line from the list. The curve block starts over, empty.
11. Draw a sketch on the fly in the curve block, then cancel it. The dialog keeps working, and the SPEC tree is not
    empty.
12. Close the dialog with a preview showing. The preview goes. After closing, the syslog has no errors.
13. Pick a single line from a sketch (an existing one, then one drawn on the fly). The preview shows, and Apply makes
    the bead.
14. On a new part, apply two beads of the same SPEC, one after the other. Both apply; one `BA_REQ_BEAD_<SPEC>_PAIR`
    requirement names both once the dialog closes, and its check passes. Delete one bead and reopen the dialog: the
    requirement names the other. Delete the last: the requirement goes.
15. On a metric part, the SPEC rows are listed and a bead applies with its inch depth.

## Development

```powershell
python -m venv .venv                       # with Python 3.12: the version NX 2606 embeds (the template's .venv works)
.venv\Scripts\python -m pip install -e ..\BANxOpen.Foundation   # sibling repos first, in dependency order: pip does not read [tool.uv.sources]
.venv\Scripts\python -m pip install -e ..\BANxOpen.Materials
.venv\Scripts\python -m pip install -e ..\BANxOpen.SheetMetal
.venv\Scripts\python -m pip install -e ".[dev]"
New-Item -ItemType Junction -Path .\typings -Target "$env:UGII_BASE_DIR\UGOPEN\pythonStubs"

.venv\Scripts\ruff check . ; .venv\Scripts\pyright ; .venv\Scripts\lint-imports ; .venv\Scripts\python -m pytest --cov
```
