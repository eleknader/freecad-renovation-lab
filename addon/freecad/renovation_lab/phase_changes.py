"""Live quantities, 3D solids and elevation geometry for a versioned wall opening."""

from math import ceil, isclose

import FreeCAD as App
import Part

from .geometry import WALL_TYPES, compare_shapes, model_shape
from .lifecycle import is_phase, phase_members
from .opening import _placed, _wall_frame
from .window_version import _phase_order, window_versions


HATCH_SPACING = 150


def previous_window(window):
    versions = window_versions(window)
    if window not in versions[1:]:
        return None
    order = _phase_order(window)
    return max((version for version in versions if _phase_order(version) < order),
               key=_phase_order, default=None)


def change_window(selected):
    """Resolve a window from its own row, its host or an unambiguous phase."""
    selected = getattr(selected, "ChangeWindow", selected)
    if is_phase(selected):
        candidates = phase_members(selected)
    elif getattr(selected, "IfcType", None) in WALL_TYPES:
        candidates = [obj for obj in selected.InList if getattr(obj, "Hosts", []) == [selected]]
    else:
        candidates = [selected]
    windows = [window for window in candidates if previous_window(window) is not None]
    return windows[0] if len(windows) == 1 else None


def phase_change_result(window):
    return next((obj for obj in window.InList if getattr(obj, "ChangeWindow", None) == window), None)


class PhaseChangeGeometry:
    def execute(self, obj):
        try:
            self._update_shapes(obj)
        except (ValueError, Part.OCCError):
            # A broken dependency must not leave the previous quantities on the drawing.
            for prop in ("Shape", "RetainedShape", "DemolitionShape", "InfillShape"):
                if prop not in obj.PropertiesList:
                    continue
                setattr(obj, prop, Part.Shape())
            for prop in ("RetainedVolume", "DemolitionVolume", "InfillVolume"):
                setattr(obj, prop, 0)
            raise
        finally:
            _update_tree_visibility(obj)

    @staticmethod
    def _update_shapes(obj):
        if not obj.PreviousWindow or not obj.ChangeWindow:
            raise ValueError("The preceding and proposed windows are required for phase changes.")
        if obj.PreviousWindow.Hosts != [obj.BeforeWall] or obj.ChangeWindow.Hosts != [obj.AfterWall]:
            raise ValueError("The window hosts changed. Run Show Phase Changes again.")
        before, after = model_shape(obj.BeforeWall), model_shape(obj.AfterWall)
        frame = _wall_frame(obj.AfterWall)
        inverse = frame.inverse()
        before_bounds = _placed(before, inverse).BoundBox
        bounds = _placed(after, inverse).BoundBox
        directions = ("XMin", "XMax", "YMin", "YMax", "ZMin", "ZMax")
        if any(not isclose(getattr(before_bounds, axis), getattr(bounds, axis), abs_tol=0.001)
               for axis in directions):
            raise ValueError("The change elevation requires the same outer wall bounds in both phases.")

        volumes, demolition, infill = compare_shapes(before, after)
        # A section through a straight wall gives the front-elevation outline of a through-opening.
        plane = bounds.Center.y
        retained = before.common(after)
        edges = [edge for wire in _section(retained, inverse, plane) for edge in wire.Edges]
        edges.extend(_hatched_edges(demolition, inverse, plane, bounds.YLength, 1))
        edges.extend(_hatched_edges(infill, inverse, plane, bounds.YLength, -1))
        obj.Shape = _placed(Part.makeCompound(edges), frame)
        if "RetainedShape" in obj.PropertiesList:
            obj.RetainedShape = retained
        obj.DemolitionShape = demolition
        obj.InfillShape = infill
        obj.RetainedVolume = volumes.retained_m3 * 1e9
        obj.DemolitionVolume = volumes.demolition_m3 * 1e9
        obj.InfillVolume = volumes.infill_m3 * 1e9

    def dumps(self):
        return None

    def loads(self, _state):
        pass


def _section(shape, inverse, plane):
    return _placed(shape, inverse).slice(App.Vector(0, 1, 0), plane) if shape.Solids else []


