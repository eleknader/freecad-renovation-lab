"""Verify lifecycle geometry, drawings and IFC exchange in FreeCADCmd."""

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
from freecad.renovation_lab.opening import Dimensions, _placed
from freecad.renovation_lab.phase_changes import (
    change_window, phase_change_result, preview_solids, show_phase_changes, show_phase_change_solids,
)
from freecad.renovation_lab.phase_summary import phase_summary
from freecad.renovation_lab.window_version import create_window_version, show_window_phase, window_version_phases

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

            # Convert an existing membership in the same phase in one Undo step.
            doc.UndoMode = 1
            assert first in window_version_phases(doc.Window)
            version = create_window_version(doc.Window, first)
            version_name = version.Name
            assert doc.Window.LifecyclePhase is None
            assert set(phase_members(first)) == {version, version.Hosts[0]}
            doc.undo()
            doc.recompute()
            assert doc.Window.LifecyclePhase == first and not doc.getObject(version_name)
            assert first.Group[0].PhaseMembers == [doc.Window]
            doc.redo()
            doc.recompute()
            version = doc.getObject(version_name)
            assert doc.Window.LifecyclePhase is None and version.LifecycleSource == doc.Window
            assert set(phase_members(first)) == {version, version.Hosts[0]}
    finally:
        App.closeDocument(doc.Name)


def check_window_version():
    path = os.environ.get("RENOVATION_LIFECYCLE_MODEL", os.environ["RENOVATION_REFERENCE_MODEL"])
    doc = App.openDocument(path)
    doc.UndoMode = 1
    try:
        original, original_wall = doc.Window, doc.Wall
        width = original.Width.Value
        target_width = 1600 if width >= 1500 else 1500
        target_height = min(800, original.Height.Value)
        original_ifc_width = getattr(original, "OverallWidth", None)
        previous_phase = getattr(original, "LifecyclePhase", None)
        phase = previous_phase if is_phase(previous_phase) else create_phase(doc, "Window expansion")
        previous_members = set(phase_members(phase))
        phase_name, phase_label = phase.Name, phase.Label
        version = create_window_version(original, phase)
        wall, = version.Hosts
        assert version.Base != original.Base
        assert original.Hosts == [original_wall]
        assert not getattr(original, "LifecyclePhase", None)
        assert version.LifecycleSource == original and wall.LifecycleSource == original_wall
        assert set(phase_members(phase)) == {wall, version}
        assert phase.Group == [wall]
        assert version.Group == [phase_change_result(version)]
        assert create_window_version(original, phase) == version
        check_close(compare_walls(original_wall, wall).demolition_m3, 0)
        version_name, wall_name = version.Name, wall.Name
        doc.undo()
        doc.recompute()
        assert set(phase_members(phase)) == previous_members
        assert getattr(original, "LifecyclePhase", None) == previous_phase
        assert not doc.getObject(version_name) and not doc.getObject(wall_name)
        assert original.Hosts == [original_wall]
        doc.redo()
        doc.recompute()
        version, wall = doc.getObject(version_name), doc.getObject(wall_name)
        assert version.Hosts == [wall] and set(phase_members(phase)) == {wall, version}

        removal_m3 = (target_width - width) * original.Height.Value * original_wall.Width.Value / 1e9
        doc.openTransaction("Edit window version width")
        version.Width = target_width
        doc.recompute()
        doc.commitTransaction()
        assert original.Width.Value == width and version.Width.Value == target_width
        assert version.Base.getDatum("Width").Value == target_width
        assert getattr(original, "OverallWidth", None) == original_ifc_width
        if hasattr(version, "OverallWidth"):
            assert version.OverallWidth.Value == target_width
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
        version.Height = target_height
        doc.recompute()
        doc.commitTransaction()
        check_close(version.Base.getDatum("Height").Value, target_height)
        thickness = original_wall.Width.Value
        demolition_m3 = (target_width - width) * target_height * thickness / 1e9
        infill_m3 = width * (original.Height.Value - target_height) * thickness / 1e9
        resized = compare_walls(original_wall, wall)
        check_close(resized.demolition_m3, demolition_m3)
        check_close(resized.infill_m3, infill_m3)

        with TemporaryDirectory() as directory:
            saved = Path(directory) / "WindowVersion.FCStd"
            doc.saveAs(str(saved))
            App.closeDocument(doc.Name)
            doc = App.openDocument(str(saved))
            version = doc.getObject(version_name)
            assert (version.Width.Value, version.Height.Value) == (target_width, target_height)
            assert doc.Window.Width.Value == width
            assert version.LifecycleSource == doc.Window
            assert version.LifecyclePhase == doc.getObject(phase_name)
            assert version.LifecyclePhase.Label == phase_label
            assert version.LifecyclePhase.Group == version.Hosts
            assert version.Group == [phase_change_result(version)]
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
        assert version.Group == [result] and change_window(result) == version
        assert result not in version.OutList and version in result.OutList
        assert result.DemolitionVolume.Value == result.InfillVolume.Value == 0
        version.Width = 1500
        version.Height = 800
        doc.recompute()
        assert change_window(phase) == change_window(version.Hosts[0]) == version
        assert change_window(doc.Window) is None

        assert show_phase_change_solids(version) == result
        solids = {obj.ChangePreviewShape: obj for obj in preview_solids(result)}
        assert result.Visibility and all(obj.Visibility for obj in solids.values())
        assert not version.Visibility and not version.Hosts[0].Visibility
        for obj in (result, *solids.values()):
            assert obj.Placement == version.Placement
        wall_bounds = version.Hosts[0].Shape.BoundBox
        for axis in ("XMin", "XMax", "ZMin", "ZMax"):
            check_close(getattr(result.Shape.BoundBox, axis), getattr(wall_bounds, axis))
        for key in ("DemolitionShape", "InfillShape", "RetainedShape"):
            bounds = getattr(result, key).BoundBox
            for axis in ("XMin", "XMax", "YMin", "YMax", "ZMin", "ZMax"):
                check_close(getattr(solids[key].Shape.BoundBox, axis), getattr(bounds, axis))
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
        assert not result.Visibility and all(not obj.Visibility for obj in solids.values())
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

            moving_shapes = {obj: obj.Shape.copy() for obj in (result, *preview_solids(result))}
            transform = App.Placement(App.Vector(3200, -1800, 300),
                                      App.Rotation(App.Vector(0, 0, 1), 37))
            for wall in (result.BeforeWall, result.AfterWall):
                wall.Placement = transform.multiply(wall.Placement)
            doc.recompute()
            assert result.isValid()
            for obj, original in moving_shapes.items():
                assert obj.Placement == result.ChangeWindow.Placement
                expected = _placed(original, transform).BoundBox
                for axis in ("XMin", "XMax", "YMin", "YMax", "ZMin", "ZMax"):
                    check_close(getattr(obj.Shape.BoundBox, axis), getattr(expected, axis))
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


