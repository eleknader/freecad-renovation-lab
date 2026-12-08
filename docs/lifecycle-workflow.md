# Renovation workflow in BIM

## Create a phase and edit a window

1. In **BIM → Manage → Lifecycle**, use **Create Phase…**. Give the empty phase a name and optionally a date and description. Use **Phase Properties…** or rename the phase in the tree to change its name.
2. Select one hosted window and use **Create Window Version…** or **Assign Objects to Phase… → Editable window version**. A separate native wall and window appear under the phase. The original geometry remains available.
3. Edit **Width** and **Height** under **Data → Window** on the phase version. Use **Set Active Phase…** to switch between the original and revised states.

The editable window needs an independent sketch with named **Width** and **Height** constraints and a rectangular through-opening in a straight, single-layer wall. Repeat the command for another original window to edit it in the same phase. You can also select its retained clone and use **Create Window Version…** for that phase. Both editable windows use the same host version. Unchanged windows are carried forward as retained clones with their cuts intact.

**Membership only** assigns one or more existing BIM elements to a phase. Those assignments can be changed through **Data → Lifecycle → Lifecycle Phase** or cleared with **Original (no phase)**. The generated versions belong to the phase in which they were created.

To reposition a versioned wall, select the original or a phase version and use **Move Wall in All Phases…**. Enter the X, Y and Z offsets in model coordinates. The wall states and hosted windows move in one Undo step. An individual edit that makes the wall bounds differ pauses the opening comparison and explains the issue in **Data → Phase Changes → Comparison Status**.

## Review and document the work

Wall and window versions use `Original name - Phase name`. The labels follow the original object and phase names. An opening change sits under the window that caused it, so a quantity or elevation can be traced to its BIM object. Opening an older model with the current add-on refreshes its phase labels and change rows.

```text
Lifecycle Phases → Window change → Wall - Window change → Window - Window change
└── Window opening change - Window change
    ├── Demolition - Window - Window change
    └── Infill - Window - Window change
```

- **3D.** Double-click the opening change to show the full preview, or toggle its **Demolition** and **Infill** rows individually. Red marks demolition, green marks infill and grey shows the retained wall. Rows appear for roles with geometry. Hiding the preview restores the BIM geometry of its host. Hiding the phase hides its previews.
- **Quantities.** Select the opening change and read **Data → Phase Changes**. Demolition and infill are attributed to the respective apertures. Shared work is counted once. Retained volume describes the whole host wall. Window removal, installation and like-for-like material replacement require their own work records.
- **TechDraw.** Create a sheet and views using the standard TechDraw tools. Use the opening changes as sources for a work elevation, with the view direction normal to the wall face. Original and completed-state elevations use their respective wall and windows. Changing the active 3D phase leaves the drawing sources in place. The development menu offers **Create Change Drawing…** for testing. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)

Undo and Redo update the opening, change quantities and previews. Deleting a phase removes its generated geometry and hides its generated drawing views. Undo restores the phase and its data.

## Review phase quantities

Select a phase in the model tree and choose **BIM → Manage → Lifecycle → Phase Summary…**. The report shows demolition, infill and retained wall volumes in cubic metres. Expand a wall to review its opening changes. Double-click a row or use **Select in Model** to select its source in the model tree and inspect its **Data** properties. The report stays open while you work and updates after recompute, Undo and Redo.

The report compares the selected phase with the preceding lifecycle state, using the original geometry as the baseline for the first phase. It counts shared work once when two openings affect the same wall material. It counts retained volume once per compared wall. The quantities are independent of 3D visibility and the active display phase.

If a wall comparison is unavailable, the report marks the totals as incomplete and excludes that wall. Hover over the unavailable row to read the reason. The report covers wall material affected by opening changes. Window installation and removal quantities require separate work records.

## Worked check

The example changes a 1,000 × 1,000 mm opening to 1,500 × 800 mm in a 200 mm wall. With the same left edge and sill, the result is **0.080 m³ of demolition** at the side, **0.040 m³ of infill** above the aperture and **2.720 m³ of retained wall**. [Wall with one window.FCStd](../examples/Wall%20with%20one%20window.FCStd)

## IFC exchange

1. Select the original or phase version of the wall, or one of its hosted windows. In **BIM → Manage → Lifecycle**, choose **Export Wall Phase to IFC…**.
2. Select **Original** or a named phase and save the IFC file. Repeat for each state you need to exchange.

Each IFC4.3 file contains one straight, single-layer wall with its rectangular through-openings and hosted windows. In IFC, each opening voids that wall and has its own window filling. The wall, openings and retained windows keep their identities across snapshots. Replacement windows receive separate identities. The export writes typed `Status` values such as `EXISTING` and `NEW`. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

## Run the regression checks

On macOS with FreeCAD installed, run `bash scripts/freecad-dev.sh check` from the repository root. Set `FREECAD_APP` if FreeCAD is installed outside `/Applications/FreeCAD.app`.

The full wall exchange test generates a rotated wall and checks three snapshots with zero, one and two replacement windows. It checks IFC schema, relationships, identities, status values and world geometry, then verifies the geometry after Native IFC reimport. A successful run prints `FULL_HOST_EXCHANGE_CHECK_OK`.

The phase summary test checks opening links and totals across two walls, overlapping work, comparison with the preceding phase and recovery of an unavailable wall comparison after Undo. A successful run prints `PHASE_SUMMARY_CHECK_OK`.

## Next milestones

1. **Lifecycle history.** Exercise corrections and additions in earlier phases and verify the resulting quantities and inherited geometry in later states.
2. **Building-scale changes.** Extend the workflow to new and removed elements and material replacement. Use a SketchArch renovation model to verify wall joins, multi-segment hosts, phase-specific drawings and quantities, and IFC exchange across multiple hosts.