def _hatched_edges(shape, inverse, plane, thickness, slope):
    if not shape.Solids:
        return []
    wires = _section(shape, inverse, plane)
    if not wires:
        raise ValueError("The change elevation requires through-openings in both wall states.")
    profile = Part.makeFace(wires, "Part::FaceMakerBullseye")
    if not isclose(profile.Area * thickness, shape.Volume, rel_tol=1e-8, abs_tol=0.1):
        raise ValueError("The change elevation requires through-openings in both wall states.")
    edges = [edge for wire in wires for edge in wire.Edges]
    for face in profile.Faces:
        bounds = face.BoundBox
        offsets = [z - slope * x for x in (bounds.XMin, bounds.XMax) for z in (bounds.ZMin, bounds.ZMax)]
        low, high = min(offsets), max(offsets)
        count = ceil((high - low) / HATCH_SPACING)
        for index in range(count):
            offset = low + (index + 0.5) * (high - low) / count
            start = App.Vector(bounds.XMin, plane, offset + slope * bounds.XMin)
            end = App.Vector(bounds.XMax, plane, offset + slope * bounds.XMax)
            edges.extend(Part.makeLine(start, end).common(face).Edges)
    return edges


def _add_result(window):
    result = window.Document.addObject("Part::FeaturePython", "PhaseChanges")
    result.Label = f"{window.LifecycleSource.Label} opening change"
    for kind, name, description in (
            ("App::PropertyLink", "ChangeWindow", "Window version being compared"),
            ("App::PropertyLink", "PreviousWindow", "Window in the preceding wall state"),
            ("App::PropertyLinkHidden", "TargetPhase", "Phase where the work takes place"),
            ("App::PropertyLink", "BeforeWall", "Preceding wall state"),
            ("App::PropertyLink", "AfterWall", "Wall state in the target phase"),
            ("App::PropertyVolume", "RetainedVolume", "Wall material present in both states"),
            ("App::PropertyVolume", "DemolitionVolume", "Wall material to remove"),
            ("App::PropertyVolume", "InfillVolume", "Wall material to add"),
            ("Part::PropertyPartShape", "RetainedShape", "Solid geometry of the wall to retain"),
            ("Part::PropertyPartShape", "DemolitionShape", "Solid geometry of the material to remove"),
            ("Part::PropertyPartShape", "InfillShape", "Solid geometry of the material to add")):
        result.addProperty(kind, name, "Phase Changes", description)
        result.setEditorMode(name, 2 if kind == "Part::PropertyPartShape" else 1)
        if kind in ("Part::PropertyPartShape", "App::PropertyVolume"):
            result.setPropertyStatus(name, "Output")
    result.ChangeWindow = window
    result.Proxy = PhaseChangeGeometry()
    result.Visibility = False
    return result


def _update_tree_visibility(result):
    if not App.GuiUp:
        return
    visible = bool(result.DemolitionVolume.Value or result.InfillVolume.Value)
    if result.ViewObject.ShowInTree != visible:
        result.ViewObject.ShowInTree = visible
    group = next((obj for obj in result.InList if getattr(obj, "PhaseChangeGroup", False)), None)
    if group is not None:
        visible = any(obj.ViewObject.ShowInTree for obj in group.Group)
        if group.ViewObject.ShowInTree != visible:
            group.ViewObject.ShowInTree = visible


def _change_group(phase):
    group = next((obj for obj in phase.Group if getattr(obj, "PhaseChangeGroup", False)), None)
    if group is None:
        group = phase.Document.addObject("App::DocumentObjectGroup", "LifecycleChanges")
        group.Label = "Changes"
        group.addProperty("App::PropertyBool", "PhaseChangeGroup", "Lifecycle")
        group.PhaseChangeGroup = True
        group.setEditorMode("PhaseChangeGroup", 2)
        phase.addObject(group)
    return group


