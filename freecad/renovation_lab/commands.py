"""Renovation commands exposed in FreeCAD BIM."""

import FreeCAD as App
import FreeCADGui as Gui


def _selection(count=None):
    document = App.ActiveDocument
    if document is None or Gui.Control.activeDialog():
        return []
    selection = Gui.Selection.getSelection()
    if (count is None or len(selection) == count) and all(obj.Document == document for obj in selection):
        return selection
    return []


def _selected_object():
    selection = _selection(1)
    return selection[0] if selection else None


def _edit_phase_details(phase=None):
    from PySide import QtWidgets

    from .lifecycle import create_phase, edit_phase

    doc = App.ActiveDocument
    title = "Phase Properties" if phase else "Create Phase"
    dialog = QtWidgets.QDialog(Gui.getMainWindow())
    dialog.setObjectName("RenovationLifecyclePhaseDialog")
    dialog.setWindowTitle(title)
    form = QtWidgets.QFormLayout(dialog)
    name = QtWidgets.QLineEdit(phase.Label if phase else "")
    name.setObjectName("LifecyclePhaseName")
    date = QtWidgets.QLineEdit(phase.EffectiveDate if phase else "")
    date.setObjectName("LifecycleEffectiveDate")
    note = QtWidgets.QPlainTextEdit(phase.Description if phase else "")
    note.setObjectName("LifecycleDescription")
    form.addRow("Name", name)
    form.addRow("Date or year", date)
    form.addRow("Description", note)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok |
                                         QtWidgets.QDialogButtonBox.Cancel)
    accept = buttons.button(QtWidgets.QDialogButtonBox.Ok)
    accept.setEnabled(bool(name.text().strip()))
    name.textChanged.connect(lambda value: accept.setEnabled(bool(value.strip())))
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    name.setFocus()
    result = dialog.exec()
    values = name.text(), date.text(), note.toPlainText()
    dialog.deleteLater()
    if result != QtWidgets.QDialog.Accepted:
        return

    try:
        if phase:
            edit_phase(phase, *values)
        else:
            created = create_phase(doc, *values)
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(created)
    except (ValueError, RuntimeError) as error:
        QtWidgets.QMessageBox.warning(Gui.getMainWindow(), title, str(error))


class CreatePhase:
    def GetResources(self):
        return {"MenuText": "Create Phase…", "ToolTip": "Add a phase to the project's lifecycle."}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        if self.IsActive():
            _edit_phase_details()


class PhaseProperties:
    def GetResources(self):
        return {"MenuText": "Phase Properties…", "ToolTip": "Edit the selected phase's details."}

    def IsActive(self):
        from .lifecycle import is_phase

        return is_phase(_selected_object())

    def Activated(self):
        if self.IsActive():
            _edit_phase_details(_selected_object())


class ShowPhaseSummary:
    def GetResources(self):
        return {"MenuText": "Phase Summary…",
                "ToolTip": "Review the phase's wall quantities and select their opening changes."}

    def IsActive(self):
        from .lifecycle import is_phase

        return is_phase(_selected_object())

    def Activated(self):
        from .lifecycle import is_phase
        from .phase_summary_dialog import show_phase_summary

        phase = _selected_object()
        if is_phase(phase):
            show_phase_summary(phase)


def _phase_options(phases):
    return {f"{phase.LifecycleOrder}. {phase.Label}": phase for phase in phases}


def _select_object(obj):
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj)


class AssignObjectsToPhase:
    def GetResources(self):
        return {
            "MenuText": "Assign Objects to Phase…",
            "ToolTip": "Create an editable phase version for a hosted window or assign phase membership.",
        }

    @staticmethod
    def _objects():
        from .element_history import manages_element
        from .lifecycle import is_bim_element

        doc = App.ActiveDocument
        if doc is None or Gui.Control.activeDialog():
            return []
        selection = Gui.Selection.getSelection()
        if selection and all(obj.Document == doc and is_bim_element(obj)
                             and not (manages_element(obj) or getattr(obj, "LifecycleSource", None)
                                      or getattr(obj, "FillsOpening", None)
                                      or getattr(obj, "LifecycleOpening", False)) for obj in selection):
            return selection
        return []

    def IsActive(self):
        from .lifecycle import phases

        return bool(self._objects() and phases(App.ActiveDocument))

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .lifecycle import assign_phase, phases
        from .window_version import create_window_version, window_version_phases

        objects = self._objects()
        if not objects:
            return
        doc = App.ActiveDocument
        available = phases(doc)
        if not available:
            return
        window = objects[0] if len(objects) == 1 else None
        versions = _phase_options(window_version_phases(window))
        existing = getattr(window, "LifecyclePhase", None)
        options = {f"{label} · Editable window version": (phase, True)
                   for label, phase in versions.items()}
        options["Original (no phase)"] = (None, False)
        options.update({f"{label} · Membership only": (phase, False)
                        for label, phase in _phase_options(available).items()})
        if versions:
            current = next((index for index, phase in enumerate(versions.values()) if phase == existing), 0)
        else:
            current = next((index for index, (phase, _) in enumerate(options.values())
                            if all(getattr(obj, "LifecyclePhase", None) == phase for obj in objects)), 0)
        parent = Gui.getMainWindow()
        title = "Assign Objects to Phase"
        label, accepted = QtWidgets.QInputDialog.getItem(parent, title, "Phase action", list(options), current, False)
        if accepted:
            try:
                phase, make_version = options[label]
                if make_version:
                    _select_object(create_window_version(window, phase))
                else:
                    assign_phase(doc, objects, phase)
            except (ValueError, RuntimeError, Part.OCCError) as error:
                QtWidgets.QMessageBox.warning(parent, title, str(error))


