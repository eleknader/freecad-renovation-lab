"""Renovation commands exposed in FreeCAD BIM."""

import FreeCAD as App
import FreeCADGui as Gui


def _selection(count):
    document = App.ActiveDocument
    if document is None or Gui.Control.activeDialog():
        return []
    selection = Gui.Selection.getSelection()
    if len(selection) == count and all(obj.Document == document for obj in selection):
        return selection
    return []


def _selected_object():
    selection = _selection(1)
    return selection[0] if selection else None


class CompareWallPhases:
    def GetResources(self):
        return {
            "MenuText": "Compare wall phases",
            "ToolTip": (
                "Select the existing BIM wall first and the proposed BIM wall second. "
                "Reads their solids and reports the volumes in the Report view."
            ),
        }

    @staticmethod
    def _walls():
        from .geometry import WALL_TYPES

        selection = _selection(2)
        if selection and all(getattr(obj, "IfcType", None) in WALL_TYPES for obj in selection):
            return selection
        return []

    def IsActive(self):
        return bool(self._walls())

    def Activated(self):
        selection = self._walls()
        if not selection:
            return

        import Part

        from .geometry import compare_walls

        existing, proposed = selection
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


class ModifyOpening:
    def GetResources(self):
        return {
            "MenuText": "Modify Opening",
            "ToolTip": "Select a hosted BIM window or opening to plan its renovation.",
            "Pixmap": ":/icons/Arch_Window.svg",
        }

    def IsActive(self):
        selected = _selected_object()
        if selected is None:
            return False
        from .opening import can_select

        return can_select(selected)

    def Activated(self):
        if self.IsActive():
            import Part

            from .opening_task import ModifyOpeningTask

            try:
                Gui.Control.showDialog(ModifyOpeningTask(_selected_object()))
            except (ValueError, RuntimeError, Part.OCCError) as error:
                App.Console.PrintError(f"Modify Opening: {error}\n")


class ExportOpeningPhase:
    def GetResources(self):
        return {
            "MenuText": "Export Opening Phase to IFC",
            "ToolTip": "Select an Opening modification and export its Existing or Proposed IFC snapshot.",
        }

    def IsActive(self):
        selected = _selected_object()
        return selected is not None and "OriginalOpening" in selected.PropertiesList

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .exchange import export_phase

        operation = _selected_object()
        if operation is None or not self.IsActive():
            return
        parent = Gui.getMainWindow()
        phase, accepted = QtWidgets.QInputDialog.getItem(
            parent, "Export Opening Phase to IFC", "Phase", ["Existing", "Proposed"], 0, False
        )
        if not accepted:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            parent, "Export Opening Phase to IFC", f"{phase}.ifc", "IFC (*.ifc)"
        )
        if path:
            try:
                export_phase(operation, phase, path)
            except (ImportError, ValueError, RuntimeError, OSError, Part.OCCError) as error:
                QtWidgets.QMessageBox.warning(parent, "Export Opening Phase to IFC", str(error))
