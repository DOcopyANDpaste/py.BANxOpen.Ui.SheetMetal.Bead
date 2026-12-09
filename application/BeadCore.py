# The BA Bead custom feature's core library (FeatureLibrary="BeadCore" in CustomFeatureConfiguration.xml). NX loads it,
# in a Python interpreter of its own, when a part first needs the class; it registers the update callbacks for the
# whole session. It imports `banxopen.bead.feature` only, which keeps its import chain thin (no dialog, services or
# SPEC loading). Never purged: its callbacks must outlive every dialog.
#
# That interpreter shares nothing with the dialog's, so this file puts <folder>\lib on sys.path itself, as Bead.py does
# (deployed layout in Bead.py).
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

import NXOpen

from banxopen.bead.feature import register_bead_core
from banxopen.foundation.nx import core_unload_option, install_nx_logging


def main() -> None:
    install_nx_logging(NXOpen.Session.GetSession())
    register_bead_core()


def GetUnloadOption(arg: str) -> int:  # noqa: N802  (the name NX looks for)
    return core_unload_option()


if __name__ == "__main__":
    main()
