"""Show a phase's quantities with links back to the BIM model tree."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from .lifecycle import is_phase
from .phase_summary import phase_summary


def _format_m3(value):
    return f"{value:.6f}".rstrip("0").rstrip(".")


class PhaseSummaryDialog(QtWidgets.QDialog):
    def __init__(self, phase):
        super().__init__(Gui.getMainWindow())
        self.setObjectName("RenovationPhaseSummary")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.resize(820, 400)

        layout = QtWidgets.QVBoxLayout(self)
        self.totals = QtWidgets.QLabel(textFormat=QtCore.Qt.PlainText)
        self.status = QtWidgets.QLabel(textFormat=QtCore.Qt.PlainText, wordWrap=True)
        layout.addWidget(self.totals)
        layout.addWidget(self.status)

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Element / work", "Demolition (m³)", "Added (m³)", "Retained (m³)"])
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for column in range(1, 4):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeToContents)
        self.tree.currentItemChanged.connect(self._selection_changed)
        self.tree.itemDoubleClicked.connect(lambda *_: self._select_source())
        layout.addWidget(self.tree)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        self.select_source = buttons.addButton("Select in Model", QtWidgets.QDialogButtonBox.ActionRole)
        self.select_source.setEnabled(False)
        self.select_source.clicked.connect(self._select_source)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

        self.refresh_timer = QtCore.QTimer(self, singleShot=True)
        self.refresh_timer.timeout.connect(self.refresh)
        self.set_phase(phase)
        App.addDocumentObserver(self)
        self.finished.connect(self._stop_observing)

    def set_phase(self, phase):
        self.document_name = phase.Document.Name
        self.phase_name = phase.Name
        self.refresh()

    def slotRecomputedDocument(self, doc):
        if doc.Name == self.document_name:
            self.refresh_timer.start(0)

    slotUndoDocument = slotRedoDocument = slotDeletedDocument = slotRecomputedDocument

    def slotDeletedObject(self, obj):
        if (obj.Name == self.phase_name or "ChangeWindow" in obj.PropertiesList
                or "LifecycleElementAction" in obj.PropertiesList):
            self.slotRecomputedDocument(obj.Document)

    def slotChangedObject(self, obj, prop):
        if prop == "Label" or (obj.Name == self.phase_name and prop == "EffectiveDate"):
            self.slotRecomputedDocument(obj.Document)

    def _stop_observing(self):
        self.refresh_timer.stop()
        App.removeDocumentObserver(self)

    def refresh(self):
        doc = App.listDocuments().get(self.document_name)
        if doc is None:
            self.close()
            return
        phase = doc.getObject(self.phase_name)
        current = self.tree.currentItem()
        selected_name = current.data(0, QtCore.Qt.UserRole) if current else None
        self.tree.clear()
        if not is_phase(phase):
            self.setWindowTitle("Phase Summary")
            self.totals.clear()
            self.status.setText("This phase is no longer available.")
            return

        self.setWindowTitle(f"Phase Summary — {phase.Label}")
        report = phase_summary(phase)
        rows = (*report.walls, *report.elements)
        has_unavailable = any(row.status for row in rows)
        has_totals = not rows or any(not row.status for row in rows)
        demolition, infill, retained = (_format_m3(value) if has_totals else "—" for value in (
            report.demolition_m3, report.infill_m3, report.retained_m3))
        self.totals.setText(
            f"Demolition  {demolition} m³     Added  {infill} m³     Retained  {retained} m³"
            + (f"     Windows removed  {report.windows_removed}" if report.windows_removed else "")
            + (f"     Windows installed  {report.windows_installed}" if report.windows_installed else "")
        )
        if has_unavailable:
            self.status.setText("Incomplete totals. Hover over the unavailable rows for details.")
        elif not rows:
            self.status.setText("This phase has no recorded work.")
        else:
            self.status.setText("Double-click a row to select its source in the model tree.")

        for wall in report.walls:
            numbers = (_format_m3(wall.demolition_m3), _format_m3(wall.infill_m3), _format_m3(wall.retained_m3))
            label = wall.wall.Label if wall.wall else "Unassigned openings"
            item = self._row(self.tree, label, wall.wall, numbers, wall.status, selected_name)
            for opening in wall.openings:
                if (opening.status or opening.demolition_m3 or opening.infill_m3
                        or getattr(opening.window, "RemovedWindow", None)
                        or getattr(opening.window, "FillsOpening", None)):
                    result = opening.result
                    target = result if result is not None and result.ViewObject.ShowInTree else opening.window
                    label = f"Install {target.Label}" if getattr(opening.window, "FillsOpening", None) else target.Label
                    self._row(item, label, target,
                              (_format_m3(opening.demolition_m3), _format_m3(opening.infill_m3)),
                              opening.status, selected_name)
            item.setExpanded(True)

        for element in report.elements:
            numbers = tuple(_format_m3(value) for value in (element.demolition_m3, element.infill_m3,
                                                            element.retained_m3))
            self._row(self.tree, element.event.Label, element.after or element.before or element.event,
                      numbers, element.status, selected_name)

    def _row(self, parent, label, target, quantities, status, selected_name):
        numbers = ("—",) * len(quantities) if status else quantities
        item = QtWidgets.QTreeWidgetItem(parent, [label, *numbers])
        for column in range(1, 4):
            item.setTextAlignment(column, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        if status:
            item.setText(0, f"{label} (unavailable)")
            item.setToolTip(0, status)
        if target is not None:
            item.setData(0, QtCore.Qt.UserRole, target.Name)
            if target.Name == selected_name:
                self.tree.setCurrentItem(item)
        return item

    def _selection_changed(self, current, _previous):
        self.select_source.setEnabled(bool(current and current.data(0, QtCore.Qt.UserRole)))

    def _select_source(self):
        item = self.tree.currentItem()
        if item is None:
            return
        name = item.data(0, QtCore.Qt.UserRole)
        doc = App.listDocuments().get(self.document_name)
        obj = doc.getObject(name) if doc is not None and name else None
        if obj is not None:
            App.setActiveDocument(doc.Name)
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(obj)
            Gui.runCommand("Std_TreeSelection", 0)


def show_phase_summary(phase):
    parent = Gui.getMainWindow()
    dialog = parent.findChild(QtWidgets.QDialog, "RenovationPhaseSummary")
    if dialog is None:
        dialog = PhaseSummaryDialog(phase)
    else:
        dialog.set_phase(phase)
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
