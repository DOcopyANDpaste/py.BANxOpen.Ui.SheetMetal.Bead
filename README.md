# BANxOpen.Ui.SheetMetal.Bead (Python)

The NX Block UI dialog that builds beads to a bead SPEC. Each bead is a **BA Bead** NX custom feature: one node in the
Part Navigator, changed with **Edit with Rollback**, which reopens this dialog on it. It is the Python port of the C#
`BANxOpen.Ui.SheetMetal.Bead` for NX 2606 (Designcenter), whose embedded Python is CPython 3.12.

Every decision is the library's: `BeadTool` in [BANxOpen.SheetMetal](https://github.com/DOcopyANDpaste/py.BANxOpen.SheetMetal) decides:
- which SPECs are offered;
- what blocks Apply, and the warnings;
- the pre-fill from selected beads;
- the selection list and the preferences label;
- how beads are built, named, stamped and given their requirement.

This repo reads the blocks into `BeadControls`, calls one `BeadTool` gesture, and draws the `BeadView` it returns.

## Layout

| File | Role | NX |
|---|---|---|
| `presenter.py` | Blocks → `BeadControls` → one `BeadTool` gesture → render the `BeadView`; owns the checked SPEC row | no |
| `text.py` | The block labels and the SPEC tree's columns (`UiText`) | no |
| `view.py` | Every block ID and block read and write; the SPEC checkbox tree; the list's delete button | yes |
| `dialog.py` | Subclass of the generated dialog: each callback is one delegation | yes |
| `entry.py`, `application/Bead.py` | Wiring, and the three-line file NX runs: the menu entry and the custom feature's UI library (Edit with Rollback) | yes |
| `application/BeadCore.py` | The custom feature's core library: registers the BA Bead's update callbacks when NX loads it | yes |
| `application/CustomFeatureConfiguration.xml` | Declares the BA Bead custom feature to NX (read at NX startup) | yes |
| `bead_generated.py` | The Styler's output. Never edited | yes |

[docs/bead-dialog-blocks.md](docs/bead-dialog-blocks.md) has the block roster and what each block does, the
read-only Sheet Metal Preferences, the requirements written on Apply, and the checkbox tree.

## Changing messages

Everything the dialog says, apart from its block labels and column titles, is `SheetMetalText` (BANxOpen.SheetMetal).
That covers the selection lines, the preferences label, why Apply is blocked, the warnings, the "no SPEC matches"
message and the Apply message. The Material Assignment dialog shares that wording. Message box titles and the
unexpected-error text are `NxDialogText` (BANxOpen.Foundation).

## Running in NX

1. Put the repos' `src` folders on `UGII_PYTHONPATH`, and this repo's root on NX's custom directories list
   (`UGII_CUSTOM_DIRECTORY_FILE`) so NX finds `application\` with the dialog, `BeadCore.py` and
   `CustomFeatureConfiguration.xml`. **Restart NX** after changing the XML: NX reads it at startup.
2. Alt+F8, `application\Bead.py` (or the ribbon button) to create beads. Right-click a BA Bead → Edit with Rollback to
   change one. With `BANXOPEN_DEV=1` the packages are reloaded on every dialog run; the BA Bead's update code
   (`BeadCore.py`) keeps what it was loaded with until NX restarts.
3. Take the spike folder (`spike\custom_feature`) off the custom directories list, if it is still on it.

`bead_generated.py` was transcribed from the C# Styler output, not generated. Regenerate it from
`BLOCKUI_BEAD.dlx` with the Styler's Python language, rename it, and overwrite it.

### Smoke checklist

1. Open a sheet metal part with one sheet metal body. The preferences label shows its Sheet Metal Preferences, and the
   SPEC tree lists the rows they allow. The `Select Bead Feature` block is not shown.
2. Select two separate chains of curves. The list shows two "New bead" lines, and the direction arrow sits on the
   first curve.
3. Check a SPEC row. R / W / H / P RAD show its values. Show Preview previews both beads, and flipping the direction
   flips them.
4. Apply. Two `<SPEC>_BA Bead(n)` nodes appear, each bead formed in the sheet; the curve block is cleared. **One**
   Ctrl+Z takes both back together with their requirement.
5. Select a chain that already carries a bead. The line is an error pointing to Edit with Rollback, and Apply is
   blocked.
6. Right-click a BA Bead → Edit with Rollback. This dialog opens with the bead's curves, its SPEC radio and checked
   row. Change the SPEC and flip → OK. The bead follows; its name prefix and Information show the new SPEC.
7. Edit with Rollback again, add a second, separate chain. Apply is blocked (one chain per bead). Cancel: the bead is
   as it was.
8. Edit the parent curve of a BA Bead. The bead follows.
9. Save, exit NX, start NX, open the part. It updates with no error; the log shows the BA Bead class registered once.
10. Delete a line from the list. Its curves leave the curve block.
11. Draw a sketch on the fly in the curve block, then cancel it. The dialog keeps working, and the SPEC tree is not
    empty.
12. Close the dialog with a preview showing. The preview goes. After closing, the syslog has no errors.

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
