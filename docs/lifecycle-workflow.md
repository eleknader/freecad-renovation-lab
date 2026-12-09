# Renovation workflow in BIM

## Create a phase and edit a window

1. In **BIM → Manage → Lifecycle**, use **Create Phase…**. Give the empty phase a name and optionally a date and description. Use **Phase Properties…** or rename the phase in the tree to change its name.
2. Select one hosted window and use **Create Window Version…** or **Assign Objects to Phase… → Editable window version**. A separate native wall and window appear under the phase. The original geometry remains available.
3. Edit **Width** and **Height** under **Data → Window** on the phase version. Use **Set Active Phase…** to switch between the original and revised states.

The editable window needs an independent sketch with named **Width** and **Height** constraints and a rectangular through-opening in a straight, single-layer wall. Repeat the command for another original window to edit it in the same phase. You can also select its retained clone and use **Create Window Version…** for that phase. Both editable windows use the same host version. Unchanged windows are carried forward as retained clones with their cuts intact.

**Membership only** assigns one or more existing BIM elements to a phase. Those assignments can be changed through **Data → Lifecycle → Lifecycle Phase** or cleared with **Original (no phase)**. The generated versions belong to the phase in which they were created.

To reposition a versioned wall, select the original or a phase version and use **Move Wall in All Phases…**. Enter the X, Y and Z offsets in model coordinates. The wall states and hosted windows move in one Undo step. An individual edit that makes the wall bounds differ pauses the opening comparison and explains the issue in **Data → Phase Changes → Comparison Status**.

## Add an opening, fit a window or remove a window

1. Select the wall and choose **BIM → Manage → Lifecycle → Add Opening in Phase…**. Select a phase and enter the opening's width, height, distance from the wall's local left end and height above its base. The command creates an empty BIM opening in that phase's wall.
2. Select an empty opening created with the lifecycle tools and choose **Fit Window in Phase…**. You can select the opening from an earlier phase. Choose the installation phase and enter a window name. The command prepares the wall version in the target phase as needed, fits a native fixed window to the existing cut and displays the window beneath the opening in the tree. Earlier states keep the aperture empty, and later states carry the installation forward.
3. Select an existing or retained window and choose **Remove Window in Phase…**. The command works for windows that cut the wall directly and windows fitted into a separate opening. Choose **Keep Opening** to leave an empty aperture or **Fill Opening** to add wall material. The window remains available in earlier phases.
4. To close an aperture directly, select its opening in the tree and choose **Fill Opening in Phase…**. If the opening has an inherited window, the same action removes that window. Select a phase after the opening was created.
5. Use **Set Active Phase…** to inspect the result. **Phase Summary…** lists wall demolition and infill together with windows installed and removed. Each action can be undone and redone in one step.

These commands support rectangular through-openings in straight, single-layer walls. The fixed window preset needs both aperture dimensions to exceed 100 mm. Record the work in chronological order for each wall. To remove an already edited window in the same phase, undo its edit first.

Use the Lifecycle commands when the model should record work in a later phase. FreeCAD's **Delete** removes the selected model object. Deleting the source of a lifecycle opening also removes its carried versions and dependent fittings. Undo restores those objects together.

## Add, change or remove building elements

1. Model the existing building and create a named phase. For an addition or revision, use the standard BIM tools to model the new object with its own geometry inputs.
2. Select the new objects and choose **BIM → Manage → Lifecycle → Add Elements in Phase…**. Select the existing objects and use **Remove Elements in Phase…** to record demolition. Each command accepts several objects at once.
3. For an extension or other revision of the same element, select the current object first and its independently modelled revision second. Choose **Change Element in Phase…** and select a later phase. Use the same IFC type for both objects.
4. Open **Set Active Phase…** to see which element version exists in each phase. The phase tree stores records linked to the native BIM objects, and later phases inherit the last recorded state.

| Work | Lifecycle actions |
| --- | --- |
| Retain the main wall and relocate a partition | Remove the original partition and add the new partition in the same phase. Leave the main wall outside the work records. |
| Extend a wall and install roof trusses | Record a wall revision with the extended geometry and add the trusses in the same phase. |
| Extend a floor slab | Record a slab revision. The common volume is retained and the extension is added. |
| Demolish and replace a floor | Record removal of the old floor and addition of the new one. The report counts both complete volumes even with identical geometry. |

This workflow supports independent native BIM walls, slabs, structural elements and trusses with evaluated solids. Use the opening workflow for a wall with hosted windows or openings. Model revisions with separate sketches or base geometry. Each history accepts a single event per phase, entered chronologically. Deleting a work record or phase removes its history entries and leaves the authored BIM geometry in the document. Use Undo to restore the records.

## Review and document the work

Wall and window versions use `Original name - Phase name`. The labels follow the original object and phase names. An opening change sits under the window that caused it, so a quantity or elevation can be traced to its BIM object. Opening an older model with the current add-on refreshes its phase labels and change rows.

```text
Lifecycle Phases → Window change → Wall - Window change → Window - Window change
└── Window opening change - Window change
    ├── Demolition - Window - Window change
    └── Infill - Window - Window change
```