def inspect_host_snapshot(path, native_wall, expected, phase_name):
    """Reimport an IFC snapshot and check every product against its FreeCAD source."""
    import ifcopenshell.geom
    import ifcopenshell.util.shape
    import ifcopenshell.validate
    from nativeifc import ifc_tools

    previous_doc = App.ActiveDocument
    doc = App.newDocument("FullHostExchangeImport")
    try:
        project = ifc_tools.create_document_object(doc, str(path), strategy=2, silent=True)
        QtCore.QCoreApplication.processEvents()
        doc.recompute()
        model = ifc_tools.get_ifcfile(project)
        logger = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, logger)
        assert not logger.statements, logger.statements
        assert model.schema_identifier == "IFC4X3_ADD2"
        assert model.by_type("IfcProject")[0].Phase == phase_name

        wall, = model.by_type("IfcWall")
        openings = {opening.Name: opening for opening in model.by_type("IfcOpeningElement")}
        assert len(model.by_type("IfcWindow")) == len(expected)
        assert len(model.by_type("IfcRelVoidsElement")) == len(expected)
        assert len(model.by_type("IfcRelFillsElement")) == len(expected)
        assert set(openings) == set(expected)
        imported = {obj.GlobalId: obj for obj in doc.Objects if hasattr(obj, "GlobalId")}
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)

        def verify_status(product, status):
            value, = product.IsDefinedBy[0].RelatingPropertyDefinition.HasProperties
            assert value.is_a("IfcPropertyEnumeratedValue")
            assert value.EnumerationReference.Name == "PEnum_ElementStatus"
            assert value.EnumerationValues[0].wrappedValue == status

        def verify_bounds(product, bounds):
            shape = ifcopenshell.geom.create_shape(settings, product)
            vertices = ifcopenshell.util.shape.get_vertices(shape.geometry)
            for index, axis in enumerate("XYZ"):
                check_close(float(vertices[:, index].min()), getattr(bounds, axis + "Min") / 1000)
                check_close(float(vertices[:, index].max()), getattr(bounds, axis + "Max") / 1000)

        verify_status(wall, "EXISTING")
        # Native IFC can include filling geometry in the wall object's compound.
        verified_wall = max(imported[wall.GlobalId].Shape.Solids, key=lambda solid: solid.Volume)
        native_shape = model_shape(native_wall)
        check_close(verified_wall.Volume / 1e9, native_shape.Volume / 1e9)
        check_close(verified_wall.common(native_shape).Volume / 1e9, native_shape.Volume / 1e9)
        identities = {}
        for label, (native_window, cut_bounds, status) in expected.items():
            opening = openings[label]
            assert not opening.ContainedInStructure
            void, = opening.VoidsElements
            fill, = opening.HasFillings
            assert void.RelatingBuildingElement == wall
            window = fill.RelatedBuildingElement
            assert window.is_a("IfcWindow")
            assert window.Name == native_window.Label
            check_close(window.OverallWidth, native_window.Width.Value / 1000)
            check_close(window.OverallHeight, native_window.Height.Value / 1000)
            verify_status(opening, "EXISTING")
            verify_status(window, status)
            verify_bounds(opening, cut_bounds)
            verify_bounds(window, native_window.Shape.BoundBox)
            imported_window = imported[window.GlobalId]
            assert imported_window.Shape.Faces, (imported_window.Label, imported_window.ShapeMode)
            identities[label] = opening.GlobalId, window.GlobalId
        assert len({identity for pair in identities.values() for identity in pair}) == 2 * len(expected)
        return wall.GlobalId, identities
    finally:
        App.closeDocument(doc.Name)
        if previous_doc:
            App.setActiveDocument(previous_doc.Name)


