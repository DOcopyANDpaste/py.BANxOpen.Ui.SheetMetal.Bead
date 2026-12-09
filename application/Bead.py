# The file NX runs: Alt+F8, a ribbon button, or Edit with Rollback on a BA Bead (FeatureUILibrary="Bead"). No logic:
# everything is in banxopen.bead.
#
# Deployed, the libraries sit beside this file's folder, and that folder is the user's UGII_USER_DIR:
#     <folder>\application\Bead.py, BeadCore.py
#     <folder>\lib\banxopen\foundation, materials, sheetmetal, bead
# so <folder>\lib goes first on sys.path before anything is imported from it. Run from a repo checkout there is no lib
# folder, and the libraries come from the developer's environment as before. (The same bootstrap as BeadCore.py and
# Material Assignment's launcher: it cannot live in a library, since it is what finds the libraries.)
from __future__ import annotations

import os
import sys
from pathlib import Path


def _library_folder() -> Path:
    """<folder>\\lib: next to this file's own folder; under UGII_USER_DIR should NX run this without `__file__`."""
    try:
        return Path(__file__).resolve().parents[1] / "lib"
    except NameError:
        return Path(os.environ.get("UGII_USER_DIR", "")) / "lib"


_LIB = _library_folder()
if _LIB.is_dir() and str(_LIB) not in sys.path:
    sys.path.insert(0, str(_LIB))

from banxopen.foundation.nx.dev import purge_banxopen_modules

purge_banxopen_modules()  # no-op unless BANXOPEN_DEV=1
from banxopen.bead.entry import GetUnloadOption, main

if __name__ == "__main__":
    main()