class CreateWindowVersion:
    def GetResources(self):
        return {
            "MenuText": "Create Window Version…",
            "ToolTip": "Create an editable window and host for a lifecycle phase.",
            "Pixmap": ":/icons/Arch_Window.svg",
        }

    def IsActive(self):
        from .window_version import window_version_phases

        return bool(window_version_phases(_selected_object()))

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .window_version import create_window_version, window_version_phases

        window = _selected_object()
        options = _phase_options(window_version_phases(window))
        if not options:
            return
        parent = Gui.getMainWindow()
        title = "Create Window Version"
        label, accepted = QtWidgets.QInputDialog.getItem(parent, title, "Phase", list(options), 0, False)
        if accepted:
            try:
                version = create_window_version(window, options[label])
            except (ValueError, RuntimeError, Part.OCCError) as error:
                QtWidgets.QMessageBox.warning(parent, title, str(error))
                return
            _select_object(version)


def _window_phase_options(doc):
    from .lifecycle import phases

    return {"Original": None, **_phase_options(phases(doc))}


def _opening_action_dialog(selected, *, operation="add"):
    import Part
    from PySide import QtWidgets

    from .phase_openings import action_phases, add_opening, fill_opening, fit_window, fitting_phases, removal_phases, remove_window

    removal = operation == "remove"
    fitting = operation == "fit"
    closing = operation == "close"
    if removal or closing:
        available = removal_phases(selected, opening=closing)
    else:
        available = fitting_phases(selected) if fitting else action_phases(selected)
    options = _phase_options(available)
    if not options:
        return
    parent = Gui.getMainWindow()
    title = {"add": "Add Opening in Phase", "fit": "Fit Window in Phase",
             "remove": "Remove Window in Phase", "close": "Fill Opening in Phase"}[operation]
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle(title)
    form = QtWidgets.QFormLayout(dialog)
    form.addRow({"add": "Wall", "fit": "Opening", "remove": "Window", "close": "Opening"}[operation],
                QtWidgets.QLabel(selected.Label))
    phase = QtWidgets.QComboBox()
    phase.addItems(list(options))
    if fitting:
        current = getattr(selected, "LifecyclePhase", None)
        next_phase = next((index for index, value in enumerate(options.values()) if value != current), 0)
        phase.setCurrentIndex(next_phase)
    form.addRow("Phase", phase)
    fields = {}
    if removal:
        outcome = QtWidgets.QComboBox()
        outcome.addItems(["Keep Opening", "Fill Opening"])
        form.addRow("Opening after removal", outcome)
    elif closing:
        form.addRow(QtWidgets.QLabel("The wall aperture will be closed and any window in it will be removed."))
    else:
        name = QtWidgets.QLineEdit("Window" if fitting else "Opening")
        form.addRow("Name", name)
    if operation == "add":
        for key, label, value, minimum in (("width", "Width", 1200, 0.01), ("height", "Height", 1000, 0.01),
                                            ("left", "Distance from wall left end", 1000, 0),
                                            ("sill", "Height above wall base", 800, 0)):
            field = QtWidgets.QDoubleSpinBox()
            field.setRange(minimum, 1e6)
            field.setDecimals(2)
            field.setSuffix(" mm")
            field.setValue(value)
            fields[key] = field
            form.addRow(label, field)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    try:
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            chosen = options[phase.currentText()]
            if removal:
                obj = remove_window(selected, chosen, keep_opening=outcome.currentIndex() == 0)
            elif closing:
                obj = fill_opening(selected, chosen)
            elif fitting:
                obj = fit_window(selected, chosen, name=name.text())
            else:
                obj = add_opening(selected, chosen, name=name.text(),
                                  **{key: field.value() for key, field in fields.items()})
            _select_object(obj)
    except (ValueError, RuntimeError, Part.OCCError) as error:
        QtWidgets.QMessageBox.warning(parent, title, str(error))
    finally:
        dialog.deleteLater()