def check_full_host_exchange():
    import Arch
    import Part
    from ArchWindowPresets import makeWindowPreset

    doc = App.newDocument("FullHostExchange")
    try:
        wall = Arch.makeWall(length=5000, width=200, height=3000, align="Center")
        frame = App.Placement(App.Vector(2500, 1000, 200), App.Rotation(App.Vector(0, 0, 1), 32))
        wall.Placement = frame
        windows = []
        for label, x in (("West window", -1800), ("East window", 400)):
            placement = App.Placement(App.Vector(x, -100, 800), App.Rotation(App.Vector(1, 0, 0), 90))
            window = makeWindowPreset("Fixed", 1000, 1000, 50, 50, 10, 50, 50, 0, 0,
                                      frame.multiply(placement))
            window.Label = label
            window.Hosts = [wall]
            windows.append(window)
        doc.recompute()
        phase = create_phase(doc, "Window change")
        first = create_window_version(windows[0], phase)
        host, = first.Hosts
        retained, = [obj for obj in phase_members(phase) if getattr(obj, "LifecycleRetained", False)]
        first.Width = 1500
        first.Height = 800
        doc.recompute()
        gross = _placed(Part.makeBox(5000, 200, 3000, App.Vector(-2500, -100, 0)), frame)

        def check(selection, target, states, statuses, directory, filename):
            path = directory / filename
            export_window_phase(selection, target, path)
            state_wall, = states[0].Hosts
            expected = {
                f"{original.Label} opening":
                    (state, gross.common(state.Proxy.getSubVolume(state, host=state_wall)).BoundBox, status)
                for original, state, status in zip(windows, states, statuses)
            }
            return inspect_host_snapshot(path, state_wall, expected, target.Label if target else "Original")

        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original_id, original = check(first, None, windows, ("EXISTING", "EXISTING"),
                                          directory, "Original.ifc")
            retained_id, one_edit = check(host, phase, (first, retained), ("NEW", "EXISTING"),
                                          directory, "Retained companion.ifc")
            second = create_window_version(retained, phase)
            second.Width = 800
            doc.recompute()
            assert second.Hosts == [host]
            revised_id, two_edits = check(windows[1], phase, (first, second), ("NEW", "NEW"),
                                          directory, "Two edited windows.ifc")
        assert original_id == retained_id == revised_id
        for label, (opening_id, window_id) in original.items():
            assert opening_id == one_edit[label][0] == two_edits[label][0]
            assert window_id != two_edits[label][1]
        assert one_edit["East window opening"] == original["East window opening"]
        assert one_edit["West window opening"] == two_edits["West window opening"]
    finally:
        App.closeDocument(doc.Name)
    print("FULL_HOST_EXCHANGE_CHECK_OK")


