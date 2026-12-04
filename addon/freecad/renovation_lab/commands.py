"""Commands exposed by the experimental workbench."""

import FreeCAD as App
import FreeCADGui as Gui
import Part

from .geometry import compare_walls


class CompareWallPhases:
    def GetResources(self):
        return {
            "MenuText": "Compare wall phases",
            "ToolTip": (
                "Select the existing BIM wall first and the proposed BIM wall second. "
                "Reads their solids and reports the volumes in the Report view."
            ),
        }

    def IsActive(self):
        selection = Gui.Selection.getSelection()
        return len(selection) == 2 and all(
            getattr(obj, "IfcType", None) in ("Wall", "Wall Standard Case")
            for obj in selection
        )

    def Activated(self):
        if not self.IsActive():
            return
        existing, proposed = Gui.Selection.getSelection()
        try:
            volumes = compare_walls(existing, proposed)
        except (ValueError, Part.OCCError) as error:
            App.Console.PrintError(f"Renovation Lab: {error}\n")
            return

        App.Console.PrintMessage(
            f"Wall phases: {existing.Label} → {proposed.Label}\n"
            f"  Retained:   {volumes.retained_m3:.6f} m³\n"
            f"  Demolition: {volumes.demolition_m3:.6f} m³\n"
            f"  Infill:     {volumes.infill_m3:.6f} m³\n"
        )
