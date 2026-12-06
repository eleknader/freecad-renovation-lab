# FreeCAD Renovation Lab

Renovation Lab is a FreeCAD BIM add-on prototype for modelling, documenting and measuring building alterations. The current prototype uses one wall and one window opening to test how a building component changes across renovation phases.

## The problem

A hosted FreeCAD BIM window has its own geometry and also cuts an opening in its host wall. Hiding the window leaves the cut in the wall. A renovation model needs to represent the existing and proposed wall geometries so that both can be drawn and the material to remove or add can be measured. Moving an opening can leave the total wall volume unchanged even though the work requires both demolition and infill. [FreeCAD BIM Window documentation](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Arch_Window.md)

## What the prototype does

The [reference model](examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) uses native BIM walls and hosted windows. It stores manually prepared existing and proposed wall states in the same model coordinates. A TechDraw sheet shows the existing wall, the material to remove, and the proposed wall side by side.

The reference comparison reads the two wall solids and uses geometric set operations to calculate three quantities.

| Quantity | Geometry |
|---|---|
| Retained | Material common to both wall states |
| Demolition | Material present in the existing wall only |
| Infill | Material present in the proposed wall only |

The regression checks the volumes without saving changes to the reference model. Widening the reference opening from 900 mm to 1,500 mm gives **0.216 m³ of demolition**, **0 m³ of infill**, and **2.862 m³ of retained wall**. A separate check moves a 900 mm opening by 300 mm and finds **0.108 m³ each of demolition and infill**.

## Create and edit project phases in BIM