def check_phase_summary():
    import Arch
    from ArchWindowPresets import makeWindowPreset

    doc = App.newDocument("PhaseQuantitySummary")
    doc.UndoMode = 1

    def make_wall(y, offsets):
        wall = Arch.makeWall(length=5000, width=200, height=3000, align="Center")
        wall.Placement = App.Placement(App.Vector(0, y, 0), App.Rotation())
        windows = []
        for x in offsets:
            placement = App.Placement(App.Vector(x, y - 100, 800), App.Rotation(App.Vector(1, 0, 0), 90))
            window = makeWindowPreset("Fixed", 1000, 1000, 50, 50, 10, 50, 50, 0, 0, placement)
            window.Hosts = [wall]
            windows.append(window)
        doc.recompute()
        return windows

    def check_totals(report, demolition, infill, retained):
        check_close(report.demolition_m3, demolition)
        check_close(report.infill_m3, infill)
        check_close(report.retained_m3, retained)

    try:
        west, east = make_wall(0, (-1800, -700))
        other, = make_wall(2500, (-1500,))
        first = create_phase(doc, "Window renovation", "1980")
        assert not phase_summary(first).walls
        west_version = create_window_version(west, first)
        east_version = create_window_version(east, first)
        other_version = create_window_version(other, first)
        west_version.Width = 1100
        placement = east_version.Placement
        placement.move(App.Vector(-100, 0, 0))
        east_version.Placement = placement
        other_version.Height = 800
        doc.recompute()

        summary = phase_summary(first)
        assert len(summary.walls) == 2 and not any(wall.status for wall in summary.walls)
        check_totals(summary, 0.020, 0.060, 5.380)
        shared = next(wall for wall in summary.walls if wall.wall == west_version.Hosts[0])
        assert {row.result for row in shared.openings} == {
            phase_change_result(west_version), phase_change_result(east_version)}
        # Both new cuts cover the original 100 mm gap. Its volume is counted once.
        check_totals(shared, 0.020, 0.020, 2.580)

        later = create_phase(doc, "Window replacement", "2000")
        replacement = create_window_version(east_version, later)
        replacement.Width = 1150
        doc.recompute()
        summary = phase_summary(later)
        assert len(summary.walls) == 1 and not summary.walls[0].status
        check_totals(summary, 0.030, 0, 2.570)

        moved = other_version.Hosts[0]
        doc.openTransaction("Move one wall version")
        placement = moved.Placement
        placement.move(App.Vector(100, 0, 0))
        moved.Placement = placement
        doc.recompute()
        doc.commitTransaction()
        summary = phase_summary(first)
        unavailable, = [wall for wall in summary.walls if wall.status]
        assert unavailable.wall == moved and unavailable.openings[0].status
        check_totals(summary, 0.020, 0.020, 2.580)
        doc.undo()
        doc.recompute()
        check_totals(phase_summary(first), 0.020, 0.060, 5.380)
    finally:
        App.closeDocument(doc.Name)
    print("PHASE_SUMMARY_CHECK_OK")


