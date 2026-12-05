"""BIM Tasks panel for staging and applying an opening modification."""

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtWidgets

from .history import append_phase, phase_for_target, phase_source
from .opening import Dimensions, apply, evaluate, resolve


class ModifyOpeningTask:
    def __init__(self, selected):
        phase = phase_for_target(selected)
        target = phase if phase is not None else selected
        source = phase_source(phase) if phase is not None else resolve(selected)
        self.document = target.Document
        self.selection = target.Name
        self.signature = source.signature()
        starting = source.initial_dimensions()
        self.form = QtWidgets.QWidget()
        self.form.setObjectName("RenovationModifyOpening")
        self.form.setWindowTitle("Modify Opening")
        layout = QtWidgets.QFormLayout(self.form)
        layout.addRow("Wall", QtWidgets.QLabel(source.wall.Label))
        self.phase_name = None
        if phase is not None:
            layout.addRow("Previous phase", QtWidgets.QLabel(phase.Label))
            self.phase_name = QtWidgets.QLineEdit(f"Phase {phase.OpeningHistoryOrder + 1}")
            self.phase_name.setObjectName("RenovationPhaseName")
            layout.addRow("New phase name", self.phase_name)
        else:
            layout.addRow("Phase", QtWidgets.QLabel("Renovation"))
        original = source.original
        layout.addRow("Original opening", QtWidgets.QLabel(
            f"{original.XLength:g} × {original.ZLength:g} mm"
        ))
        self.fields = []
        for label, value in (("Width", starting.width), ("Height", starting.height),
                             ("Horizontal offset", starting.shift), ("Sill height", starting.sill)):
            field = QtWidgets.QLineEdit(f"{value:g} mm")
            field.textChanged.connect(self.preview)
            self.fields.append(field)
            layout.addRow(label, field)
        self.fields[2].setToolTip("Distance from the original opening centre along the wall.")
        self.fields[3].setToolTip("Height above the base of the wall.")
        self.filling = QtWidgets.QComboBox()
        self.filling.addItems(["Replace window", "Leave open"])
        self.filling.setCurrentIndex(0 if starting.replace_window else 1)
        self.filling.currentIndexChanged.connect(self.preview)
        layout.addRow("Proposed filling", self.filling)
        self.quantities = QtWidgets.QLabel()
        self.quantities.setWordWrap(True)
        layout.addRow(self.quantities)
        self.preview()

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def reject(self):
        return True

    def _values(self):
        if self.document != App.ActiveDocument or Gui.activeWorkbench().name() != "BIMWorkbench":
            raise ValueError("Return to the source document in the BIM workbench.")
        selected = self.document.getObject(self.selection)
        source = None
        if selected is not None:
            source = phase_source(selected) if self.phase_name is not None else resolve(selected)
        if source is None or source.signature() != self.signature:
            raise ValueError("The opening changed. Reopen Modify Opening to reload it.")
        values = []
        for field in self.fields:
            quantity = App.Units.Quantity(field.text())
            if quantity.Unit == App.Units.Unit():
                quantity = App.Units.Quantity(quantity.Value, App.Units.Length)
            if quantity.Unit != App.Units.Length:
                raise ValueError("Enter an opening length, such as 1500 mm.")
            values.append(quantity.Value)
        return selected, source, Dimensions(*values, replace_window=self.filling.currentIndex() == 0)

    def preview(self, *_):
        try:
            _, source, dimensions = self._values()
            volumes, *_ = evaluate(source, dimensions)
        except (ValueError, RuntimeError, TypeError, Part.OCCError) as error:
            self.quantities.setText(str(error))
            return
        self.quantities.setText(
            f"Demolition {volumes.demolition_m3:.3f} m³\n"
            f"Infill {volumes.infill_m3:.3f} m³\n"
            f"Retained {volumes.retained_m3:.3f} m³"
        )

    def accept(self):
        try:
            selected, _, dimensions = self._values()
            if self.phase_name is None:
                apply(selected, dimensions)
            else:
                append_phase(selected, self.phase_name.text(), dimensions)
                Gui.Selection.clearSelection()
        except (ValueError, RuntimeError, TypeError, Part.OCCError) as error:
            self.quantities.setText(str(error))
            return False
        return True
