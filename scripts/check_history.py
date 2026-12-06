"""Verify the three opening phases in FreeCADCmd."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import FreeCAD as App
from PySide import QtCore

from check_opening import check_close, inspect_ifc, native_import_check
from freecad.renovation_lab.exchange import export_history_phase, export_window_phase
from freecad.renovation_lab.geometry import compare_walls, model_shape
from freecad.renovation_lab.history import (
    PHASE_LABELS, append_phase, can_append, create, phase_for_target, show_phase,
)
from freecad.renovation_lab.lifecycle import (
    assign_phase, create_phase, edit_phase, install_membership_observer, is_phase, phase_members,
)
from freecad.renovation_lab.opening import Dimensions
from freecad.renovation_lab.phase_changes import (
    change_window, phase_change_result, preview_solids, show_phase_changes, show_phase_change_solids,
)
from freecad.renovation_lab.window_version import create_window_version, show_window_phase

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


def check_project_lifecycle():
    install_membership_observer()
    doc = App.openDocument(os.environ["RENOVATION_REFERENCE_MODEL"])
    doc.UndoMode = 1
    try:
        wall, window = doc.Wall, doc.Window
        volume = model_shape(wall).Volume
        original_properties = wall.PropertiesList, window.PropertiesList
        first = create_phase(doc, "Window expansion")
        later = create_phase(doc, "Window renovation")
        assert is_phase(first) and is_phase(later)
        assert doc.LifecyclePhases.Group == [first, later]
        assert [first.LifecycleOrder, later.LifecycleOrder] == [1, 2]
        assert (wall.PropertiesList, window.PropertiesList) == original_properties
        assert not phase_members(first) and not phase_members(later)

        edit_phase(later, "Kitchen renovation", "2027", "Window work")
        assert (later.Label, later.EffectiveDate, later.Description) == (
            "Kitchen renovation", "2027", "Window work",
        )
        assign_phase(doc, [window], first)
        assert first.Group[0].PhaseMembers == [window]
        assert "LifecyclePhase" not in wall.PropertiesList
        doc.openTransaction("Reassign window phase")
        window.LifecyclePhase = later
        doc.recompute()
        doc.commitTransaction()
        assert window.LifecyclePhase == later
        assert not first.Group and later.Group[0].PhaseMembers == [window]
        assert window.Hosts == [wall]
        check_close(model_shape(wall).Volume, volume)
        doc.undo()
        doc.recompute()
        assert window.LifecyclePhase == first
        assert first.Group[0].PhaseMembers == [window] and not phase_members(later)
        doc.undo()
        doc.recompute()
        assert "LifecyclePhase" not in window.PropertiesList
        doc.undo()
        doc.recompute()
        assert later.Label == "Window renovation"
        doc.redo()
        doc.redo()
        doc.redo()
        doc.recompute()
        assert window.LifecyclePhase == later and later.Label == "Kitchen renovation"

        for _ in range(5):
            doc.undo()
        doc.recompute()
        assert doc.getObject("LifecyclePhases") is None
        assert "LifecyclePhase" not in window.PropertiesList
        for _ in range(5):
            doc.redo()
        doc.recompute()
        first, later = doc.LifecyclePhases.Group
        assert window.LifecyclePhase == later and "LifecyclePhase" not in wall.PropertiesList

        with TemporaryDirectory() as directory:
            saved = Path(directory) / "Lifecycle.FCStd"
            doc.saveAs(str(saved))
            App.closeDocument(doc.Name)
            doc = App.openDocument(str(saved))
            first, later = doc.LifecyclePhases.Group
            assert "LifecyclePhase" not in doc.Wall.PropertiesList
            assert doc.Window.LifecyclePhase == later and later.Group[0].PhaseMembers == [doc.Window]
            assert later.Label == "Kitchen renovation" and later.EffectiveDate == "2027"
            assign_phase(doc, [doc.Window], None)
            assert doc.Window.LifecyclePhase is None and not later.Group

            # Reassignment rebuilds the member view in an older phase without one.
            doc.Window.LifecyclePhase = first
            doc.removeObject(first.Group[0].Name)
            assert doc.Window.LifecyclePhase == first and not first.Group
            assign_phase(doc, [doc.Window], first)
            assert first.Group[0].PhaseMembers == [doc.Window]
    finally:
        App.closeDocument(doc.Name)


def check_window_version():
    path = os.environ.get("RENOVATION_LIFECYCLE_MODEL", os.environ["RENOVATION_REFERENCE_MODEL"])
    doc = App.openDocument(path)
    doc.UndoMode = 1
    try:
        original, original_wall = doc.Window, doc.Wall
        width = original.Width.Value
        phase = create_phase(doc, "Window expansion")
        phase_name, phase_label = phase.Name, phase.Label
        version = create_window_version(original, phase)
        wall, = version.Hosts
        assert version.Base != original.Base
        assert original.Hosts == [original_wall]
        assert not getattr(original, "LifecyclePhase", None)
        assert version.LifecycleSource == original and wall.LifecycleSource == original_wall
        assert set(phase_members(phase)) == {wall, version}
        assert phase.Group == [wall, doc.LifecycleChanges]
        assert doc.LifecycleChanges.Group == [phase_change_result(version)]
        assert create_window_version(original, phase) == version
        check_close(compare_walls(original_wall, wall).demolition_m3, 0)
        version_name, wall_name = version.Name, wall.Name
        doc.undo()
        doc.recompute()
        assert not phase_members(phase) and not phase.Group
        assert not doc.getObject(version_name) and not doc.getObject(wall_name)
        assert original.Hosts == [original_wall]
        doc.redo()
        doc.recompute()
        version, wall = doc.getObject(version_name), doc.getObject(wall_name)
        assert version.Hosts == [wall] and set(phase_members(phase)) == {wall, version}

        removal_m3 = (1500 - width) * original.Height.Value * original_wall.Width.Value / 1e9
        doc.openTransaction("Edit window version width")
        version.Width = 1500
        doc.recompute()
        doc.commitTransaction()
        assert original.Width.Value == width and version.Width.Value == 1500
        assert version.Base.getDatum("Width").Value == 1500
        check_close(compare_walls(original_wall, wall).demolition_m3, removal_m3)
        check_close(compare_walls(original_wall, wall).infill_m3, 0)
        doc.undo()
        doc.recompute()
        assert version.Width.Value == width
        check_close(compare_walls(original_wall, wall).demolition_m3, 0)
        doc.redo()
        doc.recompute()
        check_close(compare_walls(original_wall, wall).demolition_m3, removal_m3)

        doc.openTransaction("Reduce window version height")
        version.Height = 800
        doc.recompute()
        doc.commitTransaction()
        check_close(version.Base.getDatum("Height").Value, 800)
        thickness = original_wall.Width.Value
        demolition_m3 = (1500 - width) * 800 * thickness / 1e9
        infill_m3 = width * (original.Height.Value - 800) * thickness / 1e9
        resized = compare_walls(original_wall, wall)
        check_close(resized.demolition_m3, demolition_m3)
        check_close(resized.infill_m3, infill_m3)

        with TemporaryDirectory() as directory:
            saved = Path(directory) / "WindowVersion.FCStd"
            doc.saveAs(str(saved))
            App.closeDocument(doc.Name)
            doc = App.openDocument(str(saved))
            version = doc.getObject(version_name)
            assert (version.Width.Value, version.Height.Value) == (1500, 800)
            assert doc.Window.Width.Value == width
            assert version.LifecycleSource == doc.Window
            assert version.LifecyclePhase == doc.getObject(phase_name)
            assert version.LifecyclePhase.Label == phase_label
            assert version.LifecyclePhase.Group == [*version.Hosts, doc.LifecycleChanges]
            assert doc.LifecycleChanges.Group == [phase_change_result(version)]
            resized = compare_walls(doc.Wall, version.Hosts[0])
            check_close(resized.demolition_m3, demolition_m3)
            check_close(resized.infill_m3, infill_m3)
            check_window_phase_exchange(doc, version, Path(directory))
    finally:
        App.closeDocument(doc.Name)


def check_phase_change_drawing():
    doc = App.openDocument(os.environ["RENOVATION_REFERENCE_MODEL"])
    doc.UndoMode = 1
    try:
        phase = create_phase(doc, "Window expansion")
        version = create_window_version(doc.Window, phase)
        result = phase_change_result(version)
        assert doc.LifecycleChanges.Group == [result] and change_window(result) == version
        assert result.DemolitionVolume.Value == result.InfillVolume.Value == 0
        version.Width = 1500
        version.Height = 800
        doc.recompute()
        assert change_window(phase) == change_window(version.Hosts[0]) == version
        assert change_window(doc.Window) is None

        assert show_phase_change_solids(version) == result
        solids = {obj.ChangePreviewShape: obj for obj in preview_solids(result)}
        assert all(obj.Visibility for obj in solids.values())
        assert not version.Visibility and not version.Hosts[0].Visibility
        check_close(solids["DemolitionShape"].Shape.Volume / 1e9, 0.144)
        check_close(solids["InfillShape"].Shape.Volume / 1e9, 0.108)
        assert solids["RetainedShape"].Shape.Solids
        names = [obj.Name for obj in doc.Objects]
        assert show_phase_change_solids(version) == result
        assert [obj.Name for obj in doc.Objects] == names

        updated, view = show_phase_changes(version)
        assert updated == result
        assert result.BeforeWall == doc.Wall and result.AfterWall == version.Hosts[0]
        assert result.PreviousWindow == doc.Window and result.TargetPhase == phase
        assert view.Source == [result] and view.Caption == phase.Label
        assert result.DemolitionShape.Solids and result.InfillShape.Solids
        check_close(result.DemolitionVolume.Value / 1e9, 0.144)
        check_close(result.InfillVolume.Value / 1e9, 0.108)
        edge_count = len(view.getVisibleEdges())
        assert edge_count > 12

        view.X = 120
        view.Scale = 0.015
        names = [obj.Name for obj in doc.Objects]
        assert show_phase_changes(version) == (result, view)
        assert [obj.Name for obj in doc.Objects] == names
        assert view.X.Value == 120 and view.Scale == 0.015

        doc.openTransaction("Restore original window height")
        version.Height = doc.Window.Height
        doc.recompute()
        doc.commitTransaction()
        assert view.getVisibleEdges() and not result.InfillShape.Solids
        assert solids["InfillShape"].Shape.isNull()
        check_close(result.InfillVolume.Value, 0)
        doc.undo()
        doc.recompute()
        assert len(view.getVisibleEdges()) == edge_count
        check_close(solids["InfillShape"].Shape.Volume / 1e9, 0.108)
        check_close(result.InfillVolume.Value / 1e9, 0.108)
        doc.redo()
        doc.recompute()
        check_close(result.InfillVolume.Value, 0)
        doc.undo()
        doc.recompute()

        edit_phase(phase, "Window change check")
        show_window_phase(doc, None)
        doc.recompute()
        assert all(not obj.Visibility for obj in solids.values())
        assert doc.Window.Visibility and doc.Wall.Visibility
        assert view.Caption == phase.Label and len(view.getVisibleEdges()) == edge_count
        result_name, view_name = result.Name, view.Name
        with TemporaryDirectory() as directory:
            saved = Path(directory) / "PhaseChanges.FCStd"
            doc.saveAs(str(saved))
            App.closeDocument(doc.Name)
            doc = App.openDocument(str(saved))
            result, view = doc.getObject(result_name), doc.getObject(view_name)
            assert view.Source == [result] and view.Caption == "Window change check"
            assert view.X.Value == 120 and view.Scale == 0.015
            assert len(view.getVisibleEdges()) == edge_count
            assert len(preview_solids(result)) == 3
            check_close(result.DemolitionVolume.Value / 1e9, 0.144)
            check_close(result.InfillVolume.Value / 1e9, 0.108)
    finally:
        App.closeDocument(doc.Name)


def check_window_phase_exchange(doc, version, directory):
    original = doc.Window
    original_wall, = original.Hosts
    wall, = version.Hosts
    phase = version.LifecyclePhase
    pairs = [original, original_wall, version, wall]
    show_window_phase(doc, None)
    assert [obj.Visibility for obj in pairs] == [True, True, False, False]
    show_window_phase(doc, phase)
    assert [obj.Visibility for obj in pairs] == [False, False, True, True]

    snapshots = []
    for label, selection, target, state, window_status in (
            ("Original", version, None, original, "EXISTING"),
            (phase.Label, original, phase, version, "NEW")):
        path = directory / f"{label}.ifc"
        export_window_phase(selection, target, path)
        volume = model_shape(state.Hosts[0]).Volume / 1e9
        model, wall, opening = inspect_ifc(path, volume, window_status)
        assert model.by_type("IfcProject")[0].Phase == label
        window, = model.by_type("IfcWindow")
        check_close(window.OverallWidth, state.Width.Value / 1000)
        check_close(window.OverallHeight, state.Height.Value / 1000)
        for element in (wall, opening, window):
            value, = element.IsDefinedBy[0].RelatingPropertyDefinition.HasProperties
            assert value.EnumerationReference.Name == "PEnum_ElementStatus"
        snapshots.append((wall.GlobalId, opening.GlobalId, window.GlobalId))

    before, after = snapshots
    assert before[:2] == after[:2] and before[2] != after[2]
    assert [obj.Visibility for obj in pairs] == [False, False, True, True]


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
    check_project_lifecycle()
    check_window_version()
    check_phase_change_drawing()
    qt_application.processEvents()
    print("OPENING_HISTORY_CHECK_OK")


if __name__ == "__main__":
    main()
