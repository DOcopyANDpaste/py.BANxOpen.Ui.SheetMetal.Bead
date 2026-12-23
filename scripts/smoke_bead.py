"""NX smoke test for the Bead tool. Confirms what only NX can: the UF call owners and shapes in `banxopen.bead.uf`, that
the core library's module (`banxopen.bead.feature`) loads, that each BA Bead in the part owns its native Bead, and the
dialog's view on open.

Run in NX 2606 with a sheet metal part open (File > Execute > Journal, Alt+F8). The Foundation, Materials, SheetMetal
and Bead src folders must be importable: this script adds them when run from the repo.

Read-only:
  1. the core library's module imports (what BeadCore.py loads)
  2. which UFSession attribute owns each UF call the tool makes
  3. each BA Bead: its native Bead (missing means BeadCore did not run when it was built), stamp and curves
  4. UF curve end points on the first BA Bead's first curve, and the direction-arrow face normal
  5. the dialog's view on open (status, blocking, warnings, SPEC rows), then closed
Nothing is committed: the requirement sync on open runs inside an undo scope this script never commits.
"""

from __future__ import annotations

import importlib
import sys
import traceback
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
for src in (
    _REPO / "src",
    _REPO.parent / "BANxOpen.Foundation" / "src",
    _REPO.parent / "BANxOpen.Materials" / "src",
    _REPO.parent / "BANxOpen.SheetMetal" / "src",
):
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))

import NXOpen  # noqa: E402

from banxopen.foundation.nx import NxSessionContext, UndoScope, install_nx_logging  # noqa: E402
from banxopen.sheetmetal.nx import SheetMetalServices  # noqa: E402
from banxopen.sheetmetal.nx_beads import BeadAttributes, internal_bead, is_bead_feature  # noqa: E402

# UFSession attributes that may own a UF call used in banxopen.bead.uf (the Python binding splits UF_MODL).
_UF_OWNERS = ("Modeling", "Modl", "ModlFeatures", "ModlGeneral", "ModlSmd", "ModlUi", "Misc", "Obj", "Uf")
_UF_CALLS = ("AskCurveProps", "AskMinimumDist", "AskFaceParm", "AskFaceProps", "AskStatus", "GetFailMessage")


def main() -> None:
    session = NXOpen.Session.GetSession()
    lw = session.ListingWindow
    lw.Open()
    say = lw.WriteLine
    try:
        install_nx_logging(session)
        started = NxSessionContext.try_initialize()
        if not started.ok or started.value is None:
            say(f"[0] FAILED: {started.message}")
            return
        ctx = started.value

        feature = importlib.import_module("banxopen.bead.feature")
        say(f"[1] core library module imports: {feature.__name__} (register_bead_core={feature.register_bead_core})")

        say("[2] UF call owners (expected: AskCurveProps ModlGeneral; the face calls Modeling; AskStatus Obj; Uf):")
        for method in _UF_CALLS:
            owners = [a for a in _UF_OWNERS if hasattr(getattr(ctx.uf, a, None), method)]
            say(f"      {method}: {owners or 'NOT FOUND'}")

        beads = [f for f in ctx.work_part.Features if is_bead_feature(f)]
        say(f"[3] BA Beads: {len(beads)}")
        for bead in beads[:5]:
            internal = internal_bead(bead)
            state = internal.JournalIdentifier if internal else "MISSING (BeadCore did not build it; delete this one)"
            say(f"      {bead.JournalIdentifier}: native bead={state}")
            say(f"        stamp={BeadAttributes.read_stamp(bead)}")
            say(f"        curves={[c.JournalIdentifier for c in feature.bead_chain(bead)]}")

        created = SheetMetalServices.create(ctx)
        if not created.ok or created.value is None:
            say(f"[4] services FAILED: {created.error_code}: {created.message}")
            return
        services = created.value
        uf = importlib.import_module("banxopen.bead.uf")
        curve = next(iter(feature.bead_chain(beads[0])), None) if beads else None
        if curve is not None:
            say(f"[4] AskCurveProps raw: {ctx.uf.ModlGeneral.AskCurveProps(curve.Tag, 0.0)!r}")
            start, end = uf.curve_point(ctx.uf, curve.Tag, 0.0), uf.curve_point(ctx.uf, curve.Tag, 1.0)
            say(f"    start={start} end={end}")
            say(f"    is_deleted={uf.is_deleted(ctx.uf, curve.Tag)} (expect False)")
            tolerance = ctx.work_part.Preferences.Modeling.DistanceToleranceData
            raw = ctx.uf.Modeling.AskMinimumDist(curve.Tag, curve.Tag, 0, [0.0] * 3, 0, [0.0] * 3)
            say(f"    curve-to-curve AskMinimumDist raw: {raw!r}")
            say(f"    curves_touch(itself)={uf.curves_touch(ctx.uf, curve.Tag, curve.Tag, tolerance)} (expect True)")
            other = next((c for c in ctx.work_part.Curves if c.Tag != curve.Tag), None)
            if other is not None:
                touch = uf.curves_touch(ctx.uf, curve.Tag, other.Tag, tolerance)
                say(f"    curves_touch({other.JournalIdentifier})={touch}")
            bodies = services.preferences.sheet_metal_bodies()
            if bodies:
                normal = uf.nearest_face_normal(ctx.uf, [f.Tag for f in bodies[0].GetFaces()], start)
                say(f"    face normal at start: {normal}")
        else:
            say("[4] skipped: no BA Bead with curves in this part")

        logic = importlib.import_module("banxopen.bead.logic")
        bead_session = importlib.import_module("banxopen.bead.session")
        with UndoScope(ctx.session, "BANxOpen bead smoke (rolled back)"):
            tool = bead_session.BeadTool.create(services)
            view = tool.open(logic.BeadControls(("B1005010", "S5010"), "B1005010"))
            say(f"[5] status:\n{view.status}")
            say(f"    blocking: {view.blocking}")
            say(f"    warnings: {view.warnings}")
            say(f"    spec rows: {[r.spec_id for r in view.spec_rows]}")
            tool.close()
        say("    rolled back.")
        say("Smoke test finished.")
    except Exception:  # noqa: BLE001  (report everything: this is a diagnostic journal)
        say("Smoke test crashed:\n" + traceback.format_exc())


if __name__ == "__main__":
    main()
