"""Verify the three opening phases in FreeCADCmd."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import FreeCAD as App
from PySide import QtCore

from check_opening import check_close, inspect_ifc, native_import_check
from freecad.renovation_lab.exchange import export_history_phase
from freecad.renovation_lab.geometry import model_shape
from freecad.renovation_lab.history import (
    PHASE_LABELS, append_phase, can_append, create, phase_for_target, show_phase,
)
from freecad.renovation_lab.opening import Dimensions

VOLUMES = (3.402, 3.078, 2.862)
DEMOLITION = (0, 0.324, 0.216)


def check_history(doc):
    history = doc.OpeningPhaseHistory
    phases = history.Group
    assert tuple(phase.Label for phase in phases) == PHASE_LABELS
    assert [phase.OpeningHistoryOrder for phase in phases] == [1, 2, 3]
    assert [phase.PreviousPhase for phase in phases] == [None, *phases[:-1]]

    views = history.HistoryDrawing.Views
    assert len(views) == 3
    assert len(views[0].getVisibleEdges()) == 4
    assert all(len(view.getVisibleEdges()) > 4 for view in views[1:])
    for phase, view, volume, demolition in zip(phases, views, VOLUMES, DEMOLITION):
        check_close(model_shape(phase.Wall).Volume / 1e9, volume)
        check_close(phase.WallVolume.Value / 1e9, volume)
        check_close(phase.DemolitionVolume.Value / 1e9, demolition)
        check_close(phase.InfillVolume.Value / 1e9, 0)
        assert view.Caption == phase.Label
        assert view.Source == ([phase.Wall, phase.Window] if phase.Window else [phase.Wall])
    assert not phases[0].Opening and not phases[0].Window and not phases[0].Wall.Subtractions
    for phase, width in zip(phases[1:], (900, 1500)):
        assert phase.Opening.IfcType == "Opening Element"
        assert phase.Window.IfcType == "Window"
        assert phase.Wall.Subtractions == [phase.Opening]
        assert phase.Window.FillsOpening == phase.Opening
        assert round(phase.Opening.Width.Value, 6) == round(phase.Window.Width.Value, 6) == width
    return phases, views


def check_exchange(phases, directory):
    wall_ids = set()
    opening_ids = set()
    window_ids = set()
    for phase, volume, opening_status in zip(phases, VOLUMES, (None, "NEW", "EXISTING")):
        path = directory / f"{phase.Name}.ifc"
        export_history_phase(phase, path)
        model, wall, opening = inspect_ifc(path, volume, "NEW" if opening_status else None,
                                           opening_status)
        assert model.by_type("IfcProject")[0].Phase == phase.Label
        wall_ids.add(wall.GlobalId)
        if opening:
            opening_ids.add(opening.GlobalId)
            window, = model.by_type("IfcWindow")
            window_ids.add(window.GlobalId)
            check_close(window.OverallWidth, phase.Window.Width.Value / 1000)
        native_import_check(path, volume, int(bool(opening)))
    assert len(wall_ids) == len(opening_ids) == 1 and len(window_ids) == 2


def check_named_phase(doc, directory):
    history = doc.OpeningPhaseHistory
    before = history.Group
    previous = before[-1]
    original_views = history.HistoryDrawing.Views
    assert all(phase_for_target(obj) == previous
               for obj in (previous, previous.Wall, previous.Opening, previous.Window))
    assert can_append(previous) and not can_append(before[-2])
    dimensions = Dimensions(1700, 1200, 0, 850, True)
    names = [obj.Name for obj in doc.Objects]
    try:
        append_phase(previous, " ", dimensions)
    except ValueError:
        assert [obj.Name for obj in doc.Objects] == names
    else:
        raise AssertionError("A blank phase name was accepted.")

    doc.UndoMode = 1
    phase = append_phase(previous, "Kitchen window widening", dimensions)
    assert phase.Label == "Kitchen window widening"
    assert history.Group == [*before, phase]
    assert phase.PreviousPhase == previous and phase.OpeningHistoryOrder == 4
    assert phase.Width.Value == 1700 and previous.Opening.Width.Value == 1500
    assert phase.Window.FillsOpening == phase.Opening
    assert phase.WindowId != previous.WindowId
    check_close(phase.DemolitionVolume.Value / 1e9, 0.072)
    check_close(phase.WallVolume.Value / 1e9, 2.790)
    check_close(phase.InfillVolume.Value / 1e9, 0)
    assert history.HistoryDrawing.Views == original_views
    page, = history.AdditionalDrawings
    assert [view.Caption for view in page.Views] == [previous.Label, phase.Label]
    assert all(view.getVisibleEdges() for view in page.Views)

    doc.undo()
    doc.recompute()
    assert history.Group == before
    doc.redo()
    doc.recompute()
    phase = history.Group[-1]
    assert phase.Label == "Kitchen window widening"
    doc.saveAs(str(directory / "NamedOpeningPhase.FCStd"))

    phase_ifc = directory / "named-phase.ifc"
    export_history_phase(phase, phase_ifc)
    model, wall, opening = inspect_ifc(phase_ifc, 2.790, "NEW")
    assert model.by_type("IfcProject")[0].Phase == phase.Label
    previous_ifc = directory / "previous-phase.ifc"
    export_history_phase(previous, previous_ifc)
    _, previous_wall, previous_opening = inspect_ifc(previous_ifc, 2.862, "NEW")
    assert wall.GlobalId == previous_wall.GlobalId and opening.GlobalId == previous_opening.GlobalId


def main():
    qt_application = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    reference = App.openDocument(os.environ["RENOVATION_REFERENCE_MODEL"])
    reference.UndoMode = 1
    reference_wall = reference.Wall.Shape.exportBrepToString()
    reference_hosts = reference.Window.Hosts
    try:
        create(reference.Wall, 1500)
        check_history(reference)
        assert reference.Window.Hosts == reference_hosts
        assert reference.Wall.Shape.exportBrepToString() == reference_wall
        reference.undo()
        reference.recompute()
        assert reference.getObject("OpeningPhaseHistory") is None
        reference.redo()
        reference.recompute()
        check_history(reference)

        doc = App.newDocument("WindowOpeningHistory")
        try:
            doc.Label = "Window Opening - Phase History"
            for width in (900, 4200):
                try:
                    create(reference.Window, width, doc)
                except ValueError:
                    assert not doc.Objects
                else:
                    raise AssertionError(f"An invalid final width was accepted: {width}")
            create(reference.Window, 1500, doc)
            phases, views = check_history(doc)
            for phase in reversed(phases):
                show_phase(phase)
                assert [other.Wall.Visibility for other in phases] == [
                    other == phase for other in phases
                ]
            phases[1].Label = "First installation"
            doc.recompute()
            assert views[1].Caption == "First installation"
            with TemporaryDirectory() as tmp:
                directory = Path(tmp)
                check_exchange(phases, directory)
                saved = directory / "OpeningHistory.FCStd"
                doc.saveAs(str(saved))
                App.closeDocument(doc.Name)
                doc = App.openDocument(str(saved))
                doc.recompute()
                history = doc.OpeningPhaseHistory
                assert history.Group[1].Label == "First installation"
                assert history.HistoryDrawing.Views[1].Caption == "First installation"
                assert [phase.Wall.Visibility for phase in history.Group] == [True, False, False]
                history.Group[1].Label = PHASE_LABELS[1]
                doc.recompute()
                check_history(doc)
                check_named_phase(doc, directory)
                App.closeDocument(doc.Name)
                doc = App.openDocument(str(directory / "NamedOpeningPhase.FCStd"))
                doc.recompute()
                history = doc.OpeningPhaseHistory
                phase = history.Group[-1]
                assert phase.Label == "Kitchen window widening"
                assert history.AdditionalDrawings[-1].Views[-1].Caption == phase.Label
                assert phase.PreviousPhase == history.Group[-2]
        finally:
            App.closeDocument(doc.Name)
    finally:
        App.closeDocument(reference.Name)
    qt_application.processEvents()
    print("OPENING_HISTORY_CHECK_OK")


if __name__ == "__main__":
    main()
