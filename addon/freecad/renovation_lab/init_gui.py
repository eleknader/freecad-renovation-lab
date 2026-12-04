"""Register the native FreeCAD workbench."""

import FreeCADGui as Gui


class RenovationLabWorkbench(Gui.Workbench):
    MenuText = "Renovation Lab"
    ToolTip = "Experiments with renovation planning in FreeCAD BIM"

    def Initialize(self):
        from .commands import CompareWallPhases

        command = "RenovationLab_CompareWallPhases"
        Gui.addCommand(command, CompareWallPhases())
        self.appendMenu("Renovation Lab", [command])

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(RenovationLabWorkbench())
