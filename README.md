# FreeCAD Renovation Lab

Renovation Lab is a FreeCAD BIM add-on prototype for modelling, documenting and measuring building alterations. The current workflow keeps the original and revised versions of a hosted window and its wall in one FreeCAD document.

## The problem

A hosted FreeCAD BIM window has its own geometry and also cuts an opening in its host wall. Hiding the window leaves the cut in the wall. A renovation model needs to represent the existing and proposed wall geometries so that both can be drawn and the material to remove or add can be measured. Moving an opening can leave the total wall volume unchanged even though the work requires both demolition and infill. [FreeCAD BIM Window documentation](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Arch_Window.md)

## Try the lifecycle example

Open the example in FreeCAD with Renovation Lab installed and activate the **BIM** workbench. It contains a native BIM wall and hosted window in the original state and independent versions of both in the **Window change** lifecycle phase. [Wall with one window.FCStd](examples/Wall%20with%20one%20window.FCStd)

| State | Window and opening |
|---|---:|
| Original | 1,000 × 1,000 mm |
| Window change | 1,500 × 800 mm |

1. Use **Manage → Lifecycle → Set Active Phase…** to switch between the original and revised BIM geometry in 3D.
2. Expand **Lifecycle Phases → Window change → Wall · phase version → Window · phase version**. Double-click **Window opening change** to see demolition in red, infill in green and retained wall in grey. Its **Data → Phase Changes** properties report **0.080 m³ of demolition**, **0.040 m³ of infill** and **2.720 m³ of retained wall**.
3. Open **Page - Original** and **Page - Window opening change** in TechDraw to see the original wall and the work required at the opening.

The repository also includes a manually prepared wall comparison with three elevations on one TechDraw sheet. Widening its opening from 900 mm to 1,500 mm gives **0.216 m³ of demolition**, **0 m³ of infill** and **2.862 m³ of retained wall**. [Window Opening Renovation - BIM.FCStd](examples/Window%20Opening%20Renovation%20-%20BIM.FCStd)

## Create and edit project phases in BIM

1. Install [`addon/`](addon/) as a local FreeCAD add-on. Copy or link the directory into the active FreeCAD `Mod` directory under the name `RenovationLab`. Restart FreeCAD and activate **BIM**. The prototype was tested with FreeCAD 26.3.0. [FreeCAD local add-on installation guide](https://www.freecad.org/dev/academy/guides/install/)
2. Open a working copy of a document with a native BIM wall and hosted window. Choose **Manage → Lifecycle → Create Phase…**. Enter a name, such as **Window expansion**, and optionally a date or year and a description. The new phase starts empty. Existing BIM objects start in the original state without phase membership.
3. Select a phase and use **Phase Properties…** to change its details. The phase's native **Data** properties and the standard **F2** rename also work.
4. Choose **Manage → Lifecycle → Assign Objects to Phase…**. For one hosted window, **Editable window version** is the default where adaptation is available. **Membership only** records the phase of a BIM object and displays the same object under **Members**. You can edit membership through **Data → Lifecycle → Lifecycle Phase** or clear it with **Original (no phase)**. Undo and Redo cover phase creation, membership and version creation.

If a window already appears under **Members**, choose **Editable window version** in that same phase to convert it. The current window and its host become the baseline, and the phase gets its own editable window and host. The conversion is one Undo step.

## Change a window in a phase

1. Create a phase such as **Window expansion**. Select the original native BIM window and choose **Manage → Lifecycle → Create Window Version…**. Choose the phase where the change takes place.
2. The command creates and selects a native window version and gives it an independent host wall. Look for that wall directly under the lifecycle phase in the model tree. Expand the wall to find its hosted window. The first version starts at the original dimensions.
3. Change **Data → Window → Width** or **Height** on the window version. The native window updates its sketch and the host opening. The sketch constraints determine how the profile grows. FreeCAD derives the phase version's IFC **Overall Width** and **Overall Height** from the native dimensions. The original window and host retain their geometry. Creating a version and editing its dimensions are separate Undo steps. Selecting the original window and the same phase again reuses the saved version.

The pilot supports one sketch-based rectangular window in a straight wall with a single through-opening. The sketch must have native **Width** and **Height** constraints. The phase association of the version and its independent host is fixed at creation.

Each changed opening has one entry directly under its window version, such as **Window opening change**. Select the entry to read demolition and infill volumes under **Data → Phase Changes**. Double-click the row or turn on its visibility to open the 3D preview. **Show Phase Changes** also accepts the window version, its host, or a phase with one eligible window.

The preview shows retained wall material in grey, demolition in red and infill in green. Hiding the change row or its phase hides the preview. **Set Active Phase…** returns to the BIM state of the selected phase. **Create Change Drawing…** places a live elevation with separate demolition and infill hatches on a new or existing TechDraw sheet.

Undo and Redo update the opening, change quantities and preview. Deleting a lifecycle phase removes its editable window and wall versions and their opening change geometry. Undo restores the phase and its data together.

## IFC export

Select an original or versioned window and use **Export Window Phase to IFC…** to save the chosen wall, opening and window state as IFC4.3. The wall and opening keep their IFC identities across exports. The replacement window gets a separate identity. The export writes typed `Status` values. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC enumerated properties](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcPropertyEnumeratedValue.htm)

## Building lifecycle roadmap

Phases belong to the project and each has a stable object link, an editable name and a place in the building's timeline. The first phase records the known building state, which can be modelled from an archived drawing.

- **Work in BIM.** Use **Manage → Lifecycle** to maintain phases. Set phase membership in the object's **Data** properties alongside native modelling properties. The active-phase selector currently switches versioned windows and their hosts. Support for other BIM elements is planned.
- **Keep the model editable and reversible.** Evaluate the host wall, opening, and filling together. Recompute dependent phase states and quantities when a change is edited. Use FreeCAD's Undo and Redo for phase creation, renaming and object changes. Track material replacement and window removal as work even when the geometric difference is zero. [FreeCAD document transactions](https://github.com/FreeCAD/FreeCAD/blob/main/src/App/Document.h)
- **Use the standard TechDraw workflow.** Supply model geometry and change geometry for a selected phase. Let users place views on their own sheets. A change view can show demolition and additions in the same projection, while a state view can document the original or completed building. Each view retains its phase reference when the active phase in 3D changes. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)
- **Preserve IFC exchange.** Keep element identities and the wall, opening and filling relationships across exports. Resolve the geometry and IFC status against the phase chosen for export. [IFC project phase](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcProject.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

For a step-by-step example and expected quantities, see the [single-window lifecycle workflow](docs/lifecycle-workflow.md).