def check_phase_openings():
    import Arch
    import ifcopenshell
    from ArchWindowPresets import makeWindowPreset
    from freecad.renovation_lab.phase_openings import add_opening, remove_window

    doc = App.newDocument("PhaseOpenings")
    doc.UndoMode = 1
    try:
        wall = Arch.makeWall(length=5000, width=200, height=3000, align="Center")
        placement = App.Placement(App.Vector(-1500, -100, 800), App.Rotation(App.Vector(1, 0, 0), 90))
        window = makeWindowPreset("Fixed", 1000, 1000, 50, 50, 10, 50, 50, 0, 0, placement)
        window.Hosts = [wall]
        doc.recompute()
        phase = create_phase(doc, "Window renovation", "1980")
        removed = remove_window(window, phase, keep_opening=True)
        check_close(phase_summary(phase).infill_m3, 0)
        assert phase_summary(phase).windows_removed == 1
        assert removed.RetainedOpening.IfcType == "Opening Element" and window.Hosts == [wall]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Phase.ifc"
            export_window_phase(wall, None, path)
            original_id = ifcopenshell.open(str(path)).by_type("IfcOpeningElement")[0].GlobalId
            export_window_phase(wall, phase, path)
            model = ifcopenshell.open(str(path))
            opening, = model.by_type("IfcOpeningElement")
            assert opening.GlobalId == original_id and not model.by_type("IfcRelFillsElement")

            doc.undo()
            doc.recompute()
            assert not phase_summary(phase).windows_removed
            removed = remove_window(window, phase, keep_opening=False)
            check_close(phase_summary(phase).infill_m3, 0.200)
            opening = add_opening(wall, phase, width=1200, height=1000, left=3000, sill=800)
            new_wall, = opening.Hosts
            report = phase_summary(phase)
            assert not any(row.status for row in report.walls) and report.windows_removed == 1
            check_close(report.demolition_m3, 0.240)
            check_close(report.infill_m3, 0.200)
            check_close(model_shape(wall).Volume / 1e9, 2.8)
            export_window_phase(wall, phase, path)
            native_import_check(path, 2.76)
            model = ifcopenshell.open(str(path))
            assert len(model.by_type("IfcRelVoidsElement")) == 1 and not model.by_type("IfcWindow")

        App.setActiveDocument(doc.Name)
        later = create_phase(doc, "Later opening", "2000")
        another = add_opening(wall, later, width=1000, height=1000, left=2000, sill=800)
        check_close(phase_summary(later).demolition_m3, 0.200)
        check_close(model_shape(another.Hosts[0]).Volume / 1e9, 2.56)
        show_window_phase(doc, None)
        assert window.Visibility and wall.Visibility and not new_wall.Visibility
        show_window_phase(doc, phase)
        assert new_wall.Visibility and not window.Visibility and not wall.Visibility

        phase_name = phase.Name
        doc.openTransaction("Delete earlier opening phase")
        doc.removeObject(phase_name)
        doc.recompute()
        doc.commitTransaction()
        check_close(model_shape(another.Hosts[0]).Volume / 1e9, 2.6)
        check_close(phase_summary(later).demolition_m3, 0.200)
        doc.undo()
        doc.recompute()
        check_close(model_shape(another.Hosts[0]).Volume / 1e9, 2.56)
        assert phase_summary(doc.getObject(phase_name)).windows_removed == 1
    finally:
        App.closeDocument(doc.Name)
    print("PHASE_OPENINGS_CHECK_OK")


