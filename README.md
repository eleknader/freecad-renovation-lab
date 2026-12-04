# FreeCAD Renovation Lab

Renovation Lab is an experimental FreeCAD BIM workbench for planning building alterations, producing phase drawings, and estimating demolition and infill quantities. The first experiment compares a wall before and after a window opening is widened.

## Quick start on macOS

1. Install FreeCAD 26.3.0, the version used to test this workbench.
2. In the Command Palette, choose **Tasks: Run Task → FreeCAD: Open renovation lab**. FreeCAD opens a working copy of the reference model in the workspace's isolated `.freecad-dev/gui` profile.
3. Switch to the **Renovation Lab** workbench. In the model tree, expand **1 · Existing** and **3 · Proposed**. Select **Existing wall** first, then add **Proposed wall** to the selection. Run **Renovation Lab → Compare wall phases** and read the results in **Report view**.
4. Open **Phase Elevations · TechDraw** to see the existing, demolition, and proposed elevations on one sheet.

The supplied example yields **0.216 m³ of demolition**, **0 m³ of infill**, and **2.862 m³ of retained wall**.

## Run from the terminal

From the repository root, run the launcher or the reference-model check.

```bash
/bin/bash scripts/freecad-dev.sh gui
/bin/bash scripts/freecad-dev.sh check
```

The launcher defaults to `/Applications/FreeCAD.app`. Set `FREECAD_APP` to the path of another application bundle to test a different installation. The workbench uses FreeCAD's bundled Python environment. Restart the development instance after changing Python code.

The check also runs from VS Code as **FreeCAD: Check reference model**. It uses FreeCADCmd to test widening, comparing in reverse order, equal openings, and relocation. Model changes during the check stay in memory.

## Repository layout

| Path | Contents |
|---|---|
| [addon/](addon/) | FreeCAD workbench and volume comparison code |
| [scripts/](scripts/) | Isolated launcher and repeatable BIM reference check |
| [Window Opening Renovation – BIM](examples/Window%20Opening%20Renovation%20-%20BIM.FCStd) | Native BIM walls and windows with a TechDraw comparison sheet |

## Current scope

**Compare wall phases** is a read-only comparison of two native BIM walls representing the same wall in a shared coordinate system. The example includes manually prepared phase geometry and a TechDraw sheet. Automated phase management, opening changes, and drawing generation are planned work.
