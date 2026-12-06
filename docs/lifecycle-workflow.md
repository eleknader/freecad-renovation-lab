# Single-window lifecycle workflow

## Verified state on FreeCAD 26.3.0

One document contains the original state and a named **Window expansion** phase. The original objects have no phase assignment. The new state uses a native BIM wall and hosted BIM window. The wall appears directly under the lifecycle phase in the model tree, with the window under its host. The version's native **Width** and **Height** properties drive its aperture.

| State | Window and through-opening | Net wall volume | TechDraw sheet |
| --- | ---: | ---: | --- |
| Original | 1,000 × 1,000 mm | 2.800 m³ | Original elevation |
| Window expansion | 1,500 × 800 mm | 2.760 m³ | Window expansion elevation |

The building model has a 5,000 × 3,000 × 200 mm wall. Both apertures begin at model X = 1,590 mm and Z = 800 mm. With this anchor, widening requires **0.080 m³ of wall demolition** at the side of the opening. Reducing the height requires **0.040 m³ of infill** above the new opening. **2.720 m³** of wall is retained. The net decrease of 0.040 m³ accounts for both operations. Volumes describe wall material. Window removal and installation are separate operations.

The two TechDraw sheets were created manually. Each front elevation references the wall and window for its own state. Both views retained their sources and regenerated projected edges after reopening the model and switching the 3D phase. These sheets document the two states. A drawing that marks the work between them is the next milestone. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)

**Set Active Phase…** switches the native model representations in 3D. **Export Window Phase to IFC…** exports the selected window, opening and wall at a chosen phase. Both snapshots of this resize passed IFC4.3 schema and wall-geometry checks. The wall and opening keep their IDs across snapshots, and the replacement window has its own ID and a typed `NEW` status. The original snapshot records the original window as `EXISTING`. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

Reproduce the modelling steps in [the README](../README.md#change-a-window-in-a-phase). The project-specific model and its sheets are local. The repository's [public reference model](../examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) is a separate regression fixture. The [automated checks](../scripts/check_history.py) exercise native width and height edits, demolition and infill, phase visibility, save and reopen, and IFC exchange.

## Next milestone

Implement **Show Phase Changes** for one versioned window and its host. Start with **Original → Window expansion** because this transaction exercises removal and addition in the same opening. Give the user a change source that can be placed on a TechDraw sheet alongside existing drafting work. The original and completed elevations can continue to serve as independent sheets.

1. **Resolve the two states.** Start from the selected phase window and identify its preceding wall state. Store durable references to both wall versions and the target phase. Use those references when the active 3D phase or the phase label changes.
2. **Generate the work geometry.** Reuse [`compare_shapes`](../addon/freecad/renovation_lab/geometry.py) in model coordinates to derive demolition and infill solids and record their volumes separately. Preserve the retained wall as drawing context and keep generated work geometry separate from the native BIM wall and window. Refresh the same result when dimensions change. Omit an overlay when its volume is zero.
3. **Make one change elevation.** Supply aligned sources for retained context, demolition and infill. Use distinct line styles or hatching and a legend so the drawing reads in monochrome. Let the user choose the sheet, placement and scale. Leave automatically laying out sheets as a separate task. [TechDraw hatching](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_Hatch.md)
4. **Verify the complete workflow.** Confirm the 0.080 m³ and 0.040 m³ results, check the installed geometry and both overlay positions, edit the width and height in the same phase, and rerun the command without adding duplicate results. Confirm Undo and Redo, save and reopen, phase rename, and the independence of all three drawing sources from 3D visibility. Keep the two IFC state snapshots reproducible during the change-view work.

After the one-window change view works, apply it to a second independent wall and opening in the same phase. Then handle several openings in one host before extending the project-wide workflow to new construction, whole-element demolition and material replacements. Keep the core FreeCAD work on displaying IFC enumerations separate from the add-on's phase and drawing logic. [FreeCAD Native IFC issue #31872](https://github.com/FreeCAD/FreeCAD/issues/31872)