def check_window_fitting():
    import Arch
    import ifcopenshell
    import ifcopenshell.util.element

    from freecad.renovation_lab.opening import _hosted_objects, opening_fillings
    from freecad.renovation_lab.phase_openings import add_opening, fit_window, fitting_phases

    doc = App.newDocument("WindowFitting")
    doc.UndoMode = 1
    try:
        wall = Arch.makeWall(length=5000, width=200, height=3000, align="Center")
        wall.Placement = App.Placement(App.Vector(2500, 1000, 200), App.Rotation(App.Vector(0, 0, 1), 32))
        doc.recompute()
        early = create_phase(doc, "First aperture", "1980")
        later = create_phase(doc, "Fit first aperture and add another", "2000")
        followup = create_phase(doc, "Further work", "2005")
        first = add_opening(wall, early, name="Opening 1", width=1200, height=1000, left=1000, sill=800)
        fitted = fit_window(first, later)
        fitted_name = fitted.Name
        assert fitted.IfcType == "Window" and not fitted.Hosts
        assert fitted.FillsOpening.LifecycleSource == first and not opening_fillings(first)
        assert fitted in fitted.FillsOpening.Group
        assert not fitting_phases(first)
        check_close(phase_summary(later).demolition_m3, 0)
        assert phase_summary(later).windows_installed == 1

        doc.undo()
        doc.recompute()
        assert doc.getObject(fitted_name) is None and not phase_summary(later).windows_installed
        doc.redo()
        doc.recompute()
        fitted = doc.getObject(fitted_name)
        second = add_opening(wall, later, name="Opening 2", width=1200, height=1000, left=3200, sill=800)
        assert fitted.FillsOpening.Hosts == second.Hosts and not opening_fillings(second)
        report = phase_summary(later)
        assert report.windows_installed == 1 and len(report.walls) == 1 and not report.walls[0].status
        check_close(report.demolition_m3, 0.240)
        check_close(report.infill_m3, 0)
        show_window_phase(doc, early)
        assert not fitted.Visibility
        show_window_phase(doc, later)
        assert fitted.Visibility

        third = add_opening(wall, followup, width=450, height=500, left=2500, sill=800)
        apertures = _hosted_objects(third.Hosts[0])
        carried_aperture, = [item for item in apertures if getattr(item, "LifecycleSource", None) == first]
        carried_window, = opening_fillings(carried_aperture)
        assert carried_window.CloneOf == fitted and carried_window.Visibility and not fitted.Visibility
        assert phase_summary(followup).windows_installed == 0

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Phase.ifc"
            export_window_phase(fitted, early, path)
            model = ifcopenshell.open(str(path))
            first_aperture, = model.by_type("IfcOpeningElement")
            assert not model.by_type("IfcRelFillsElement")
            window_id = None
            for phase, opening_count, status in ((later, 2, "NEW"), (followup, 3, "EXISTING")):
                export_window_phase(fitted, phase, path)
                snapshot = ifcopenshell.open(str(path))
                assert len(snapshot.by_type("IfcRelVoidsElement")) == opening_count
                relation, = snapshot.by_type("IfcRelFillsElement")
                assert relation.RelatingOpeningElement.GlobalId == first_aperture.GlobalId
                window = relation.RelatedBuildingElement
                assert ifcopenshell.util.element.get_pset(window, "Pset_WindowCommon", "Status") == [status]
                check_close(window.OverallWidth, 1.2)
                check_close(window.OverallHeight, 1.0)
                assert window_id in (None, window.GlobalId)
                window_id = window.GlobalId

        phase_name, carried_name = later.Name, carried_window.Name
        doc.openTransaction("Delete window installation phase")
        doc.removeObject(phase_name)
        doc.recompute()
        doc.commitTransaction()
        assert doc.getObject(fitted_name) is None and doc.getObject(carried_name) is None
        assert not opening_fillings(first) and not opening_fillings(carried_aperture)
        doc.undo()
        doc.recompute()
        assert opening_fillings(carried_aperture) == [doc.getObject(carried_name)]
        assert phase_summary(doc.getObject(phase_name)).windows_installed == 1
    finally:
        App.closeDocument(doc.Name)
    print("FIT_WINDOW_CHECK_OK")