def ensure_phase_change(window):
    """Keep one wall comparison linked to the preceding window state."""
    preceding = previous_window(window)
    if preceding is None:
        raise ValueError("Select a window version with a preceding wall state.")
    result = phase_change_result(window) or _add_result(window)
    # Older drawings link back to the phase. Group ownership requires a hidden backlink.
    if result.getTypeIdOfProperty("TargetPhase") != "App::PropertyLinkHidden":
        result.removeProperty("TargetPhase")
        result.addProperty("App::PropertyLinkHidden", "TargetPhase", "Phase Changes",
                           "Phase where the work takes place")
        result.setEditorMode("TargetPhase", 1)
        if result.Label == "Phase change geometry":
            result.Label = f"{window.LifecycleSource.Label} opening change"
    if "RetainedShape" not in result.PropertiesList:
        result.addProperty("Part::PropertyPartShape", "RetainedShape", "Phase Changes",
                           "Solid geometry of the wall to retain")
        result.setEditorMode("RetainedShape", 2)
        for prop in ("RetainedShape", "DemolitionShape", "InfillShape",
                     "RetainedVolume", "DemolitionVolume", "InfillVolume"):
            result.setPropertyStatus(prop, "Output")
    phase = window.LifecyclePhase
    for prop, value in (("PreviousWindow", preceding), ("BeforeWall", preceding.Hosts[0]),
                        ("AfterWall", window.Hosts[0]), ("TargetPhase", phase)):
        if getattr(result, prop) != value:
            setattr(result, prop, value)
    group = _change_group(phase)
    if result not in group.Group:
        group.addObject(result)
    _update_tree_visibility(result)
    return result


def phase_windows(phase):
    return [member for member in phase_members(phase) if previous_window(member) is not None]


class PhaseChangeSolid:
    def execute(self, obj):
        source = obj.ChangeComparison
        shape = getattr(source, obj.ChangePreviewShape) if source else Part.Shape()
        obj.Shape = shape if shape.Solids else Part.Shape()

    def dumps(self):
        return None

    def loads(self, _state):
        pass


def preview_solids(result):
    return [obj for obj in result.InList if getattr(obj, "ChangeComparison", None) == result]


def _ensure_solids(result):
    solids = {solid.ChangePreviewShape: solid for solid in preview_solids(result)}
    for prop, color in (("RetainedShape", (0.67, 0.69, 0.72)),
                        ("DemolitionShape", (0.82, 0.20, 0.16)),
                        ("InfillShape", (0.26, 0.68, 0.34))):
        if prop not in solids:
            solid = result.Document.addObject("Part::FeaturePython", "PhaseChangeSolid")
            solid.Label = prop.removesuffix("Shape")
            solid.addProperty("App::PropertyLink", "ChangeComparison", "Phase Changes")
            solid.addProperty("App::PropertyString", "ChangePreviewShape", "Phase Changes")
            solid.ChangeComparison = result
            solid.ChangePreviewShape = prop
            solid.setEditorMode("ChangeComparison", 2)
            solid.setEditorMode("ChangePreviewShape", 2)
            solid.Proxy = PhaseChangeSolid()
            if App.GuiUp:
                solid.ViewObject.ShowInTree = False
                solid.ViewObject.ShapeColor = color
                solid.ViewObject.Selectable = False
            solids[prop] = solid
    return solids.values()


def hide_change_solids(doc):
    for obj in doc.Objects:
        if "ChangePreviewShape" in obj.PropertiesList and obj.Visibility:
            obj.Visibility = False


def show_phase_change_solids(window):
    """Show retained, demolished and infill solids for one opening in 3D."""
    from .window_version import _show_window_phase

    doc = window.Document
    doc.openTransaction("Show Phase Changes")
    try:
        result = ensure_phase_change(window)
        doc.recompute()
        if not result.isValid() or result.Shape.isNull():
            raise ValueError("The wall states could not be compared. See Report View for details.")
        solids = _ensure_solids(result)
        doc.recompute()
        _show_window_phase(doc, result.TargetPhase)
        result.AfterWall.Visibility = False
        window.Visibility = False
        for solid in solids:
            solid.Visibility = True
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    return result


def show_phase_changes(window, page=None):
    """Create or refresh the result and retain its TechDraw placement."""
    from .drawing import add_phase_change_elevation, phase_change_elevation

    doc = window.Document
    if page is not None and (page.Document != doc or not page.isDerivedFrom("TechDraw::DrawPage")
                             or not page.Template):
        raise ValueError("Select a TechDraw sheet with a template in the current document.")

    doc.openTransaction("Create Change Drawing")
    try:
        result = ensure_phase_change(window)
        doc.recompute()
        if not result.isValid() or result.Shape.isNull():
            raise ValueError("The wall states could not be compared. See Report View for details.")
        view = phase_change_elevation(result) or add_phase_change_elevation(result, page)
        doc.recompute()
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    return result, view
