# FreeCAD Renovation Lab

Renovation Lab is a Python add-on for planning, documenting and measuring renovation work in FreeCAD's **BIM** workbench. A hosted window cuts its wall even when the window is hidden. The add-on keeps the original and revised BIM geometry in one document so each state can be shown and drawn, and the wall material to remove or add can be measured. Moving an opening can require both demolition and infill even when the total wall volume stays the same.

## Install

Renovation Lab was tested with FreeCAD 26.3.0. It adds a **Lifecycle** menu to FreeCAD's built-in **BIM** workbench.

### Addon Manager

1. Open **Tools → Addon Manager**. In the Addon Manager settings, add a **Custom repository** with URL `https://github.com/eleknader/freecad-renovation-lab` and branch `main`.
2. Find **Renovation Lab** and choose **Install**. Include **Other** in the add-on type filter if needed.
3. Restart FreeCAD, activate **BIM**, and open **Manage → Lifecycle**. Use **Addon Manager** for updates.

### Manual installation

1. Clone the repository or download and extract its ZIP archive. The extracted directory should contain `package.xml` and `freecad/` at the top level.
2. Open **View → Panels → Python console** in FreeCAD and enter the following to locate the active user add-on directory.

   ```python
   from pathlib import Path
   print(Path(App.getUserAppDataDir()) / "Mod")
   ```

3. Create that `Mod` directory if needed. Put the extracted repository in it as a subdirectory, for example `Mod/RenovationLab/package.xml`. For an existing installation linked to the former `addon/` directory, point the link to the repository root.
4. Restart FreeCAD, activate **BIM**, and open **Manage → Lifecycle**.

## Try it in FreeCAD

1. Open the example and choose **Manage → Lifecycle → Set Active Phase…**. Switch between **Original** and **Window change**. [Wall with one window.FCStd](examples/Wall%20with%20one%20window.FCStd)
2. Select **Window change** in the model tree and choose **Manage → Lifecycle → Phase Summary…**. The report shows **0.080 m³ of demolition** and **0.040 m³ of infill**. Double-click the opening row in the report to select its source in the model tree. Double-click the source in the model tree to show the change in 3D. The example also includes the original elevation and a TechDraw change drawing.

## Current scope

- **Model in BIM.** Create named phases and edit hosted windows using their native properties. Windows in the same straight, single-layer wall share one wall version per phase. Move the wall and its hosted windows across all versions in one Undo step.
- **Stage opening work.** Add an empty opening, fit a native window into it, or remove a window while keeping or closing its aperture. Opening operations create the target phase's wall version when needed.
- **Stage building work.** Record additions, revisions and removals for independent BIM walls, slabs, structural elements and trusses. Track a floor replacement as demolition and new construction even when the footprint stays the same.
- **Inspect and document the work.** Open a phase summary to see wall quantities and jump to each opening change. Toggle demolition and infill in 3D and use opening changes as sources for TechDraw views.
- **Exchange a wall phase.** Export one lifecycle wall with all its hosted openings and windows as IFC4.3. The wall, openings and retained windows keep their identities across snapshots. Replacement windows receive separate identities.

[Lifecycle workflow](docs/lifecycle-workflow.md) · [Development roadmap](docs/TODO.md)
