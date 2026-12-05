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
            "ToolTip": ("Select a BIM opening, its window or wall, "
                        "or the latest phase with an opening."),
            "Pixmap": ":/icons/Arch_Window.svg",
        }

    def IsActive(self):
        selected = _selected_object()
        if selected is None:
            return False
        from .history import can_append, phase_for_target
        from .opening import can_select

        phase = phase_for_target(selected)
        return can_append(phase) if phase is not None else can_select(selected)

    def Activated(self):
        if self.IsActive():
            import Part

            from .opening_task import ModifyOpeningTask

            try:
                Gui.Control.showDialog(ModifyOpeningTask(_selected_object()))
            except (ValueError, RuntimeError, Part.OCCError) as error:
                App.Console.PrintError(f"Modify Opening: {error}\n")


class CreateOpeningHistory:
    def GetResources(self):
        return {
            "MenuText": "Create Opening Phase History",
            "ToolTip": "Select a BIM window or its wall and create three opening phases.",
        }

    def IsActive(self):
        from .opening import can_select

        selected = _selected_object()
        return (selected is not None
                and not selected.Document.getObject("OpeningPhaseHistory")
                and can_select(selected))

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .history import create
        from .opening import resolve

        if not self.IsActive():
            return
        selected = _selected_object()
        title = "Create Opening Phase History"
        parent = Gui.getMainWindow()
        try:
            source = resolve(selected)
            installed = source.original.XLength
            centre = source.original.Center.x
            minimum = installed + 0.01
            maximum = 2 * min(centre - source.bounds.XMin, source.bounds.XMax - centre) - 0.01
            if maximum < minimum:
                raise ValueError("There is no room to widen the opening about its centre.")
            width, accepted = QtWidgets.QInputDialog.getDouble(
                parent, title, "Enlarged opening width (mm)", min(installed + 600, maximum),
                minimum, maximum, 2,
            )
            if accepted:
                create(selected, width)
                Gui.Selection.clearSelection()
        except (ValueError, RuntimeError, Part.OCCError) as error:
            QtWidgets.QMessageBox.warning(parent, title, str(error))


class ShowOpeningHistoryPhase:
    def GetResources(self):
        return {
            "MenuText": "Show Opening History Phase",
            "ToolTip": "Select an opening history phase to display it in the 3D model.",
        }

    def IsActive(self):
        from .history import history_for

        return history_for(_selected_object()) is not None

    def Activated(self):
        from .history import show_phase

        if self.IsActive():
            show_phase(_selected_object())


class ExportOpeningPhase:
    def GetResources(self):
        return {
            "MenuText": "Export Opening Phase to IFC",
            "ToolTip": "Select an opening modification or an opening history phase.",
        }

    def IsActive(self):
        from .history import history_for

        selected = _selected_object()
        return selected is not None and ("OriginalOpening" in selected.PropertiesList
                                         or history_for(selected) is not None)

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .exchange import export_history_phase, export_phase
        from .history import is_phase

        if not self.IsActive():
            return
        selected = _selected_object()
        parent = Gui.getMainWindow()
        if is_phase(selected):
            phase = selected.Label
        else:
            phase, accepted = QtWidgets.QInputDialog.getItem(
                parent, "Export Opening Phase to IFC", "Phase", ["Existing", "Proposed"], 0, False
            )
            if not accepted:
                return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            parent, "Export Opening Phase to IFC", phase.replace("/", "_") + ".ifc", "IFC (*.ifc)"
        )
        if path:
            try:
                if is_phase(selected):
                    export_history_phase(selected, path)
                else:
                    export_phase(selected, phase, path)
            except (ImportError, ValueError, RuntimeError, OSError, Part.OCCError) as error:
                QtWidgets.QMessageBox.warning(parent, "Export Opening Phase to IFC", str(error))