class AddOpeningInPhase:
    def GetResources(self):
        return {"MenuText": "Add Opening in Phase…", "ToolTip": "Create an empty opening in a selected wall phase."}

    def IsActive(self):
        from .phase_openings import action_phases

        return bool(action_phases(_selected_object()))

    def Activated(self):
        if self.IsActive():
            _opening_action_dialog(_selected_object())


class RemoveWindowInPhase:
    def GetResources(self):
        return {"MenuText": "Remove Window in Phase…", "ToolTip": "Remove a window while preserving earlier phases."}

    def IsActive(self):
        from .phase_openings import removal_phases

        return bool(removal_phases(_selected_object()))

    def Activated(self):
        if self.IsActive():
            _opening_action_dialog(_selected_object(), operation="remove")


class FillOpeningInPhase:
    def GetResources(self):
        return {"MenuText": "Fill Opening in Phase…", "ToolTip": "Close an aperture while preserving earlier phases."}

    def IsActive(self):
        from .phase_openings import removal_phases

        return bool(removal_phases(_selected_object(), opening=True))

    def Activated(self):
        if self.IsActive():
            _opening_action_dialog(_selected_object(), operation="close")


class FitWindowInPhase:
    def GetResources(self):
        return {"MenuText": "Fit Window in Phase…", "ToolTip": "Install a window in an existing empty BIM opening."}

    def IsActive(self):
        from .phase_openings import fitting_phases

        return bool(fitting_phases(_selected_object()))

    def Activated(self):
        if self.IsActive():
            _opening_action_dialog(_selected_object(), operation="fit")


class ElementWork:
    def GetResources(self):
        return {"MenuText": f"{self.action} {'Element' if self.action == 'Change' else 'Elements'} in Phase…",
                "ToolTip": self.instructions}

    def IsActive(self):
        from .element_history import element_action_phases

        return bool(element_action_phases(_selection(), self.action))

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .element_history import element_action_phases, record_element_work

        objects = _selection()
        options = _phase_options(element_action_phases(objects, self.action))
        if not options:
            return
        title = self.GetResources()["MenuText"].removesuffix("…")
        parent = Gui.getMainWindow()
        labels = " → ".join(obj.Label for obj in objects) if self.action == "Change" else "\n".join(obj.Label for obj in objects)
        name, accepted = QtWidgets.QInputDialog.getItem(parent, title, labels + "\n\nPhase", list(options), 0, False)
        if accepted:
            try:
                _select_object(record_element_work(objects, options[name], self.action)[0])
            except (ValueError, RuntimeError, Part.OCCError) as error:
                QtWidgets.QMessageBox.warning(parent, title, str(error))


class AddElementsInPhase(ElementWork):
    action = "Add"
    instructions = "Select the new native BIM elements to introduce in this phase."


class ChangeElementInPhase(ElementWork):
    action = "Change"
    instructions = "Select the current BIM element, then its independently modelled revision."


class RemoveElementsInPhase(ElementWork):
    action = "Remove"
    instructions = "Select the native BIM elements to remove while preserving their earlier states."


class SetActivePhase:
    def GetResources(self):
        return {
            "MenuText": "Set Active Phase…",
            "ToolTip": "Show the BIM element and opening states for the selected lifecycle phase.",
        }

    def IsActive(self):
        from .lifecycle import phases

        doc = App.ActiveDocument
        return doc is not None and not Gui.Control.activeDialog() and bool(phases(doc))

    def Activated(self):
        from PySide import QtWidgets

        from .window_version import show_window_phase

        if not self.IsActive():
            return
        doc = App.ActiveDocument
        parent = Gui.getMainWindow()
        options = _window_phase_options(doc)
        label, accepted = QtWidgets.QInputDialog.getItem(
            parent, "Set Active Phase", "Phase", list(options), 0, False
        )
        if accepted:
            show_window_phase(doc, options[label])
            Gui.Selection.clearSelection()


