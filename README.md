# FreeCAD Renovation Lab

Renovation Lab is a FreeCAD BIM add-on prototype for studying building alterations. Its first case is a change to a window opening in an existing wall.

## The problem

A hosted FreeCAD BIM window has its own geometry and also cuts an opening in its host wall. Hiding the window leaves the cut in the wall. A renovation model needs to represent the existing and proposed wall geometries so that both can be drawn and the material to remove or add can be measured. Moving an opening can leave the total wall volume unchanged even though the work requires both demolition and infill. [FreeCAD BIM Window documentation](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Arch_Window.md)

## What the prototype does

The [reference model](examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) uses native BIM walls and hosted windows. It stores manually prepared existing and proposed wall states in the same model coordinates. A TechDraw sheet shows the existing wall, the material to remove, and the proposed wall side by side.

**Compare wall phases** reads the two wall solids and uses geometric set operations to calculate three quantities.

| Quantity | Geometry |
|---|---|
| Retained | Material common to both wall states |
| Demolition | Material present in the existing wall only |
| Infill | Material present in the proposed wall only |

The command reports the volumes in the **Report view** without editing the model. Widening the reference opening from 900 mm to 1,500 mm gives **0.216 m³ of demolition**, **0 m³ of infill**, and **2.862 m³ of retained wall**. A separate check moves a 900 mm opening by 300 mm and finds **0.108 m³ each of demolition and infill**.

## BIM workflow and IFC compatibility

Renovation Lab adds the opening, comparison and phase export commands to the **3D/BIM** menu of FreeCAD's **BIM workbench**.

IFC compatibility is a requirement throughout development. Keep walls, openings, and their fillings as distinct BIM objects. Preserve the identity of retained elements across phase exports, and use the applicable IFC property sets for renovation status. Test IFC export and re-import whenever a change affects element identity, status, relationships, or geometry. Check that the selected phase has the expected geometry and that voiding and filling relationships survive the exchange. [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm) · [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm)

## Modify Opening in BIM

1. Open a working copy of the reference model in FreeCAD 26.3.0 and activate **BIM**. Select **Existing window** and run **3D/BIM → Modify Opening**. Finish any active Tasks panel before running the command.
2. Set **Width** to `1500 mm` and leave **Horizontal offset** at `0 mm`. The panel previews **0.216 m³** of demolition and zero infill. Choose **Replace window** for a fixed BIM window or **Leave open** to keep the changed aperture empty. Accept the operation.
3. Open **Opening phase elevations** to see the existing, work and proposed elevations. Select **Opening modification**, either linked opening, or the original or replacement window to edit the same operation.
4. Select **Opening modification** and run **3D/BIM → Export Opening Phase to IFC**. Export **Existing** and **Proposed** separately. The IFC4.3 snapshots carry the same wall and opening IDs and an independent window ID for each filling. In the **Leave open** case, the proposed file still contains the wall void.

The first milestone supports one rectangular through-opening per straight, vertical BIM wall created with **Length**, **Width** and **Height**. It uses a fixed native window preset. Regenerate the operation with **Modify Opening** after changing the original setup. The comparison sheet provided with the example remains available alongside the generated sheet.

The exported IFC4.3 files use typed `Status` enumerations. Native IFC 26.3.0 imports the geometry and keeps the underlying IFC data, but its property reader expects `NominalValue` and cannot load the enumeration into the property editor. The IFC status values can be read directly with IfcOpenShell. [IFC enumerated property documentation](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcPropertyEnumeratedValue.htm)

## Try the prototype

1. Install [`addon/`](addon/) as a local FreeCAD add-on. Copy or link the whole directory into the active FreeCAD `Mod` directory under the name `RenovationLab`. Restart FreeCAD. The prototype was tested with FreeCAD 26.3.0. [FreeCAD local add-on installation guide](https://www.freecad.org/dev/academy/guides/install/)
2. Open the reference model and switch to the **BIM** workbench. In the model tree, select **Existing wall** first and then add **Proposed wall** to the selection.
3. Run **3D/BIM → Compare wall phases**. Read the results in **Report view**, then open **Phase Elevations · TechDraw** to inspect the geometry on the drawing sheet.

For developers, the [macOS launcher](scripts/freecad-dev.sh) runs the [reference comparison](scripts/check_model.py) and the [Modify Opening checks](scripts/check_opening.py) with `bash scripts/freecad-dev.sh check`. The checks cover geometry, operation edits, undo and redo, save and reopen, IFC schema and relationships, and Native IFC wall geometry on re-import.

## Develop in one FreeCAD session

On macOS, run `bash scripts/freecad-dev.sh gui` to start or focus the development session. Startup skips opening a model automatically. Run `bash scripts/freecad-dev.sh gui --example` when you want the working copy of the reference model, or pass a document path to open it in the same window. If FreeCAD was started outside the launcher, quit it once before starting the development session so macOS can apply the development profile.

After editing the command, Tasks panel, geometry or IFC code, finish any active task and choose **3D/BIM → Reload Renovation Lab Code** in BIM. Open documents stay in the session. For an existing opening modification, rerun the operation to update its generated geometry. Restart FreeCAD when changing startup registration in `init_gui.py`, the add-on manifest, or FreeCAD itself. The automated checks run through FreeCADCmd with a temporary profile and no GUI window.
