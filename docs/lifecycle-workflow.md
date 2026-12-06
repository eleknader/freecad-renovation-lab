# Single-window lifecycle workflow

## Worked example on FreeCAD 26.3.0

To reproduce the example, create a native BIM wall and hosted window, then use the [README workflow](../README.md#change-a-window-in-a-phase) to create a named **Window expansion** phase and an editable window version. The original objects start without a phase assignment. In the model tree, the versioned wall appears directly under the phase and the window appears under its host. The version's native **Width** and **Height** properties drive its aperture.

| State | Window and through-opening | Net wall volume | TechDraw sheet |
| --- | ---: | ---: | --- |
| Original | 1,000 × 1,000 mm | 2.800 m³ | Original elevation |
| Window expansion | 1,500 × 800 mm | 2.760 m³ | Window expansion elevation |

The building model has a 5,000 × 3,000 × 200 mm wall. Both apertures begin at model X = 1,590 mm and Z = 800 mm. With this anchor, widening requires **0.080 m³ of wall demolition** at the side of the opening. Reducing the height requires **0.040 m³ of infill** above the new opening. **2.720 m³** of wall is retained. The net decrease of 0.040 m³ accounts for both operations. Volumes describe wall material. Window removal and installation are separate operations.

For separate state elevations, create a TechDraw view for each wall and window pair. Each view retains its own sources as the 3D phase changes. **Create Change Drawing…** adds an elevation of the work between the states. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)

**Set Active Phase…** switches the native model representations in 3D. **Export Window Phase to IFC…** exports the selected window, opening and wall at a chosen phase. The wall and opening keep their IDs across snapshots. The original snapshot records the window as `EXISTING`. The replacement gets its own ID and a typed `NEW` status. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

The repository's [reference model](../examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) illustrates a separate comparison between a 900 mm and a 1,500 mm opening.

## Inspect the phase changes

Use **Editable window version** in **Assign Objects to Phase…** to create independent geometry. An existing window under **Members** can be converted in its assigned phase in one Undo step. Its current geometry becomes the baseline. Edit **Width** and **Height** in the **Window** section of the version's **Data** properties. Its IFC dimensions follow the native window properties.

1. Edit the width or height on the native window version in the model tree. An **Opening change** entry appears directly under that window when the geometry differs from the preceding state. Select the entry to read the volumes in **Data → Phase Changes**. In an older file, use **Set Active Phase…** or **Show Phase Changes** once to update the comparison and its tree placement.
2. Double-click the opening change row or turn on its visibility to open the 3D preview. You can also use **Manage → Lifecycle → Show Phase Changes** with the result, native window, host wall or phase with one eligible window selected. The preview displays retained wall material in grey, demolition in red and infill in green. Hiding the row or phase hides its solids. Continue editing the native window from its existing tree row. Use **Set Active Phase…** to return to the normal BIM state.
3. Use **Create Change Drawing…** to put the same comparison on a new or existing TechDraw sheet. Place and scale the elevation with the normal TechDraw controls. The legend follows the elevation. The ascending hatch marks demolition and the descending hatch marks infill. Run the command again to open the existing drawing.

Each comparison retains references to the closest preceding window state, the two hosts and the target phase. It uses [`compare_shapes`](../addon/freecad/renovation_lab/geometry.py) in model coordinates. The three solids drive the 3D preview. Their sections drive the elevation and its hatches. Both outputs use the proposed window's placement to stay aligned when the model moves or rotates. Width and height edits, Undo and Redo update the same result and both views. Each opening change has one row under its native BIM window. The pilot covers a straight, single-layer wall with one rectangular through-opening and matching outer bounds across phases. The original and proposed state elevations show the corresponding window geometry.

## Undo and removal

Creating a version and changing its dimensions are separate Undo steps. Deleting a lifecycle phase removes its editable window and wall versions, their unshared window sketches, and the opening change geometry. The add-on hides the generated change elevation and its legend on the TechDraw sheet. The original BIM objects, the sheet, and objects assigned through **Membership only** remain in the document. Later comparisons use the closest surviving preceding state. Undo restores the phase and its data together.

When a comparison input is removed individually, its quantities clear and its preview closes. Undo restores the input links and recomputes the comparison. If a managed window loses its sketch, the add-on detaches its wall cutter in the same transaction so the host can recompute.

## Next milestone

Apply the change view to a second independent wall and opening in the same phase. Then handle several openings in one host before extending the project-wide workflow to new construction, whole-element demolition and material replacements. Keep the core FreeCAD work on displaying IFC enumerations separate from the add-on's phase and drawing logic. [FreeCAD Native IFC issue #31872](https://github.com/FreeCAD/FreeCAD/issues/31872)
