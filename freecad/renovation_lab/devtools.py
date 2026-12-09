"""Development-only Python reload for the already registered commands."""

import importlib
from pathlib import Path
import sys

import FreeCAD as App
import FreeCADGui as Gui

# Reload dependencies before the modules that import from them.
RELOAD_ORDER = (
    "geometry", "opening", "drawing", "history", "lifecycle", "window_version",
    "phase_changes", "phase_openings", "element_history", "phase_summary", "phase_summary_dialog", "exchange",
    "opening_task", "commands",
)


def _task_open():
    document = Gui.activeDocument()
    return bool(Gui.Control.activeDialog() or (document and document.getInEdit()))


def reload_code():
    """Reload the loaded Renovation Lab implementation modules in place."""
    if _task_open():
        raise RuntimeError("Finish the active task before reloading Renovation Lab.")

    names = (f"{__package__}.{short_name}" for short_name in RELOAD_ORDER)
    modules = [sys.modules[name] for name in names if name in sys.modules]
    for module in modules:
        # A syntax error in one file should leave all the current modules usable.
        source = Path(module.__file__)
        compile(source.read_bytes(), str(source), "exec")
    importlib.invalidate_caches()
    for module in modules:
        importlib.reload(module)
    return tuple(module.__name__ for module in modules)


class ReloadCode:
    def GetResources(self):
        return {
            "MenuText": "Reload Renovation Lab Code",
            "ToolTip": "Reload the development Python code in this FreeCAD session.",
        }

    def IsActive(self):
        return not _task_open()

    def Activated(self):
        try:
            modules = reload_code()
        except Exception as error:
            App.Console.PrintError(f"Renovation Lab reload failed: {error}\n")
            return
        message = f"Renovation Lab code reloaded ({len(modules)} modules)."
        App.Console.PrintMessage(message + "\n")
        Gui.getMainWindow().statusBar().showMessage(message, 5000)
