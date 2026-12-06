# Single-window lifecycle workflow

## Verified state on FreeCAD 26.3.0

One document contains the original state and a named **Window expansion** phase. The original objects have no phase assignment. The new state uses a native BIM wall and hosted BIM window. The wall appears directly under the lifecycle phase in the model tree, with the window under its host. The version's native **Width** and **Height** properties drive its aperture.

| State | Window and through-opening | Net wall volume | TechDraw sheet |
| --- | ---: | ---: | --- |
| Original | 1,000 × 1,000 mm | 2.800 m³ | Original elevation |
| Window expansion | 1,500 × 800 mm | 2.760 m³ | Window expansion elevation |

The building model has a 5,000 × 3,000 × 200 mm wall. Both apertures begin at model X = 1,590 mm and Z = 800 mm. With this anchor, widening requires **0.080 m³ of wall demolition** at the side of the opening. Reducing the height requires **0.040 m³ of infill** above the new opening. **2.720 m³** of wall is retained. The net decrease of 0.040 m³ accounts for both operations. Volumes describe wall material. Window removal and installation are separate operations.

The two state sheets were created manually. Each front elevation references the wall and window for its own state. Both views retained their sources and regenerated projected edges after reopening the model and switching the 3D phase. **Create Change Drawing…** creates a separate elevation of the work between those states. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)

**Set Active Phase…** switches the native model representations in 3D. **Export Window Phase to IFC…** exports the selected window, opening and wall at a chosen phase. Both snapshots of this resize passed IFC4.3 schema and wall-geometry checks. The wall and opening keep their IDs across snapshots, and the replacement window has its own ID and a typed `NEW` status. The original snapshot records the original window as `EXISTING`. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

Reproduce the modelling steps in [the README](../README.md#change-a-window-in-a-phase). The project-specific model and its sheets are local. The repository's [public reference model](../examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) is a separate regression fixture. The [automated checks](../scripts/check_history.py) exercise native width and height edits, demolition and infill, phase visibility, save and reopen, and IFC exchange.

## Inspect the phase changes

1. Edit the width or height on the native window version in the model tree. **Changes** appears under its phase when the geometry differs from the preceding state. Select the opening change to read the volumes in **Data → Phase Changes**. In an older file, use **Set Active Phase…** or **Show Phase Changes** once to initialize its comparison.
2. With the result, native window, host wall or phase with one eligible window selected, use **Manage → Lifecycle → Show Phase Changes**. The 3D view displays retained wall material in grey, demolition in red and infill in green. Continue editing the native window from its existing tree row. Use **Set Active Phase…** to return to the normal BIM state.
3. Use **Create Change Drawing…** to put the same comparison on a new or existing TechDraw sheet. Place and scale the elevation with the normal TechDraw controls. The legend follows the elevation. The ascending hatch marks demolition and the descending hatch marks infill. Run the command again to open the existing drawing.

Each comparison retains references to the closest preceding window state, the two hosts and the target phase. It uses [`compare_shapes`](../addon/freecad/renovation_lab/geometry.py) in model coordinates. The three solids drive the 3D preview. Their sections drive the elevation and its hatches. Width and height edits, Undo and Redo update the same result and both views. The preview solids stay out of the model tree so each opening change has one row. The pilot covers a straight, single-layer wall with one rectangular through-opening and matching outer bounds across phases. The original and proposed state elevations show the corresponding window geometry.

## Next milestone

Apply the change view to a second independent wall and opening in the same phase. Then handle several openings in one host before extending the project-wide workflow to new construction, whole-element demolition and material replacements. Keep the core FreeCAD work on displaying IFC enumerations separate from the add-on's phase and drawing logic. [FreeCAD Native IFC issue #31872](https://github.com/FreeCAD/FreeCAD/issues/31872)
