# The BA Bead custom feature's core library (FeatureLibrary="BeadCore" in CustomFeatureConfiguration.xml). NX loads it
# when a part needs the class; it registers the update callbacks for the whole session. No logic: everything is in
# banxopen.sheetmetal. Never purged: its callbacks must outlive every dialog.
from __future__ import annotations

import NXOpen

from banxopen.foundation.nx import core_unload_option, install_nx_logging
from banxopen.sheetmetal.nx import register_bead_core


def main() -> None:
    install_nx_logging(NXOpen.Session.GetSession())
    register_bead_core()


def GetUnloadOption(arg: str) -> int:  # noqa: N802  (the name NX looks for)
    return core_unload_option()


if __name__ == "__main__":
    main()