- **3D.** Double-click the opening change to show the full preview, or toggle its **Demolition** and **Infill** rows individually. Red marks demolition, green marks infill and grey shows the retained wall. Rows appear for roles with geometry. Hiding the preview restores the BIM geometry of its host. Hiding the phase hides its previews.
- **Quantities.** Select the opening change and read **Data → Phase Changes**. Demolition and infill are attributed to the respective apertures. Shared work is counted once. Retained volume describes the whole host wall. Fitting a window to an existing aperture counts as one installation and adds zero wall demolition or infill.
- **TechDraw.** Create a sheet and views using the standard TechDraw tools. Use the opening changes as sources for a work elevation, with the view direction normal to the wall face. Original and completed-state elevations use their respective wall and windows. Changing the active 3D phase leaves the drawing sources in place. The development menu offers **Create Change Drawing…** for testing. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)

Undo and Redo update the opening, change quantities and previews. Deleting a phase removes its generated geometry and hides its generated drawing views. Undo restores the phase and its data.

## Review phase quantities

Select a phase in the model tree and choose **BIM → Manage → Lifecycle → Phase Summary…**. The report shows demolition, added and retained volumes in cubic metres. Added volume includes wall infill. Expand a wall to review its opening changes. Double-click a row or use **Select in Model** to select its source in the model tree and inspect its **Data** properties. The report stays open while you work and updates after recompute, Undo and Redo.

The report compares the selected phase with the preceding lifecycle state, using the original geometry as the baseline for the first phase. It counts shared work once when two openings affect the same wall material. It counts retained volume once per compared wall. The quantities are independent of 3D visibility and the active display phase.

If geometry or a comparison is unavailable, the report marks the totals as incomplete and excludes that work. Hover over the unavailable row to read the reason. The totals cover recorded work. Replacement is measured as whole-element demolition and addition when recorded as two separate operations.

## Worked check

The example changes a 1,000 × 1,000 mm opening to 1,500 × 800 mm in a 200 mm wall. With the same left edge and sill, the result is **0.080 m³ of demolition** at the side, **0.040 m³ of infill** above the aperture and **2.720 m³ of retained wall**. [Wall with one window.FCStd](../examples/Wall%20with%20one%20window.FCStd)

To try fitting a window first, create an empty opening in an earlier phase and leave the installation phase empty. Select the earlier opening and use **Fit Window in Phase…**, then add a second empty opening to the same wall in the installation phase. Both actions use the same wall version and also work in reverse order. A second opening of 1,200 × 1,000 mm in a 200 mm wall gives **0.240 m³ of demolition**, **0 m³ of infill** and **one window installation** in the later phase.

## IFC exchange

1. Select the original or phase version of the wall, or one of its hosted windows. In **BIM → Manage → Lifecycle**, choose **Export Wall Phase to IFC…**.
2. Select **Original** or a named phase and save the IFC file. Repeat for each state you need to exchange.

Each IFC4.3 file contains one straight, single-layer wall with its rectangular through-openings and hosted windows. Each opening voids the wall through `IfcRelVoidsElement`. Installing a window in an existing aperture adds an `IfcRelFillsElement` relationship for the same opening identity. The wall, openings and retained windows keep their identities across snapshots. Replacement windows receive separate identities. The export writes typed `Status` values such as `EXISTING` and `NEW`. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

Building-element history currently lives in the FCStd document. Select the required native element versions for FreeCAD's standard IFC export. Automatic phase snapshots and lifecycle status mapping for multiple elements are future work.

## Run the regression checks

On macOS with FreeCAD installed, run `bash scripts/freecad-dev.sh check` from the repository root. Set `FREECAD_APP` if FreeCAD is installed outside `/Applications/FreeCAD.app`.

The full wall exchange test generates a rotated wall and checks three snapshots with zero, one and two replacement windows. It checks IFC schema, relationships, identities, status values and world geometry, then verifies the geometry after Native IFC reimport. A successful run prints `FULL_HOST_EXCHANGE_CHECK_OK`.

The phase summary test checks opening links and totals across two walls, overlapping work, comparison with the preceding phase and recovery of an unavailable wall comparison after Undo. A successful run prints `PHASE_SUMMARY_CHECK_OK`.

The window fitting test checks an installation in a rotated wall, a separate empty aperture, phase visibility, Undo and Redo, inheritance, phase deletion and IFC snapshots. A successful run prints `FIT_WINDOW_CHECK_OK`.

The removal test checks both window removal outcomes, direct closure of empty and occupied openings, wall quantities, IFC relationships, native Delete and restoration of inherited geometry after phase deletion. A successful run prints `FITTED_REMOVAL_CHECK_OK`.

The building-element test checks a relocated partition, a wall extension with two trusses, a slab extension and a like-for-like floor replacement. It verifies phase visibility, quantities, saving and reopening, and Undo/Redo after phase deletion. A successful run prints `BIM_ELEMENT_HISTORY_CHECK_OK`.

## Next milestones

1. **Lifecycle history.** Exercise corrections and additions in earlier phases and verify the resulting quantities and inherited geometry in later states. Extend aperture closure to material-specific and layered infill.
2. **Building-scale coordination.** Use a SketchArch renovation model to verify wall joins, multi-segment hosts, layer-specific quantities and IFC exchange across multiple elements.
