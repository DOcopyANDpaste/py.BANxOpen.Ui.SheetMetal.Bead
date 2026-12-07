"""SPIKE, throwaway. The UI library (FeatureUILibrary) of the Spike Bead custom feature.

It reuses the Siemens CompositeCurve sample's dialog (one section block, "section0") straight from the NX
install, so no Styler work is needed. It is the Python sample's CompositeCurveUI, plus:
- create mode: the CF gets fixed bead values, as system expressions it owns, and flipped=False;
- edit mode (Edit with Rollback): OK toggles `flipped` on the edited CF. Watch the bead swap sides (check 2b).

Run it with Alt+F8 to create. NX runs it by itself for Edit with Rollback (check 5)."""

# NX 2412 stub defects only (see SpikeBeadCore.py); the block is set in initialize_cb, before apply_cb can run.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportOptionalMemberAccess=false

from __future__ import annotations

import os
import traceback
from pathlib import Path

import NXOpen
import NXOpen.BlockStyler
import NXOpen.Features

CLASS_NAME = "BANxOpen.CustomFeature.SpikeBead"  # must match SpikeBeadCore and the XML
ATTR_SECTION = "section"
ATTR_HEIGHT = "height"
ATTR_RADIUS = "radius"
ATTR_DIE_RADIUS = "die_radius"
ATTR_FLIPPED = "flipped"

# In the part's length unit. Pick values a bead on your test sheet can take.
HEIGHT = 3.0
RADIUS = 5.0
DIE_RADIUS = 1.0

DLX = (
    Path(os.environ.get("UGII_BASE_DIR", ""))
    / "UGOPEN/SampleNXOpenApplications/Python/CustomFeatures/CompositeCurve/CompositeCurveUI/CompositeCurveUI.dlx"
)


def trace(message: str) -> None:
    NXOpen.Session.GetSession().LogFile.WriteLine(f"[SpikeBead UI] {message}")


class SpikeBeadUI:
    def __init__(self) -> None:
        self.session = NXOpen.Session.GetSession()
        self.ui = NXOpen.UI.GetUI()
        self.part = self.session.Parts.Work
        self.manager = self.session.CustomFeatureClassManager
        self.cf_class = self.manager.GetClassFromName(CLASS_NAME)
        self.edited = self.manager.GetEditedCustomFeature()
        trace(f"edited custom feature: {self.edited.JournalIdentifier if self.edited else None}")
        if not DLX.is_file():
            raise FileNotFoundError(f"The sample dialog is not where expected: {DLX}")
        self.dialog = self.ui.CreateDialog(str(DLX))
        self.dialog.AddInitializeHandler(self.initialize_cb)
        self.dialog.AddApplyHandler(self.apply_cb)
        self.dialog.AddOkHandler(self.apply_cb)
        self.section_block = None

    def launch(self) -> None:
        modes = NXOpen.BlockStyler.BlockDialog.DialogMode
        self.dialog.LaunchInDialogMode(modes.Edit if self.edited else modes.Create)

    def dispose(self) -> None:
        self.dialog.Dispose()

    def initialize_cb(self) -> None:
        try:
            self.section_block = self.dialog.TopBlock.FindBlock("section0")
            if self.edited:
                section = self.edited.FeatureData.CustomTagAttributeByName(ATTR_SECTION).Value
            else:
                section = self.part.Sections.CreateSection(0.0095, 0.01, 0.5)  # as the sample
                section.AllowSelfIntersection(True)
            self.section_block.SetSelectedObjects([section])
        except Exception:  # noqa: BLE001  (boundary: shown and traced in full)
            self._report("initialize")

    def apply_cb(self) -> int:
        try:
            builder = self.part.Features.CreateCustomFeatureBuilder(self.edited)
            try:
                if self.edited:
                    # As the BlockAndCylinder sample: edit the edited feature's own data in place.
                    flipped = self.edited.FeatureData.CustomLogicalAttributeByName(ATTR_FLIPPED)
                    flipped.Value = not flipped.Value
                    trace(f"edit: flipped -> {flipped.Value}")
                else:
                    builder.FeatureData = self._create_data()
                feature = builder.CommitFeature()
                trace(f"committed: {feature.JournalIdentifier}")
            finally:
                builder.Destroy()
            return 0
        except Exception:  # noqa: BLE001  (boundary: shown and traced in full)
            self._report("apply")
            return 1

    def _create_data(self) -> NXOpen.Features.CustomFeatureData:
        sections = list(self.section_block.GetSelectedObjects())
        if len(sections) != 1:
            raise ValueError(f"Select curves first ({len(sections)} section(s) in the block).")
        attributes = self.part.Features.CustomAttributeCollection
        mandatory = [NXOpen.Features.CustomAttribute.Property.MandatoryInput]
        section = attributes.CreateCustomTagAttribute(ATTR_SECTION, mandatory)
        section.Value = sections[0]
        unit = self.part.UnitCollection.GetBase("Length")
        values = []
        for name, value in ((ATTR_HEIGHT, HEIGHT), (ATTR_RADIUS, RADIUS), (ATTR_DIE_RADIUS, DIE_RADIUS)):
            attribute = attributes.CreateCustomExpressionAttribute(name, [])
            attribute.Value = self.part.Expressions.CreateSystemExpressionWithUnits(repr(value), unit)
            values.append(attribute)
        flipped = attributes.CreateCustomLogicalAttribute(ATTR_FLIPPED, [])
        flipped.Value = False
        return self.part.Features.CustomFeatureDataCollection.CreateData(self.cf_class, [section, *values, flipped])

    def _report(self, where: str) -> None:
        detail = traceback.format_exc()
        trace(f"{where} FAILED\n{detail}")
        self.ui.NXMessageBox.Show("Spike Bead", NXOpen.NXMessageBox.DialogType.Error, f"{where} failed:\n{detail}")


def main() -> None:
    dialog = None
    try:
        dialog = SpikeBeadUI()
        dialog.launch()
    except Exception:  # noqa: BLE001  (boundary: shown and traced in full)
        detail = traceback.format_exc()
        trace(f"launch FAILED\n{detail}")
        NXOpen.UI.GetUI().NXMessageBox.Show("Spike Bead", NXOpen.NXMessageBox.DialogType.Error, detail)
    finally:
        if dialog is not None:
            dialog.dispose()


def GetUnloadOption(arg: str) -> int:  # noqa: N802
    return int(NXOpen.Session.LibraryUnloadOption.Immediately)  # pyright: ignore[reportAttributeAccessIssue]


if __name__ == "__main__":
    main()
