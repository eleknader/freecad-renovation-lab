"""Regression checks for the Modify Opening milestone in FreeCADCmd."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import FreeCAD as App
import Part
import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.shape
import ifcopenshell.validate
from PySide import QtCore

from freecad.renovation_lab.exchange import export_phase
from freecad.renovation_lab.geometry import compare_walls
from freecad.renovation_lab.opening import Dimensions, apply, can_select, output, resolve


def check_close(actual, expected):
    assert abs(actual - expected) < 1e-7, (actual, expected)


def inspect_ifc(path, volume, window_status, opening_status="EXISTING"):
    model = ifcopenshell.open(str(path))
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model, logger)
    assert not logger.statements, logger.statements
    assert model.schema_identifier == "IFC4X3_ADD2"
    wall, = model.by_type("IfcWall")
    statuses = [(wall, "EXISTING")]
    opening = None
    if opening_status:
        opening, = model.by_type("IfcOpeningElement")
        relation, = model.by_type("IfcRelVoidsElement")
        assert relation.RelatingBuildingElement == wall
        assert relation.RelatedOpeningElement == opening
        assert not opening.ContainedInStructure
        statuses.append((opening, opening_status))
    else:
        assert not model.by_type("IfcOpeningElement")
        assert not model.by_type("IfcRelVoidsElement")
    if window_status:
        window, = model.by_type("IfcWindow")
        filling, = model.by_type("IfcRelFillsElement")
        assert filling.RelatingOpeningElement == opening
        assert filling.RelatedBuildingElement == window
        statuses.append((window, window_status))
    else:
        assert not model.by_type("IfcWindow")
        assert not model.by_type("IfcRelFillsElement")
    for obj, expected in statuses:
        value, = obj.IsDefinedBy[0].RelatingPropertyDefinition.HasProperties
        assert value.is_a("IfcPropertyEnumeratedValue")
        assert value.EnumerationValues[0].wrappedValue == expected
    shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), wall)
    check_close(ifcopenshell.util.shape.get_volume(shape.geometry), volume)
    return model, wall, opening


def native_import_check(path, volume, voids=1):
    from nativeifc import ifc_tools

    doc = App.newDocument("OpeningPhaseImport")
    try:
        project = ifc_tools.create_document_object(doc, str(path), silent=True)
        QtCore.QCoreApplication.processEvents()
        doc.recompute()
        # Native IFC draws the wall and the tessellated filling in one compound.
        check_close(sum(solid.Volume for solid in project.Shape.Solids) / 1e9, volume)
        model = ifc_tools.get_ifcfile(project)
        assert project.GlobalId == model.by_type("IfcProject")[0].GlobalId
        assert len(model.by_type("IfcRelVoidsElement")) == voids
    finally:
        App.closeDocument(doc.Name)


def check_rotated_wall():
    import Arch
    from ArchWindowPresets import makeWindowPreset

    doc = App.newDocument("RotatedOpening")
    try:
        wall = Arch.makeWall(length=4200, width=300, height=2700, align="Center")
        wall.Placement = App.Placement(App.Vector(2500, 1000, 200),
                                       App.Rotation(App.Vector(0, 0, 1), 30))
        local = App.Placement(App.Vector(-450, -150, 850), App.Rotation(App.Vector(1, 0, 0), 90))
        opening = makeWindowPreset("Opening only", 900, 1200, 50, 50, 10, 50, 50, 0, 0,
                                   wall.Placement.multiply(local))
        cutter = doc.addObject("Part::Feature", "OpeningCutter")
        shape = Part.makeBox(900, 302, 1200, App.Vector(-450, -151, 850))
        shape.Placement = wall.Placement.multiply(shape.Placement)
        cutter.Shape = shape
        opening.Subvolume = cutter
        opening.Hosts = [wall]
        doc.recompute()
        operation = apply(opening, Dimensions(1500, 1200, 0, 850, False))
        check_close(compare_walls(wall, output(operation, "Wall")).demolition_m3, 0.216)
    finally:
        App.closeDocument(doc.Name)


def check_line_based_wall():
    import Arch
    import Draft
    from ArchWindowPresets import makeWindowPreset

    doc = App.newDocument("LineBasedOpening")
    try:
        frame = App.Placement(App.Vector(2500, 1000, 200),
                              App.Rotation(App.Vector(0, 0, 1), 30))
        line = Draft.make_line(frame.Base, frame.multVec(App.Vector(5000, 0, 0)))
        wall = Arch.makeWall(line, width=200, height=3000, align="Center")
        doc.recompute()
        assert not can_select(wall)

        position = App.Placement(App.Vector(1590, -100, 800),
                                 App.Rotation(App.Vector(1, 0, 0), 90))
        window = makeWindowPreset("Fixed", 1000, 1000, 50, 50, 10, 50, 50, 0, 0,
                                  frame.multiply(position))
        window.Hosts = [wall]
        doc.recompute()
        assert window.Subvolume is None
        assert can_select(wall) and can_select(window)
        assert resolve(wall).window == resolve(window).window == window
        line_geometry = line.Shape.exportBrepToString()
        operation = apply(wall, Dimensions(1500, 1000, 0, 800, True))
        proposed = output(operation, "Wall")
        assert wall.Base == line and line.Shape.exportBrepToString() == line_geometry
        assert resolve(wall).operation == resolve(window).operation == operation
        assert can_select(proposed) and resolve(proposed).operation == operation
        volumes = compare_walls(wall, proposed)
        check_close(volumes.existing_m3, 2.8)
        check_close(volumes.proposed_m3, 2.7)
        check_close(volumes.demolition_m3, 0.1)
        check_close(volumes.infill_m3, 0)
        with TemporaryDirectory() as directory:
            for phase, volume, status in (("Existing", 2.8, "DEMOLISH"),
                                          ("Proposed", 2.7, "NEW")):
                path = Path(directory) / f"{phase}.ifc"
                export_phase(operation, phase, path)
                inspect_ifc(path, volume, status)
    finally:
        App.closeDocument(doc.Name)


def main():
    # FreeCADCmd has no Qt application. Native IFC queues Qt callbacks on import.
    qt_application = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    doc = App.openDocument(os.environ["RENOVATION_REFERENCE_MODEL"])
    doc.UndoMode = 1
    try:
        widening = Dimensions(1500, 1200, 0, 850, True)
        operation = apply(doc.Window, widening)
        assert operation.OriginalOpening.IfcType == "Opening Element"
        assert operation.OriginalOpening.Hosts == [doc.Wall]
        assert doc.Window.FillsOpening == operation.OriginalOpening and not doc.Window.Hosts
        page = output(operation, "Drawing")
        assert len(page.Views) == 4
        proposed = output(operation, "Wall")
        assert proposed.IfcType == "Wall"
        assert proposed.Subtractions == [output(operation, "Opening")]
        assert output(operation, "Window").IfcType == "Window"
        assert output(operation, "Window").FillsOpening == output(operation, "Opening")
        check_close(compare_walls(doc.Wall, proposed).demolition_m3, 0.216)

        operation_name = operation.Name
        doc.undo()
        doc.recompute()
        assert doc.getObject(operation_name) is None
        assert doc.Window.Hosts == [doc.Wall]
        doc.redo()
        doc.recompute()
        operation = doc.getObject(operation_name)
        assert operation.OriginalOpening.Hosts == [doc.Wall]

        for width, shift, demolition, infill in (
            (1700, 0, 0.288, 0),
            (600, 0, 0, 0.108),
            (900, 300, 0.108, 0.108),
            (900, 0, 0, 0),
        ):
            edited = apply(doc.Window, Dimensions(width, 1200, shift, 850, True))
            assert edited == operation
            volumes = compare_walls(doc.Wall, output(edited, "Wall"))
            check_close(volumes.existing_m3, 3.078)
            check_close(volumes.demolition_m3, demolition)
            check_close(volumes.infill_m3, infill)
        assert len(output(operation, "Drawing").Views) == 3
        object_names = [obj.Name for obj in doc.Objects]
        try:
            apply(operation, Dimensions(4200, 1200, 0, 850, True))
        except ValueError:
            pass
        else:
            raise AssertionError("An opening touching the wall edge was accepted.")
        assert [obj.Name for obj in doc.Objects] == object_names

        with TemporaryDirectory() as directory:
            directory = Path(directory)
            apply(operation, widening)
            existing_path = directory / "existing.ifc"
            filled_path = directory / "proposed-filled.ifc"
            vacant_path = directory / "proposed-open.ifc"
            export_phase(operation, "Existing", existing_path)
            export_phase(operation, "Proposed", filled_path)
            existing, old_wall, old_opening = inspect_ifc(existing_path, 3.078, "DEMOLISH")
            filled, new_wall, new_opening = inspect_ifc(filled_path, 2.862, "NEW")
            assert old_wall.GlobalId == new_wall.GlobalId and old_opening.GlobalId == new_opening.GlobalId
            assert existing.by_type("IfcWindow")[0].GlobalId != filled.by_type("IfcWindow")[0].GlobalId
            apply(output(operation, "Opening"), Dimensions(1500, 1200, 0, 850, False))
            assert output(operation, "Window") is None
            check_close(compare_walls(doc.Wall, output(operation, "Wall")).demolition_m3, 0.216)
            export_phase(operation, "Proposed", vacant_path)
            inspect_ifc(vacant_path, 2.862, None)
            for path, volume in [(existing_path, 3.078), (filled_path, 2.862), (vacant_path, 2.862)]:
                native_import_check(path, volume)

            saved = directory / "opening.FCStd"
            doc.saveAs(str(saved))
            App.closeDocument(doc.Name)
            doc = App.openDocument(str(saved))
            doc.recompute()
            operation = doc.getObject(operation_name)
            assert resolve(operation).initial_dimensions() == Dimensions(1500, 1200, 0, 850, False)
            check_close(compare_walls(doc.Wall, output(operation, "Wall")).demolition_m3, 0.216)
            assert len(output(operation, "Drawing").Views) == 4
    finally:
        App.closeDocument(doc.Name)
    check_rotated_wall()
    check_line_based_wall()
    qt_application.processEvents()
    print("MODIFY_OPENING_CHECK_OK")


if __name__ == "__main__":
    main()
