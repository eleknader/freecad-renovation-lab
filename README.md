# FreeCAD Renovation Lab

Renovation Lab is a Python add-on for planning, documenting and measuring renovation work in FreeCAD's **BIM** workbench. A hosted window cuts its wall even when the window is hidden. The add-on keeps the original and revised BIM geometry in one document so each state can be shown and drawn, and the wall material to remove or add can be measured. Moving an opening can require both demolition and infill even when the total wall volume stays the same.

## Try it in FreeCAD

1. Copy or link [`addon/`](addon/) into FreeCAD's active user `Mod` directory as `RenovationLab`. Restart FreeCAD and activate **BIM**. The prototype was tested with FreeCAD 26.3.0.
2. Open the example and choose **Manage → Lifecycle → Set Active Phase…**. Switch between **Original** and **Window change**. [Wall with one window.FCStd](examples/Wall%20with%20one%20window.FCStd)
3. In the **Window change** phase, expand **Wall - Window change → Window - Window change**. Double-click the window's opening change to show **0.080 m³ of demolition** in red and **0.040 m³ of infill** in green. The example also includes the original elevation and a TechDraw change drawing.

## Current scope

- **Model in BIM.** Create named phases and edit hosted windows using their native properties. Windows in the same straight, single-layer wall share one wall version per phase. Move the wall and its hosted windows across all versions in one Undo step.
- **Inspect and document the work.** Toggle demolition and infill under each changed window. Read its quantities and use the opening changes as sources when creating views on a TechDraw sheet.
- **Exchange a wall phase.** Export one lifecycle wall with all its hosted openings and windows as IFC4.3. The wall, openings and retained windows keep their identities across snapshots. Replacement windows receive separate identities.

[Lifecycle workflow and roadmap](docs/lifecycle-workflow.md)
