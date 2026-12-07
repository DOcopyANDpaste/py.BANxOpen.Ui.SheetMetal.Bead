# The BA Bead custom feature's core library (FeatureLibrary="BeadCore" in CustomFeatureConfiguration.xml). NX loads it,
# in a Python interpreter of its own, when a part first needs the class; it registers the update callbacks for the
# whole session. It imports `banxopen.bead.feature` only, which keeps its import chain thin (no dialog, services or
# SPEC loading). Never purged: its callbacks must outlive every dialog.
from __future__ import annotations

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