def check_fitted_removal_and_closure():
    import Arch
    import ifcopenshell

    from freecad.renovation_lab.opening import _hosted_objects, opening_fillings
    from freecad.renovation_lab.phase_openings import add_opening, fill_opening, fit_window, remove_window

    doc = App.newDocument("FittedWindowRemoval")
    doc.UndoMode = 1
    try:
        wall = Arch.makeWall(length=5000, width=200, height=3000, align="Center")
        doc.recompute()
        early = create_phase(doc, "First aperture", "1980")
        install = create_phase(doc, "Installation", "2000")
        removal = create_phase(doc, "Removal and infill", "2005")
        first = add_opening(wall, early, width=1200, height=1000, left=1000, sill=800)
        fitted = fit_window(first, install)
        second = add_opening(wall, install, name="Opening 2", width=1200, height=1000, left=3200, sill=800)

        for selected, close in ((fitted, False), (fitted, True), (fitted.FillsOpening, True), (second, True)):
            removes_window = selected != second
            record = (remove_window(fitted, removal, keep_opening=not close) if selected == fitted
                      else fill_opening(selected, removal))
            result = phase_change_result(record)
            host = result.AfterWall
            report = phase_summary(removal)
            assert report.windows_removed == int(removes_window) and not report.walls[0].status
            check_close(report.infill_m3, 0.240 if close else 0)
            check_close(report.demolition_m3, 0)
            assert len(_hosted_objects(host)) == (1 if close else 2)
            assert sum(len(opening_fillings(obj)) for obj in _hosted_objects(host)) == int(not removes_window)
            assert opening_fillings(fitted.FillsOpening) == [fitted]
            doc.undo()
            doc.recompute()
            assert not phase_summary(removal).walls

        remove_window(fitted, removal, keep_opening=True)
        closed = fill_opening(second, removal)
        check_close(phase_summary(removal).infill_m3, 0.240)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Phase.ifc"
            export_window_phase(wall, install, path)
            before = ifcopenshell.open(str(path))
            filled, = before.by_type("IfcRelFillsElement")
            export_window_phase(wall, removal, path)
            after = ifcopenshell.open(str(path))
            aperture, = after.by_type("IfcOpeningElement")
            assert aperture.GlobalId == filled.RelatingOpeningElement.GlobalId
            assert not after.by_type("IfcRelFillsElement")

        later = create_phase(doc, "Further work", "2010")
        third = add_opening(wall, later, width=450, height=500, left=2500, sill=800)
        doc.openTransaction("Delete removal phase")
        doc.removeObject(removal.Name)
        doc.recompute()
        doc.commitTransaction()
        surviving = _hosted_objects(third.Hosts[0])
        assert len(surviving) == 3 and sum(len(opening_fillings(obj)) for obj in surviving) == 1
        assert not phase_summary(later).walls[0].status
        doc.undo()
        doc.recompute()
        assert len(_hosted_objects(third.Hosts[0])) == 2 and phase_change_result(closed).InfillVolume.Value > 0

        for obj in (fitted, first):
            name, profile = obj.Name, obj.Base.Name
            doc.openTransaction("Delete native object")
            doc.removeObject(name)
            doc.recompute()
            doc.commitTransaction()
            assert not doc.getObject(name) and not doc.getObject(profile)
            assert all(item.isValid() for item in doc.Objects)
            assert not any(row.status for row in phase_summary(install).walls)
            doc.undo()
            doc.recompute()
            assert doc.getObject(name) and doc.getObject(profile) and opening_fillings(fitted.FillsOpening) == [fitted]
    finally:
        App.closeDocument(doc.Name)
    print("FITTED_REMOVAL_CHECK_OK")


def build_element_history(doc):
    import Arch
    import Draft

    from freecad.renovation_lab.element_history import ADD, CHANGE, REMOVE, record_element_work

    def wall(label, length, x, y, angle=0):
        obj = Arch.makeWall(length=length, width=200, height=2800)
        obj.Label = label
        obj.Placement = App.Placement(App.Vector(x, y, 0), App.Rotation(App.Vector(0, 0, 1), angle))
        return obj

    def slab(label, length, x, y, height, z=0):
        obj = Arch.makeStructure(length=length, width=3000, height=height)
        obj.Label, obj.IfcType = label, "Slab"
        obj.Placement = App.Placement(App.Vector(x, y, z), App.Rotation())
        return obj

    main_wall = wall("Main wall retained", 9000, 4500, 0)
    partition = wall("Old partition", 1800, 1800, 2000, 90)
    new_partition = wall("New partition", 1800, 3200, 2000, 90)
    side_wall = wall("Exterior wall", 4000, 2000, 5000)
    long_wall = wall("Exterior wall extended", 6000, 3000, 5000)
    old_slab = slab("Concrete slab", 4000, 2000, 3450, 200, -200)
    new_slab = slab("Concrete slab extended", 6000, 3000, 3450, 200, -200)
    old_floor = slab("Old floor", 3000, 1500, 1500, 100, -100)
    new_floor = slab("New floor", 3000, 1500, 1500, 100, -100)
    trusses = []
    for x in (4800, 5700):
        line = Draft.make_line(App.Vector(x, 0, 2800), App.Vector(x, 5000, 2800))
        truss = Arch.makeTruss(line)
        truss.Label = f"Roof truss at {x} mm"
        truss.HeightStart, truss.HeightEnd = 450, 1200
        truss.StrutWidth, truss.StrutHeight, truss.RodSize = 45, 95, 35
        line.Visibility = False
        trusses.append(truss)
    doc.recompute()
    relocation = create_phase(doc, "Relocate partition")
    extension = create_phase(doc, "Extend wall and slab")
    replacement = create_phase(doc, "Replace floor")
    record_element_work([partition], relocation, REMOVE)
    record_element_work([new_partition], relocation, ADD)
    record_element_work([side_wall, long_wall], extension, CHANGE)
    record_element_work([old_slab, new_slab], extension, CHANGE)
    record_element_work(trusses, extension, ADD)
    record_element_work([old_floor], replacement, REMOVE)
    record_element_work([new_floor], replacement, ADD)
    return (relocation, extension, replacement), (
        main_wall, partition, new_partition, side_wall, long_wall, old_slab,
        new_slab, old_floor, new_floor, *trusses,
    )


