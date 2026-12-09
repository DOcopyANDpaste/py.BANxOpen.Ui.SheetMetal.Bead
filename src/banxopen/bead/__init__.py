"""BANxOpen Bead: the Bead tool. Its dialog builds and edits BA Bead custom features to a bead SPEC.

Run `application/Bead.py` in NX; NX loads `application/BeadCore.py` (the custom feature's update code) on its own.
The tool owns all of its code; what every tool must judge alike (SPEC rules, the Material Table, what a BA Bead is)
comes from the shared `banxopen.sheetmetal`.

    entry      launches the dialog (NX)              dialog, view   the Block UI blocks (NX)
    presenter  blocks <-> one gesture (no NX)         logic          every decision and message (no NX)
    session    the dialog's NX gestures and Apply     preview        the live bead preview (NX)
    feature    the BA Bead's NX building and its core library callbacks (NX; thin imports)
    text       every message                          uf             the NXOpen.UF calls (NX)
"""

from __future__ import annotations

__version__ = "1.0.0"
