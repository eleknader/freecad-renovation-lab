"""Register Renovation Lab's commands in the BIM workbench."""

import os

import FreeCADGui as Gui

DEVELOPMENT = os.environ.get("RENOVATION_DEV") == "1"
RELOAD_COMMAND = "RenovationLab_ReloadCode"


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
            items = [
                {"insert": "RenovationLab_ModifyOpening", "menuItem": "Arch_Window", "after": ""},
                {"insert": "RenovationLab_CompareWallPhases",
                 "menuItem": "RenovationLab_ModifyOpening", "after": ""},
                {"insert": "RenovationLab_ExportOpeningPhase",
                 "menuItem": "RenovationLab_CompareWallPhases", "after": ""},
                {"insert": "RenovationLab_CreateOpeningHistory",
                 "menuItem": "RenovationLab_ExportOpeningPhase", "after": ""},
                {"insert": "RenovationLab_ShowOpeningHistoryPhase",
                 "menuItem": "RenovationLab_CreateOpeningHistory", "after": ""},
            ]
            if DEVELOPMENT:
                items.append({"append": RELOAD_COMMAND, "menuItem": "Arch_Window"})
            return items
        return []

    def modifyToolBars(self):
        if self._in_bim():
            return [{"insert": "RenovationLab_ModifyOpening", "toolItem": "Arch_Window"}]
        return []


Gui.addCommand("RenovationLab_ModifyOpening", CommandBinding("ModifyOpening"))
Gui.addCommand("RenovationLab_CompareWallPhases", CommandBinding("CompareWallPhases"))
Gui.addCommand("RenovationLab_ExportOpeningPhase", CommandBinding("ExportOpeningPhase"))
Gui.addCommand("RenovationLab_CreateOpeningHistory", CommandBinding("CreateOpeningHistory"))
Gui.addCommand("RenovationLab_ShowOpeningHistoryPhase", CommandBinding("ShowOpeningHistoryPhase"))
if DEVELOPMENT:
    from .devtools import ReloadCode

    Gui.addCommand(RELOAD_COMMAND, ReloadCode())
Gui.addWorkbenchManipulator(BIMRenovationTools())