def check_element_history():
    from freecad.renovation_lab.element_history import CHANGE, REMOVE, element_action_phases
    from freecad.renovation_lab.geometry import element_shape

    doc = App.newDocument("BuildingRenovation")
    doc.UndoMode = 1
    try:
        (relocation, extension, replacement), objects = build_element_history(doc)
        main, partition, new_partition, side, long, slab, new_slab, floor, new_floor, *trusses = objects
        show_window_phase(doc, None)
        assert all(obj.Visibility for obj in (main, partition, side, slab, floor))
        assert not any(obj.Visibility for obj in (new_partition, long, new_slab, new_floor, *trusses))
        show_window_phase(doc, relocation)
        report = phase_summary(relocation)
        assert not partition.Visibility and new_partition.Visibility and main.Visibility
        check_close(report.demolition_m3, 1.008)
        check_close(report.infill_m3, 1.008)
        show_window_phase(doc, extension)
        report = phase_summary(extension)
        assert not side.Visibility and long.Visibility and not slab.Visibility and new_slab.Visibility
        assert all(truss.Visibility for truss in trusses)
        assert len(report.elements) == 4 and not any(work.status for work in report.elements)
        check_close(report.demolition_m3, 0)
        check_close(report.infill_m3, 1.12 + 1.20 + sum(element_shape(truss).Volume for truss in trusses) / 1e9)
        check_close(report.retained_m3, 2.24 + 2.40)
        show_window_phase(doc, replacement)
        report = phase_summary(replacement)
        assert main.Visibility and not floor.Visibility and new_floor.Visibility and long.Visibility
        check_close(report.demolition_m3, 0.9)
        check_close(report.infill_m3, 0.9)
        check_close(report.retained_m3, 0)
        assert not element_action_phases([floor], REMOVE)
        assert not element_action_phases([long, side], CHANGE)

        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "Building Renovation.FCStd")
            phase_names = [phase.Name for phase in (extension, replacement)]
            names = [obj.Name for obj in (side, long, slab, new_slab, floor, new_floor, *trusses)]
            doc.saveAs(path)
            App.closeDocument(doc.Name)
            doc = App.openDocument(path)
            doc.UndoMode = 1
            doc.recompute()
            extension, replacement = [doc.getObject(name) for name in phase_names]
            side, long, slab, new_slab, floor, new_floor, *trusses = [doc.getObject(name) for name in names]
            assert not floor.Visibility and new_floor.Visibility and long.Visibility
            check_close(phase_summary(replacement).infill_m3, 0.9)

        doc.openTransaction("Delete extension phase")
        doc.removeObject(extension.Name)
        doc.recompute()
        doc.commitTransaction()
        assert side.Visibility and slab.Visibility and not long.Visibility and not new_slab.Visibility
        assert not any(truss.Visibility for truss in trusses)
        doc.undo()
        assert not side.Visibility and not slab.Visibility and long.Visibility and new_slab.Visibility
        assert all(truss.Visibility for truss in trusses)
        doc.redo()
        assert side.Visibility and slab.Visibility and not long.Visibility and not new_slab.Visibility
    finally:
        App.closeDocument(doc.Name)
    print("BIM_ELEMENT_HISTORY_CHECK_OK")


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
    check_full_host_exchange()
    check_phase_summary()
    check_phase_openings()
    check_window_fitting()
    check_fitted_removal_and_closure()
    check_element_history()
    qt_application.processEvents()
    print("OPENING_HISTORY_CHECK_OK")


if __name__ == "__main__":
    main()
