"""Register Renovation Lab's commands in the BIM workbench."""

import os

import FreeCADGui as Gui

from .lifecycle import install_membership_observer

DEVELOPMENT = os.environ.get("RENOVATION_DEV") == "1"
RELOAD_COMMAND = "RenovationLab_ReloadCode"
LIFECYCLE_COMMANDS = (
    "RenovationLab_CreatePhase", "RenovationLab_PhaseProperties", "RenovationLab_AssignObjectsToPhase",
    "RenovationLab_AddElementsInPhase", "RenovationLab_ChangeElementInPhase", "RenovationLab_RemoveElementsInPhase",
    "RenovationLab_CreateWindowVersion", "RenovationLab_SetActivePhase", "RenovationLab_MoveWallHistory",
    "RenovationLab_AddOpeningInPhase", "RenovationLab_FitWindowInPhase", "RenovationLab_RemoveWindowInPhase",
    "RenovationLab_FillOpeningInPhase",
    "RenovationLab_ShowPhaseSummary", "RenovationLab_ShowPhaseChanges", "RenovationLab_ExportPhase",
)
if DEVELOPMENT:
    LIFECYCLE_COMMANDS += ("RenovationLab_CreateChangeDrawing",)


class CommandBinding:
    """Keep FreeCAD's command registration while refreshing its Python implementation."""

    def __init__(self, class_name):
        self.class_name = class_name
        self.command = None

    def _implementation(self):
        from . import commands

        command_class = getattr(commands, self.class_name)
        if type(self.command) is not command_class:
            self.command = command_class()
        return self.command

    def GetResources(self):
        return self._implementation().GetResources()

    def IsActive(self):
        return self._implementation().IsActive()

    def Activated(self):
        return self._implementation().Activated()


class BIMRenovationTools:
    @staticmethod
    def _in_bim():
        active = Gui.activeWorkbench()
        return Gui.listWorkbenches().get("BIMWorkbench") is active and active is not None

    def modifyMenuBar(self):
        if self._in_bim():
            items = [{"insert": "RenovationLab_Lifecycle", "menuItem": "BIM_ProjectManager",
                      "after": ""}]
            if DEVELOPMENT:
                items.append({"append": RELOAD_COMMAND, "menuItem": "BIM_ProjectManager"})
            return items
        return []


class LifecycleMenu:
    def GetCommands(self):
        return LIFECYCLE_COMMANDS

    def GetResources(self):
        return {"MenuText": "Lifecycle", "ToolTip": "Manage the project's building lifecycle phases."}

    def IsActive(self):
        return True


Gui.addCommand("RenovationLab_CreatePhase", CommandBinding("CreatePhase"))
Gui.addCommand("RenovationLab_PhaseProperties", CommandBinding("PhaseProperties"))
Gui.addCommand("RenovationLab_AssignObjectsToPhase", CommandBinding("AssignObjectsToPhase"))
Gui.addCommand("RenovationLab_AddElementsInPhase", CommandBinding("AddElementsInPhase"))
Gui.addCommand("RenovationLab_ChangeElementInPhase", CommandBinding("ChangeElementInPhase"))
Gui.addCommand("RenovationLab_RemoveElementsInPhase", CommandBinding("RemoveElementsInPhase"))
Gui.addCommand("RenovationLab_CreateWindowVersion", CommandBinding("CreateWindowVersion"))
Gui.addCommand("RenovationLab_SetActivePhase", CommandBinding("SetActivePhase"))
Gui.addCommand("RenovationLab_MoveWallHistory", CommandBinding("MoveWallHistory"))
Gui.addCommand("RenovationLab_AddOpeningInPhase", CommandBinding("AddOpeningInPhase"))
Gui.addCommand("RenovationLab_FitWindowInPhase", CommandBinding("FitWindowInPhase"))
Gui.addCommand("RenovationLab_RemoveWindowInPhase", CommandBinding("RemoveWindowInPhase"))
Gui.addCommand("RenovationLab_FillOpeningInPhase", CommandBinding("FillOpeningInPhase"))
Gui.addCommand("RenovationLab_ShowPhaseSummary", CommandBinding("ShowPhaseSummary"))
Gui.addCommand("RenovationLab_ShowPhaseChanges", CommandBinding("ShowPhaseChanges"))
Gui.addCommand("RenovationLab_CreateChangeDrawing", CommandBinding("CreateChangeDrawing"))
Gui.addCommand("RenovationLab_ExportPhase", CommandBinding("ExportWindowPhase"))
Gui.addCommand("RenovationLab_Lifecycle", LifecycleMenu())

# Retain existing command IDs for automation and older project macros.
Gui.addCommand("RenovationLab_ModifyOpening", CommandBinding("ModifyOpening"))
Gui.addCommand("RenovationLab_CompareWallPhases", CommandBinding("CompareWallPhases"))
Gui.addCommand("RenovationLab_ExportOpeningPhase", CommandBinding("ExportOpeningPhase"))
Gui.addCommand("RenovationLab_CreateOpeningHistory", CommandBinding("CreateOpeningHistory"))
Gui.addCommand("RenovationLab_ShowOpeningHistoryPhase", CommandBinding("ShowOpeningHistoryPhase"))
if DEVELOPMENT:
    from .devtools import ReloadCode

    Gui.addCommand(RELOAD_COMMAND, ReloadCode())
Gui.addWorkbenchManipulator(BIMRenovationTools())
install_membership_observer()
