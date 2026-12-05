# FreeCAD Renovation Lab

Renovation Lab is a FreeCAD BIM add-on prototype for modelling, documenting and measuring building alterations. The current prototype uses one wall and one window opening to test how a building component changes across renovation phases.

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

1. Open a working copy of the reference model in FreeCAD 26.3.0 and activate **BIM**. Select **Existing window** or **Existing wall** and run **3D/BIM → Modify Opening**. Finish any active Tasks panel before running the command.
2. Set **Width** to `1500 mm` and leave **Horizontal offset** at `0 mm`. The panel previews **0.216 m³** of demolition and zero infill. Choose **Replace window** for a fixed BIM window or **Leave open** to keep the changed aperture empty. Accept the operation.
3. Open **Opening phase elevations** to see the existing, work and proposed elevations. Select **Opening modification**, either linked opening, or the original or replacement window to edit the same operation.
4. Select **Opening modification** and run **3D/BIM → Export Opening Phase to IFC**. Export **Existing** and **Proposed** separately. The IFC4.3 snapshots carry the same wall and opening IDs and an independent window ID for each filling. In the **Leave open** case, the proposed file still contains the wall void.

The first milestone supports one rectangular through-opening per straight, vertical BIM wall. The wall can be built from one horizontal line or from **Length**, **Width** and **Height**. The replacement uses a fixed native window preset. Regenerate the operation with **Modify Opening** after changing the original setup. The comparison sheet provided with the example remains available alongside the generated sheet.

The exported IFC4.3 files use typed `Status` enumerations. Native IFC 26.3.0 imports the geometry and keeps the underlying IFC data, but its property reader expects `NominalValue` and cannot load the enumeration into the property editor. The IFC status values can be read directly with IfcOpenShell. [IFC enumerated property documentation](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcPropertyEnumeratedValue.htm)

## Opening phase history in BIM

Select the reference model's **Existing window** or **Existing wall** and choose **3D/BIM → Create Opening Phase History**. Set the enlarged width to 1,500 mm. The command uses the selected host and aperture to generate three chronological BIM states with fixed window presets.

| Phase | Wall volume | Wall removed since previous phase |
|---|---:|---:|
| Original wall, without an opening | 3.402 m³ | — |
| Window installed, 900 mm wide | 3.078 m³ | 0.324 m³ |
| Window enlarged, 1,500 mm wide | 2.862 m³ | 0.216 m³ |

Select a phase under **Opening phase history** and choose **Show Opening History Phase** in the **3D/BIM** menu. Open **Opening history elevations** to compare all three states on one TechDraw sheet. Rename a phase in the model tree with **F2**. The matching elevation caption follows the new name.

To record a later renovation, select the last phase, its wall, opening, or window. Run **3D/BIM → Modify Opening**, enter a **New phase name** and set the proposed dimensions. Accepting the task creates the next phase and a TechDraw sheet showing the preceding and new states. The new phase stores the opening dimensions, its name and a link to the preceding phase. Its demolition and infill quantities are measured against that preceding phase.

With a phase selected, **Export Opening Phase to IFC** writes its IFC4.3 snapshot and records its name in `IfcProject.Phase`. The wall keeps one `GlobalId` across all three files. The opening first appears in the second file and keeps its ID when enlarged. Each installed window has its own ID and a filling relationship to that phase's opening. [IFC project phase](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcProject.htm) · [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm)

The history prototype supports one sequence per document for a straight wall with one rectangular opening. Each new modification follows the last phase. Editing an opening within an existing phase and adding work to a selected historical phase are future milestones.

## Try the prototype

1. Install [`addon/`](addon/) as a local FreeCAD add-on. Copy or link the whole directory into the active FreeCAD `Mod` directory under the name `RenovationLab`. Restart FreeCAD. The prototype was tested with FreeCAD 26.3.0. [FreeCAD local add-on installation guide](https://www.freecad.org/dev/academy/guides/install/)
2. Open the reference model and switch to the **BIM** workbench. In the model tree, select **Existing wall** first and then add **Proposed wall** to the selection.
3. Run **3D/BIM → Compare wall phases**. Read the results in **Report view**, then open **Phase Elevations · TechDraw** to inspect the geometry on the drawing sheet.

For developers, `bash scripts/freecad-dev.sh check` runs the [reference comparison](scripts/check_model.py), [Modify Opening checks](scripts/check_opening.py) and [phase history checks](scripts/check_history.py). The checks cover geometry, undo and redo, save and reopen, phase names and drawing sources, IFC schema and relationships, and Native IFC wall geometry on re-import.

## Develop in one FreeCAD session

On macOS, run `bash scripts/freecad-dev.sh gui` to start or focus the development session. Startup skips opening a model automatically. Run `bash scripts/freecad-dev.sh gui --example` when you want the working copy of the reference model, or pass a document path to open it in the same window. If FreeCAD was started outside the launcher, quit it once before starting the development session so macOS can apply the development profile.

After editing the command, Tasks panel, geometry or IFC code, finish any active task and choose **3D/BIM → Reload Renovation Lab Code** in BIM. Open documents stay in the session. For an existing opening modification, rerun the operation to update its generated geometry. Restart FreeCAD when changing startup registration in `init_gui.py`, the add-on manifest, or FreeCAD itself. The automated checks run through FreeCADCmd with a temporary profile and no GUI window.

## Building lifecycle roadmap

The next milestone moves phase creation to the project level. A phase has a stable identity, an editable name, and a place in the building's timeline. The first phase records the known building state, which can be modelled from an archived drawing. Later phases can contain several changes to native BIM elements.

- **Work in BIM.** The proposed **Lifecycle** toolbar and **3D/BIM → Lifecycle** menu provide **Active Phase**, **Create Phase** and **Edit in Phase**. Create a phase before selecting a building element, then use **Edit in Phase** to prepare a native BIM representation for editing in FreeCAD's **Data** properties. Editing that representation again updates the same phase change. The toolbar identifies the active phase by name, and the model tree groups phases under **Lifecycle Phases**.
- **Keep the model editable and reversible.** Evaluate the host wall, opening, and filling together. Recompute dependent phase states and quantities when a change is edited. Use FreeCAD's Undo and Redo for phase creation, renaming and object changes. Track material replacement and window removal as work even when the geometric difference is zero. [FreeCAD document transactions](https://github.com/FreeCAD/FreeCAD/blob/main/src/App/Document.h)
- **Use the standard TechDraw workflow.** Supply model geometry and change geometry for a selected phase. Let users place views on their own sheets. A change view can show demolition and additions in the same projection, while a state view can document the original or completed building. Each view retains its phase reference when the active phase in 3D changes. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)
- **Preserve IFC exchange.** Keep element identities and the wall, opening and filling relationships across exports. Resolve the geometry and IFC status against the phase chosen for export. [IFC project phase](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcProject.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

The first acceptance case remains a straight wall with a 900 mm opening. Create a project phase, use **Edit in Phase** on the window, and widen it to 1,500 mm through its native properties. The host cut should update and yield **0.216 m³ of demolition**. Verify that renaming, Undo and Redo, save and reopen, a manually placed TechDraw view, and IFC export all refer to the same phase. Then test correcting that change and recording a second change in the same phase.
