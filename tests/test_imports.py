"""Every module of the tool imports, NX ones under the NXOpen stand-in (which refuses an NXOpen namespace NX has no
.pyd for, as the core library's interpreter does). This is what catches a wrong import name without NX: pyright is
told to overlook the NX stubs' defects in the NX modules, and that hides a bad import too."""

from __future__ import annotations

import importlib
import sys

import pytest

from banxopen.foundation.testing import fake_nxopen

NX_FREE = ("logic", "presenter", "text")
NX = ("feature", "preview", "session", "uf", "view", "dialog", "entry")


@pytest.mark.parametrize("module", NX_FREE)
def test_the_nx_free_modules_import_without_nx(module: str):
    importlib.import_module(f"banxopen.bead.{module}")
    assert "NXOpen" not in sys.modules


@pytest.mark.parametrize("module", NX)
def test_the_nx_modules_import(module: str):
    with fake_nxopen():
        importlib.import_module(f"banxopen.bead.{module}")


def test_the_core_library_path_imports_alone_and_stays_thin():
    """What BeadCore.py imports, in an interpreter where nothing else was loaded first."""
    loaded = {n: m for n, m in sys.modules.items() if n.startswith(("banxopen.bead", "banxopen.sheetmetal"))}
    for name in loaded:
        del sys.modules[name]
    try:
        with fake_nxopen():
            feature = importlib.import_module("banxopen.bead.feature")
            assert callable(feature.register_bead_core)
            for heavy in ("banxopen.bead.session", "banxopen.sheetmetal.nx_adapters.services", "banxopen.materials.nx"):
                assert heavy not in sys.modules, heavy
    finally:
        sys.modules.update(loaded)  # the other tests keep the modules they were collected with
