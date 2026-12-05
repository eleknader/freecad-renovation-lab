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

The renovation workflow must be available in FreeCAD's **BIM workbench**, where users already work with walls, openings, doors, and windows. The separate **Renovation Lab** workbench currently provides the comparison command for the prototype.

IFC compatibility is a requirement throughout development. Keep walls, openings, and their fillings as distinct BIM objects. Preserve the identity of retained elements across phase exports, and use the applicable IFC property sets for renovation status. Test IFC export and re-import whenever a change affects element identity, status, relationships, or geometry. Check that the selected phase has the expected geometry and that voiding and filling relationships survive the exchange. [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm) · [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm)

## Next experiment

Continue with **Window Opening Renovation – BIM** as the reference model. The first BIM-workbench operation will change an opening independently of the window installed in it while preserving the existing state. The resulting phase geometries will provide the inputs for demolition and infill quantities, TechDraw views, and IFC exchange checks. The current comparison establishes the expected geometry and quantities. A FreeCAD IFC round trip for the renovation workflow remains to be verified.

## Try the prototype

1. Install [`addon/`](addon/) as a local FreeCAD add-on. Copy or link the whole directory into the active FreeCAD `Mod` directory under the name `RenovationLab`. Restart FreeCAD. The prototype was tested with FreeCAD 26.3.0. [FreeCAD local add-on installation guide](https://www.freecad.org/dev/academy/guides/install/)
2. Open the reference model and switch to the **Renovation Lab** workbench. In the model tree, select **Existing wall** first and then add **Proposed wall** to the selection.
3. Run **Renovation Lab → Compare wall phases**. Read the results in **Report view**, then open **Phase Elevations · TechDraw** to inspect the geometry on the drawing sheet.

For developers, the GUI command and the [reference check](scripts/check_model.py) both use the same [geometry code](addon/freecad/renovation_lab/geometry.py). The check covers widening, reversing the comparison, equal openings, and relocation. It runs in FreeCADCmd, with a [macOS launcher](scripts/freecad-dev.sh) supplied for local development.