1. Install [`addon/`](addon/) as a local FreeCAD add-on. Copy or link the directory into the active FreeCAD `Mod` directory under the name `RenovationLab`. Restart FreeCAD and activate **BIM**. The prototype was tested with FreeCAD 26.3.0. [FreeCAD local add-on installation guide](https://www.freecad.org/dev/academy/guides/install/)
2. Open a working copy of a document with a native BIM wall and hosted window. Choose **Manage → Lifecycle → Create Phase…**. Enter a name, such as **Window expansion**, and optionally a date or year and a description. The new phase starts empty. Existing BIM objects start in the original state without phase membership.
3. Select a phase and use **Phase Properties…** to change its details. The phase's native **Data** properties and the standard **F2** rename also work.
4. Select the window and choose **Manage → Lifecycle → Assign Objects to Phase…** to record its first assignment. Expand **Members** under the chosen phase to find the window. Change the assignment using **Data → Lifecycle → Lifecycle Phase**. To return to the original state, choose **Original (no phase)** or clear the link. Undo and Redo cover phase creation and assignment. Use the native **Data** and **View** properties for ordinary BIM modelling.

Older prototype files can already contain automatically assigned links. Use **Original (no phase)** for objects that belong to the baseline.

## Change a window in a phase

1. Create a phase such as **Window expansion**. Select the original native BIM window and choose **Manage → Lifecycle → Create Window Version…**. Choose the phase where the change takes place.
2. The command creates and selects a native window version and gives it an independent host wall. Look for that wall directly under the lifecycle phase in the model tree. Expand the wall to find its hosted window. The first version starts at the original dimensions.
3. Change **Data → Window → Width** or **Height** on the window version. The native window updates its sketch and the host opening. The sketch constraints determine how the profile grows. The original window and host retain their geometry. Creating a version and editing its dimensions are separate Undo steps. Selecting the original window and the same phase again reuses the saved version.

The pilot supports one sketch-based rectangular window in a straight wall with a single through-opening. The sketch must have native **Width** and **Height** constraints. The phase association of the version and its independent host is fixed at creation.

Use **Manage → Lifecycle → Set Active Phase…** to show the original or the most recent version of each versioned window and its host at the selected point in the timeline. Edited openings with a geometric change appear once under **Lifecycle Phases → [phase] → Changes**. Select the entry to read the demolition and infill volumes under **Data → Phase Changes**. For an older document, activate the phase once to initialize its comparisons.

Select an opening change, a window version, its host or a phase with one eligible window. **Show Phase Changes** displays the retained wall in grey, demolition in red and infill in green in the 3D view. Edit the native window under its wall in the model tree to update the preview and quantities. **Set Active Phase…** returns to the BIM state view. **Create Change Drawing…** places a live elevation with separate hatches on a new or existing TechDraw sheet.

Use **Export Window Phase to IFC…** with an original or versioned window selected to save the chosen phase of that wall, opening and window as an IFC4.3 file. The wall and opening keep their IFC identities across snapshots. The versioned window is treated as a replacement and receives a separate identity. The export writes typed `Status` values using the IFC schema templates.

## Opening research fixture

The [Window Opening Renovation reference model](examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) and its scripts cover one rectangular through-opening in a straight BIM wall. A separate history regression generates the original wall, the installed window and the enlarged window. It also appends a named phase, exercises Undo and Redo, and checks geometry, drawing sources and IFC exchange. The opening-specific prototype commands remain available to existing scripts by command ID. The BIM menus expose the project-level Lifecycle workflow.

The IFC4.3 fixture keeps one wall identity across snapshots. It preserves the aperture identity when enlarged and uses a separate identity for each installed window. Its typed `Status` enumerations can be read with IfcOpenShell. The Native IFC 26.3.0 property editor expects `NominalValue` and cannot display these enumerations. [IFC opening relationships](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcOpeningElement.htm) · [IFC enumerated property documentation](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcPropertyEnumeratedValue.htm)

Run `bash scripts/freecad-dev.sh check` to exercise the [reference comparison](scripts/check_model.py), [opening changes](scripts/check_opening.py), and [phase membership and editable window versions](scripts/check_history.py). Set `RENOVATION_LIFECYCLE_MODEL` to a local example with a BIM `Wall` and hosted `Window` to exercise version creation and editing on that file.

## Develop in one FreeCAD session

On macOS, run `bash scripts/freecad-dev.sh gui` to start or focus the development session. Startup skips opening a model automatically. Run `bash scripts/freecad-dev.sh gui --example` when you want the working copy of the reference model, or pass a document path to open it in the same window. If FreeCAD was started outside the launcher, quit it once before starting the development session so macOS can apply the development profile.

After editing the command, Tasks panel, geometry or IFC code, finish any active task and choose **Manage → Reload Renovation Lab Code** in BIM. This command is registered for the development profile. Open documents stay in the session. Restart FreeCAD when changing startup registration in `init_gui.py`, the add-on manifest, or FreeCAD itself. The automated checks run through FreeCADCmd with a temporary profile and no GUI window.

## Building lifecycle roadmap

Phases belong to the project and each has a stable object link, an editable name and a place in the building's timeline. The first phase records the known building state, which can be modelled from an archived drawing.

- **Work in BIM.** Use **Manage → Lifecycle** to maintain phases. Set phase membership in the object's **Data** properties alongside native modelling properties. The active-phase selector currently switches versioned windows and their hosts. Support for other BIM elements is planned.
- **Keep the model editable and reversible.** Evaluate the host wall, opening, and filling together. Recompute dependent phase states and quantities when a change is edited. Use FreeCAD's Undo and Redo for phase creation, renaming and object changes. Track material replacement and window removal as work even when the geometric difference is zero. [FreeCAD document transactions](https://github.com/FreeCAD/FreeCAD/blob/main/src/App/Document.h)
- **Use the standard TechDraw workflow.** Supply model geometry and change geometry for a selected phase. Let users place views on their own sheets. A change view can show demolition and additions in the same projection, while a state view can document the original or completed building. Each view retains its phase reference when the active phase in 3D changes. [FreeCAD TechDraw views](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_View.md)
- **Preserve IFC exchange.** Keep element identities and the wall, opening and filling relationships across exports. Resolve the geometry and IFC status against the phase chosen for export. [IFC project phase](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcProject.htm) · [IFC element status](https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/PEnum_ElementStatus.htm)

The public reference case widens a 900 mm opening to 1,500 mm and checks **0.216 m³ of demolition**. The project workflow has also been verified with a native resize from **1,000 × 1,000 mm** to **1,500 × 800 mm** and a TechDraw sheet for each state. The resize gives **0.080 m³ of demolition** and **0.040 m³ of infill**, both shown in the change elevation. [Verified workflow and acceptance criteria](docs/lifecycle-workflow.md)
