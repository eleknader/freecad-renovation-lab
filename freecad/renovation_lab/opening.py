"""One phase-aware rectangular opening in a native FreeCAD BIM wall."""

from dataclasses import dataclass
from math import isfinite
from uuid import uuid4

import FreeCAD as App
import Part

from .geometry import WALL_TYPES, compare_shapes, model_shape

OPENING_TYPE = "Opening Element"
OPENING_TYPES = (OPENING_TYPE, "Window")
TOLERANCE = 0.0001


@dataclass(frozen=True)
class Dimensions:
    width: float
    height: float
    shift: float
    sill: float
    replace_window: bool


@dataclass
class Source:
    wall: object
    opening: object
    window: object
    operation: object
    frame: object
    bounds: object
    original: object
    solid: object
    gross: object
    cut: object
    other_windows: tuple

    def initial_dimensions(self):
        if self.operation:
            op = self.operation
            return Dimensions(op.Width.Value, op.Height.Value, op.HorizontalOffset.Value,
                              op.SillHeight.Value, op.ReplaceWindow)
        return Dimensions(self.original.XLength, self.original.ZLength, 0,
                          self.original.ZMin - self.bounds.ZMin, self.window is not None)

    def signature(self):
        return (self.wall.Name, self.opening.Name if self.opening else None,
                self.window.Name if self.window else None, self.initial_dimensions(),
                self.solid.exportBrepToString())


def output(operation, role):
    return next((obj for obj in operation.InList
                 if getattr(obj, "OpeningOutput", "") == role
                 and getattr(obj, "RenovationOperation", None) == operation), None)


def _hosted_objects(wall):
    return [obj for obj in wall.InList if wall in getattr(obj, "Hosts", [])]


def opening_fillings(opening):
    return [obj for obj in opening.InList if getattr(obj, "FillsOpening", None) == opening]


def wall_cutter(element):
    return getattr(element, "FillsOpening", None) or element


def wall_opening_objects(wall):
    for opening in _hosted_objects(wall):
        yield opening
        yield from opening_fillings(opening)


def _set_filled_opening(window, opening):
    _property(window, "Link", "FillsOpening", opening)
    window.setEditorMode("FillsOpening", 1)
    if "Group" not in opening.PropertiesList:
        opening.addProperty("App::PropertyLinkListHidden", "Group", "Lifecycle",
                            "Objects displayed under this opening")
        opening.setEditorMode("Group", 2)
    opening.Group = [*opening.Group, window]


def _single_opening(wall):
    hosted = _hosted_objects(wall)
    if len(hosted) == 1 and getattr(hosted[0], "IfcType", "") in OPENING_TYPES:
        return hosted[0]
    return None


def can_select(obj):
    kind = getattr(obj, "IfcType", "")
    if kind in WALL_TYPES:
        return bool(getattr(obj, "RenovationOperation", None) or _single_opening(obj))
    return (kind in OPENING_TYPES
            or "OriginalOpening" in obj.PropertiesList)


def resolve(selected, *, allow_other_windows=False):
    """Resolve the target and verify the cuts in its native wall."""
    from .element_history import manages_element

    operation = getattr(selected, "RenovationOperation", None)
    if "OriginalOpening" in selected.PropertiesList:
        operation = selected
    if operation:
        selected = operation.OriginalOpening
    if not selected:
        raise ValueError("The original opening is missing.")
    kind = getattr(selected, "IfcType", "")
    if kind in WALL_TYPES:
        selected = _single_opening(selected)
        if not selected:
            raise ValueError("Select a wall with one BIM window or opening.")
        kind = selected.IfcType
    if kind == "Window" and getattr(selected, "FillsOpening", None):
        selected = selected.FillsOpening
        kind = OPENING_TYPE
    if kind not in OPENING_TYPES or len(getattr(selected, "Hosts", [])) != 1:
        raise ValueError("Select one BIM opening or window hosted by one wall.")
    wall, = selected.Hosts
    if manages_element(wall):
        raise ValueError("This host has independent element history. Select a wall with dedicated opening history.")
    _validate_wall(wall)
    others = tuple(obj for obj in _hosted_objects(wall) if obj != selected)
    if others and not (allow_other_windows and kind == "Window"):
        raise ValueError("Modify Opening supports a single cut in the source wall.")
    if any((obj.IfcType != "Window" and (obj.IfcType != OPENING_TYPE or not
               getattr(getattr(obj, "CloneOf", None) or obj, "LifecycleOpening", False))) or obj.Hosts != [wall]
           or getattr(obj, "FillsOpening", None) or getattr(obj, "Subvolume", None)
           or (getattr(obj, "CloneOf", None) and not getattr(obj, "LifecycleRetained", False))
           or not callable(getattr(getattr(obj, "Proxy", None), "getSubVolume", None))
           for obj in others):
        raise ValueError("A shared wall supports other native BIM windows with standard wall cutters.")

    opening = selected if kind == OPENING_TYPE else None
    window = selected if kind == "Window" else None
    if opening:
        operation = operation or next((obj for obj in opening.InList
                                       if getattr(obj, "OriginalOpening", None) == opening), None)
        fillings = opening_fillings(opening)
        if len(fillings) > 1:
            raise ValueError("The opening has more than one filling.")
        window = next(iter(fillings), None)

    return _source_geometry(wall, selected, opening, window, operation, other_windows=others)


