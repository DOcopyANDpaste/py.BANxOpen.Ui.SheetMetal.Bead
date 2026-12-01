# Spike: the Bead as an NX custom feature

**Throwaway.** This tests one question before the real port: can a custom feature own a native sheet metal Bead as a
**construction feature**, the way the C++ TelescopeMirror sample owns a revolve, an extrude and a boolean? It uses
plain NXOpen and no banxopen packages, so only NX's behaviour is under test.

| File | Role |
|---|---|
| `application/CustomFeatureConfiguration.xml` | Declares the class `BANxOpen.CustomFeature.SpikeBead` ("Spike Bead") |
| `application/SpikeBeadCore.py` | FeatureLibrary: creates the bead in PreUpdate and re-drives it in InternalFeaturePreUpdate |
| `application/SpikeBeadUI.py` | FeatureUILibrary: create = pick curves; edit = OK toggles `flipped` |

The custom feature (CF) holds:
- `section` (Tag, MandatoryInput), a Section over the picked curves;
- `height`, `radius`, `die_radius` (Expression, system expressions the CF owns);
- `flipped` (Logical).

The bead has **its own** Section built from the CF Section's curves, as TelescopeMirror does. It finds the bead
again by the feature name `SpikeBeadInternal`.

## Setup

1. Put this `spike\custom_feature` folder on NX's custom directory list. Add its full path as a line in the file that
   `UGII_CUSTOM_DIRECTORY_FILE` names, the same way the Bead `application` folder is deployed. The other way is to copy
   the three files into `%UGII_USER_DIR%\application`.
2. Edit `HEIGHT` / `RADIUS` / `DIE_RADIUS` in `SpikeBeadUI.py` to values your test sheet can take, in the part's unit.
3. Restart NX: it reads `CustomFeatureConfiguration.xml` at startup.
4. Every callback writes `[SpikeBead]` lines to the syslog (Help → Log File). Send me those lines with each result.

## Checklist

Use a fresh sheet metal part with one body. Draw a curve on a face, as you would for a bead.

| # | Step | Expect | Result |
|---|---|---|---|
| 0 | Alt+F8 `SpikeBeadUI.py` | The CompositeCurve dialog opens. The syslog shows `core registered` | |
| 1a | Pick the curve, OK | One "Spike Bead" node. The bead is formed in the sheet. The syslog shows `pre_update`, `bead created`, `create_geometry: exit 0` | |
| 1b | Set `IsWithoutBody="false"`, restart NX, repeat 1a on a **new** part | Note any difference from 1a | |
| 2a | Tools → Expressions: change the CF's height expression | The bead's depth follows | |
| 2b | Right-click the node → Edit with Rollback → OK | The bead flips side (`flipped -> True`) | |
| 3 | Edit the parent curve (drag it or edit its sketch) | The bead follows | |
| 4a | Ctrl+Z after 1a | The CF and the bead go together | |
| 4b | Delete the CF | The bead goes. Any leftover internal feature is a finding | |
| 4c | Save, **exit NX**, start NX, open the part | The core loads by itself (`core registered`) and the part updates with no error | |
| 5 | Edit with Rollback (also part of 2b) | **Our** dialog opens, and the syslog shows `edited custom feature: <id>` | |
| 6 | Right-click → Information | `Spike Bead: height=..., flipped=...` | |
| 7 | Part Navigator | Is the internal Bead listed, hidden or nested? How is it named? | |

Run it on NX 2412 here, then on NX 2606. If step 1a fails, stop and send the syslog: that answers the spike, and the
fallback (an output feature created in PostUpdate) gets tried next.

## Open questions this answers

- Can a `BeadBuilder` commit inside PreUpdate, or does NX refuse to create a sheet metal feature there?
- Does InternalFeaturePreUpdate fire for the bead, and does `HeightSide` apply without a commit, as in the sample?
- Does the bead keep modifying the sheet metal body while it is a construction feature?
- Does NX find and load a Python FeatureLibrary when a part opens, and keep its handlers alive?