class MoveWallHistory:
    def GetResources(self):
        return {
            "MenuText": "Move Wall in All Phases…",
            "ToolTip": "Move a wall, its lifecycle versions and hosted windows by the same distance.",
        }

    def IsActive(self):
        from .window_version import is_versioned_wall

        return is_versioned_wall(_selected_object())

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .window_version import is_versioned_wall, move_wall_history

        wall = _selected_object()
        if not is_versioned_wall(wall):
            return
        parent = Gui.getMainWindow()
        title = "Move Wall in All Phases"
        dialog = QtWidgets.QDialog(parent)
        dialog.setWindowTitle(title)
        form = QtWidgets.QFormLayout(dialog)
        fields = []
        for axis in "XYZ":
            field = QtWidgets.QDoubleSpinBox(dialog)
            field.setRange(-1e9, 1e9)
            field.setDecimals(3)
            field.setSuffix(" mm")
            form.addRow(f"{axis} offset", field)
            fields.append(field)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok |
                                             QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        accepted = dialog.exec() == QtWidgets.QDialog.Accepted
        offset = App.Vector(*(field.value() for field in fields))
        dialog.deleteLater()
        if accepted:
            try:
                move_wall_history(wall, offset)
            except (ValueError, RuntimeError, Part.OCCError) as error:
                QtWidgets.QMessageBox.warning(parent, title, str(error))


class ShowPhaseChanges:
    def GetResources(self):
        return {
            "MenuText": "Show Phase Changes",
            "ToolTip": "Show retained, demolished and infill wall geometry in 3D.",
        }

    def IsActive(self):
        from .phase_changes import change_window

        return change_window(_selected_object()) is not None

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .phase_changes import change_window, show_phase_change_solids

        window = change_window(_selected_object())
        if window is None:
            return
        try:
            show_phase_change_solids(window)
        except (ValueError, RuntimeError, Part.OCCError) as error:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), "Show Phase Changes", str(error))
            return
        Gui.activateView("Gui::View3DInventor", True)


class CreateChangeDrawing:
    def GetResources(self):
        return {
            "MenuText": "Create Change Drawing…",
            "ToolTip": "Draw and measure wall demolition and infill for the selected window version.",
        }

    def IsActive(self):
        from .phase_changes import change_window

        return change_window(_selected_object()) is not None

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .drawing import phase_change_elevation
        from .phase_changes import change_window, phase_change_result, show_phase_changes

        window = change_window(_selected_object())
        if window is None:
            return
        parent = Gui.getMainWindow()
        title = "Create Change Drawing"
        result = phase_change_result(window)
        page = None
        if result is None or phase_change_elevation(result) is None:
            options = {"New TechDraw sheet": None}
            options.update({f"{obj.Label} ({obj.Name})": obj for obj in window.Document.Objects
                            if obj.isDerivedFrom("TechDraw::DrawPage") and obj.Template})
            choice, accepted = QtWidgets.QInputDialog.getItem(
                parent, title, "TechDraw sheet", list(options), 0, False
            )
            if not accepted:
                return
            page = options[choice]

        try:
            result, view = show_phase_changes(window, page)
        except (ValueError, RuntimeError, Part.OCCError) as error:
            QtWidgets.QMessageBox.warning(parent, title, str(error))
            return

        page = next((obj for obj in view.InList if obj.isDerivedFrom("TechDraw::DrawPage")), None)
        if page:
            page.ViewObject.show()
        demolition = result.DemolitionVolume.Value / 1e9
        infill = result.InfillVolume.Value / 1e9
        Gui.getMainWindow().statusBar().showMessage(
            f"{result.TargetPhase.Label}   Demolition {demolition:.3f} m³   Infill {infill:.3f} m³", 8000
        )


class ExportWindowPhase:
    def GetResources(self):
        return {
            "MenuText": "Export Wall Phase to IFC…",
            "ToolTip": "Export the wall and all its hosted openings and windows as an IFC4.3 snapshot.",
        }

    def IsActive(self):
        from .window_version import wall_phase_versions

        return len(wall_phase_versions(_selected_object())) > 1

    def Activated(self):
        import Part
        from PySide import QtWidgets

        from .exchange import export_window_phase
        from .window_version import version_for_phase, wall_phase_versions

        selected = _selected_object()
        versions = wall_phase_versions(selected)
        if len(versions) < 2:
            return
        options = {label: phase for label, phase in _window_phase_options(selected.Document).items()
                   if version_for_phase(versions, phase) is not None}
        title = "Export Wall Phase to IFC"
        parent = Gui.getMainWindow()
        current = getattr(selected, "LifecyclePhase", None)
        index = next((index for index, phase in enumerate(options.values()) if phase == current), 0)
        label, accepted = QtWidgets.QInputDialog.getItem(
            parent, title, "Phase", list(options), index, False
        )
        if not accepted:
            return
        phase = options[label]
        filename = (phase.Label if phase else "Original").replace("/", "_") + ".ifc"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(parent, title, filename, "IFC (*.ifc)")
        if path:
            if not path.lower().endswith(".ifc"):
                path += ".ifc"
            try:
                export_window_phase(selected, phase, path)
            except (ImportError, ValueError, RuntimeError, OSError, Part.OCCError) as error:
                QtWidgets.QMessageBox.warning(parent, title, str(error))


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