def _validate_wall(wall):
    if (getattr(wall, "IfcType", "") not in WALL_TYPES
            or wall.Additions or wall.Subtractions or wall.MakeBlocks or wall.CloneOf
            or getattr(wall.Material, "Materials", [])
            or (wall.Placement.Rotation.multVec(App.Vector(0, 0, 1)) - App.Vector(0, 0, 1)).Length > TOLERANCE
            or not wall.getGlobalPlacement().isSame(wall.Placement)):
        raise ValueError("Select a straight, vertical BIM wall with a single material layer.")


def _source_geometry(wall, cutter, opening, window, operation=None, *, other_windows=()):
    """Resolve the same through-opening geometry for either hosting convention."""
    solid, frame, bounds, gross = _wall_geometry(wall)
    inverse = frame.inverse()
    cut = cutter.Proxy.getSubVolume(cutter, host=wall)
    if not cut or cut.isNull():
        raise ValueError("The selected object has no wall cutter.")
    original = _placed(cut, inverse).BoundBox
    opening_box = _box(bounds, original.XMin, original.ZMin, original.XLength, original.ZLength)
    expected = gross.cut(_placed(opening_box, frame))
    for other in other_windows:
        other_cut = other.Proxy.getSubVolume(other, host=wall)
        if not other_cut or other_cut.isNull():
            raise ValueError(f"{other.Label} has no wall cutter.")
        expected = expected.cut(other_cut)
    diff, _, _ = compare_shapes(solid, expected)
    if max(diff.demolition_m3, diff.infill_m3) > 1e-8:
        raise ValueError("The wall must reproduce the selected rectangular through-opening and all other cuts.")
    return Source(wall, opening, window, operation, frame, bounds, original, solid, gross, cut,
                  other_windows)


def _wall_geometry(wall):
    solid = model_shape(wall)
    frame = _wall_frame(wall)
    bounds = _placed(solid, frame.inverse()).BoundBox
    gross = _placed(Part.makeBox(bounds.XLength, bounds.YLength, bounds.ZLength,
                                App.Vector(bounds.XMin, bounds.YMin, bounds.ZMin)), frame)
    return solid, frame, bounds, gross


def _wall_frame(wall):
    if not wall.Base:
        return wall.Placement

    import Arch

    if not Arch.is_debasable(wall):
        raise ValueError("The BIM wall base must be a single straight line.")
    start, end = [vertex.Point for vertex in wall.Base.Shape.Edges[0].Vertexes]
    axis = end - start
    if axis.Length <= TOLERANCE or abs(axis.z) > TOLERANCE:
        raise ValueError("The BIM wall baseline must be horizontal.")
    up = App.Vector(0, 0, 1)
    rotation = App.Rotation(axis, up.cross(axis), up, "ZXY")
    return App.Placement(start, rotation)


def make_rectangular_wall(source):
    """Create a native wall from the evaluated outer bounds of a supported source."""
    import Arch

    bounds = source.bounds
    origin = App.Vector(bounds.Center.x, bounds.Center.y, bounds.ZMin)
    wall = Arch.makeWall(length=bounds.XLength, width=bounds.YLength,
                         height=bounds.ZLength, align="Center", name="Wall")
    wall.Offset = 0
    wall.Placement = App.Placement(source.frame.multVec(origin), source.frame.Rotation)
    if source.wall.Document == wall.Document:
        wall.Material = source.wall.Material
    return wall


