# FreeCAD Renovation Lab

Renovation Lab is a Python add-on for planning, documenting and measuring renovation work in FreeCAD's **BIM** workbench. A hosted window cuts its wall even when the window is hidden. The add-on keeps the original and revised BIM geometry in one document so each state can be shown and drawn, and the wall material to remove or add can be measured. Moving an opening can require both demolition and infill even when the total wall volume stays the same.

## Try it in FreeCAD

1. Copy or link [`addon/`](addon/) into FreeCAD's active user `Mod` directory as `RenovationLab`. Restart FreeCAD and activate **BIM**. The prototype was tested with FreeCAD 26.3.0.
2. Open the example and choose **Manage → Lifecycle → Set Active Phase…**. Switch between **Original** and **Window change**. [Wall with one window.FCStd](examples/Wall%20with%20one%20window.FCStd)
3. Select **Window change** in the model tree and choose **Manage → Lifecycle → Phase Summary…**. The report shows **0.080 m³ of demolition** and **0.040 m³ of infill**. Double-click the opening row in the report to select its source in the model tree. Double-click the source in the model tree to show the change in 3D. The example also includes the original elevation and a TechDraw change drawing.

## Current scope

- **Model in BIM.** Create named phases and edit hosted windows using their native properties. Windows in the same straight, single-layer wall share one wall version per phase. Move the wall and its hosted windows across all versions in one Undo step.
- **Stage opening work.** Add an empty opening, fit a native window into an existing aperture, or record the removal of a wall-cutting window. Fitting a window creates the target phase's wall version when needed.
- **Inspect and document the work.** Open a phase summary to see wall quantities and jump to each opening change. Toggle demolition and infill in 3D and use opening changes as sources for TechDraw views.
- **Exchange a wall phase.** Export one lifecycle wall with all its hosted openings and windows as IFC4.3. The wall, openings and retained windows keep their identities across snapshots. Replacement windows receive separate identities.

[Lifecycle workflow](docs/lifecycle-workflow.md) · [Development roadmap](docs/TODO.md)
