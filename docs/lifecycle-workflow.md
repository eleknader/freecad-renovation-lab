# Renovation workflow in BIM

## Create a phase and edit a window

1. In **BIM → Manage → Lifecycle**, use **Create Phase…**. Give the empty phase a name and optionally a date and description. Use **Phase Properties…** or rename the phase in the tree to change its name.
2. Select one hosted window and use **Create Window Version…** or **Assign Objects to Phase… → Editable window version**. A separate native wall and window appear under the phase. The original geometry remains available.
3. Edit **Width** and **Height** under **Data → Window** on the phase version. Use **Set Active Phase…** to switch between the original and revised states.

The editable window needs an independent sketch with named **Width** and **Height** constraints and a rectangular through-opening in a straight, single-layer wall. Repeat the command for another original window to edit it in the same phase. You can also select its retained clone and use **Create Window Version…** for that phase. Both editable windows use the same host version. Unchanged windows are carried forward as retained clones with their cuts intact.

**Membership only** assigns one or more existing BIM elements to a phase. Those assignments can be changed through **Data → Lifecycle → Lifecycle Phase** or cleared with **Original (no phase)**. The generated versions belong to the phase in which they were created.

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

## Worked check

The example changes a 1,000 × 1,000 mm opening to 1,500 × 800 mm in a 200 mm wall. With the same left edge and sill, the result is **0.080 m³ of demolition** at the side, **0.040 m³ of infill** above the aperture and **2.720 m³ of retained wall**. [Wall with one window.FCStd](../examples/Wall%20with%20one%20window.FCStd)

## IFC exchange

Use **Export Window Phase to IFC…** on an original or versioned window in a single-opening wall. The selected state is written as an IFC4.3 snapshot with wall, opening and filling relationships. The wall and opening preserve their identities. The replacement window has a separate identity. The export writes typed `Status` values such as `EXISTING` and `NEW`. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

## Next milestones

1. **Full host exchange.** Export every opening with its correct filling and stable identity. Check the IFC geometry after reimport.
2. **Phase quantities and history.** Add a phase summary with links to the object-level quantities. Test corrections in earlier phases and their effect on later states.
3. **Building-scale changes.** Extend the workflow to new and removed elements and material replacement. Use a SketchArch renovation model to verify wall joins, multi-segment hosts and phase-specific drawings and quantities.