def _placed(shape, placement):
    result = shape.copy()
    result.Placement = placement.multiply(result.Placement)
    return result


def _box(bounds, left, bottom, width, height):
    return Part.makeBox(width, bounds.YLength + 2, height,
                        App.Vector(left, bounds.YMin - 1, bottom))


def evaluate(source, dimensions):
    if not all(isfinite(value) for value in (dimensions.width, dimensions.height,
                                              dimensions.shift, dimensions.sill)):
        raise ValueError("Enter finite opening dimensions.")
    if dimensions.width <= TOLERANCE or dimensions.height <= TOLERANCE:
        raise ValueError("Width and height must be positive.")
    if dimensions.replace_window and min(dimensions.width, dimensions.height) <= 100:
        raise ValueError("The fixed window needs width and height over 100 mm.")
    bounds = source.bounds
    left = source.original.Center.x + dimensions.shift - dimensions.width / 2
    bottom = bounds.ZMin + dimensions.sill
    if (left <= bounds.XMin + TOLERANCE or left + dimensions.width >= bounds.XMax - TOLERANCE
            or bottom <= bounds.ZMin + TOLERANCE or bottom + dimensions.height >= bounds.ZMax - TOLERANCE):
        raise ValueError("Keep the full opening inside the wall edges.")
    cutter = _placed(_box(bounds, left, bottom, dimensions.width, dimensions.height),
                     source.frame)
    volumes, _, _ = compare_shapes(source.solid, source.gross.cut(cutter))
    return volumes, cutter, left, bottom


def _property(obj, kind, name, value):
    if name not in obj.PropertiesList:
        obj.addProperty("App::Property" + kind, name, "Renovation")
    setattr(obj, name, value)
    obj.setEditorMode(name, 1)


def mark_output(obj, operation, role):
    _property(obj, "Link", "RenovationOperation", operation)
    _property(obj, "String", "OpeningOutput", role)
    return obj


def _store_dimensions(obj, dimensions):
    for name, value in (("Width", dimensions.width), ("Height", dimensions.height),
                        ("HorizontalOffset", dimensions.shift), ("SillHeight", dimensions.sill)):
        _property(obj, "Length", name, value)
    _property(obj, "Bool", "ReplaceWindow", dimensions.replace_window)


def _preset(name, width, height, placement):
    from ArchWindowPresets import makeWindowPreset

    created = makeWindowPreset(name, width, height, 50, 50, 10, 50, 50, 0, 0, placement)
    if created is None:
        raise ValueError(f"Unable to create the BIM {name} preset.")
    return created


def _sketch_placement(frame, left, depth, bottom):
    return frame.multiply(App.Placement(
        App.Vector(left, depth, bottom), App.Rotation(App.Vector(1, 0, 0), 90),
    ))


def _stable_id(obj):
    return getattr(obj, "IfcData", {}).get("IfcUID") or uuid4().hex


def _new_operation(source):
    doc = source.wall.Document
    opening = source.opening
    if not opening:
        original = source.original
        opening = _preset("Opening only", original.XLength, original.ZLength,
                          _sketch_placement(source.frame, original.XMin, source.bounds.YMin, original.ZMin))
        opening.Label = "Existing opening"
        cutter = source.window.Subvolume
        if not cutter or not source.window.Placement.isSame(opening.Placement):
            cutter = doc.addObject("Part::Feature", "OriginalOpeningCutter")
            cutter.Shape = _placed(source.cut, opening.Placement.inverse())
        opening.Subvolume = cutter
        opening.Hosts = [source.wall]
        source.window.Hosts = []
        source.window.Subvolume = None
        _property(source.window, "Link", "FillsOpening", opening)
        source.wall.touch()
        doc.recompute()

    phase = doc.getObject("RenovationPhase")
    if phase is None:
        phase = doc.addObject("App::FeaturePython", "RenovationPhase")
        phase.Label = "Renovation"
    op = doc.addObject("App::FeaturePython", "OpeningModification")
    op.Label = "Opening modification"
    _property(op, "Link", "OriginalOpening", opening)
    _property(op, "Link", "Phase", phase)
    for name, value in (("WallId", _stable_id(source.wall)), ("OpeningId", _stable_id(opening)),
                        ("ExistingWindowId", _stable_id(source.window)), ("ReplacementId", uuid4().hex),
                        ("ProjectId", uuid4().hex), ("SiteId", uuid4().hex),
                        ("BuildingId", uuid4().hex), ("StoreyId", uuid4().hex)):
        _property(op, "String", name, value)
    return op


def _proposed_objects(source, op, dimensions, shape, left, bottom):
    import Arch

    doc = op.Document
    wall = output(op, "Wall")
    opening = output(op, "Opening")
    cutter = output(op, "Cutter")
    bounds = source.bounds
    placement = _sketch_placement(source.frame, left, bounds.YMin, bottom)
    # A traced wall keeps its existing baseline. Use its evaluated extents
    # to place the separate proposed wall in model coordinates.
    line_based = bool(source.wall.Base)
    if wall is None:
        wall = mark_output(Arch.makeWall(length=bounds.XLength, width=bounds.YLength,
                                         height=bounds.ZLength, name="Proposed wall"), op, "Wall")
        if not line_based:
            for prop in ("Length", "Width", "Height", "Offset"):
                wall.setExpression(prop, f"{source.wall.Name}.{prop}")
        wall.Material = source.wall.Material
        opening = mark_output(_preset("Opening only", dimensions.width, dimensions.height, placement),
                              op, "Opening")
        opening.Label = "Proposed opening"
        cutter = mark_output(doc.addObject("Part::Feature", "ProposedOpeningCutter"), op, "Cutter")
        opening.Subvolume = cutter
        wall.Subtractions = [opening]
    if line_based:
        wall.Align = "Center"
        wall.Offset = 0
        wall.Length = bounds.XLength
        wall.Width = bounds.YLength
        wall.Height = bounds.ZLength
        origin = App.Vector(bounds.Center.x, bounds.Center.y, bounds.ZMin)
        wall.Placement = App.Placement(source.frame.multVec(origin), source.frame.Rotation)
    else:
        wall.Align = source.wall.Align
        wall.Placement = source.frame
    opening.Base.Placement = placement
    opening.Width = dimensions.width
    opening.Height = dimensions.height

    window = output(op, "Window")
    if dimensions.replace_window:
        window_placement = _sketch_placement(source.frame, left, bounds.Center.y, bottom)
        if window is None:
            window = mark_output(_preset("Fixed", dimensions.width, dimensions.height, window_placement),
                                 op, "Window")
            window.Label = "Replacement window"
            _property(window, "Link", "FillsOpening", opening)
        window.Width = dimensions.width
        window.Height = dimensions.height
        window.Base.Placement = window_placement
    elif window:
        sketch = window.Base
        doc.removeObject(window.Name)
        doc.removeObject(sketch.Name)
        window = None
    doc.recompute()
    # Native BIM windows apply their own placement when reading Subvolume.
    cutter.Shape = _placed(shape, opening.Placement.inverse())
    group = output(op, "Proposed group")
    if group is None:
        group = mark_output(doc.addObject("App::DocumentObjectGroup", "OpeningProposed"),
                            op, "Proposed group")
        group.Label = "Proposed opening phase"
    group.Group = [obj for obj in (wall, window) if obj]
    doc.recompute()
    return wall, opening, window


def apply(selected, dimensions):
    """Create or edit the opening operation as a single FreeCAD undo step."""
    from .drawing import update_drawing

    source = resolve(selected)
    doc = source.wall.Document
    if doc != App.ActiveDocument:
        raise ValueError("Activate the document containing the opening.")
    expected, cutter, left, bottom = evaluate(source, dimensions)
    doc.openTransaction("Modify Opening")
    try:
        operation = source.operation or _new_operation(source)
        _store_dimensions(operation, dimensions)
        wall, opening, window = _proposed_objects(source, operation, dimensions, cutter, left, bottom)
        original = model_shape(source.wall)
        same, _, _ = compare_shapes(source.solid, original)
        result, demolition, infill = compare_shapes(original, model_shape(wall))
        if (max(same.demolition_m3, same.infill_m3) > 1e-8
                or abs(result.demolition_m3 - expected.demolition_m3) > 1e-8
                or abs(result.infill_m3 - expected.infill_m3) > 1e-8
                or window and not window.Shape.Solids):
            raise ValueError("The native wall or window does not match the preview geometry.")
        for name, value in (("DemolitionVolume", result.demolition_m3),
                            ("InfillVolume", result.infill_m3),
                            ("RetainedVolume", result.retained_m3)):
            _property(operation, "Volume", name, value * 1e9)
        update_drawing(source, operation, wall, opening, window, demolition, infill)
        doc.recompute()
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        doc.recompute()
        raise
    return operation
