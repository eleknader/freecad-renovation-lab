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


def _has_comparison_inputs(result):
    before, after = result.PreviousWindow, result.ChangeWindow
    phase = result.TargetPhase
    return bool(before and after and before.Base and after.Base
                and result.BeforeWall and result.AfterWall and is_phase(phase)
                and getattr(after, "LifecyclePhase", None) == phase
                and before.Hosts == [result.BeforeWall] and after.Hosts == [result.AfterWall])


def change_wall_frame(result):
    wall = result.AfterWall
    parent_to_model = wall.getGlobalPlacement().multiply(wall.Placement.inverse())
    return parent_to_model.multiply(_wall_frame(wall))


def _set_window_shape(obj, window, shape):
    frame = window.getGlobalPlacement()
    if obj.Placement != frame:
        obj.Placement = frame
    if shape.isNull():
        obj.Shape = shape
    else:
        # A feature stores its outer shape placement separately from its geometry.
        local = Part.makeCompound([_placed(shape, frame.inverse())])
        local.Placement = frame
        obj.Shape = local


class PhaseChangeGeometry:
    def execute(self, obj):
        try:
            if _has_comparison_inputs(obj):
                self._update_shapes(obj)
            else:
                self._clear_geometry(obj)
        except (ValueError, Part.OCCError):
            # A broken dependency must not leave the previous quantities on the drawing.
            self._clear_geometry(obj)
            raise
        finally:
            _update_tree_visibility(obj)

    @staticmethod
    def _clear_geometry(obj):
        for prop in ("Shape", "RetainedShape", "DemolitionShape", "InfillShape"):
            shape = getattr(obj, prop, None)
            if shape is not None and not shape.isNull():
                setattr(obj, prop, Part.Shape())
        for prop in ("RetainedVolume", "DemolitionVolume", "InfillVolume"):
            if getattr(obj, prop).Value:
                setattr(obj, prop, 0)
        if obj.Visibility:
            obj.Visibility = False

    @staticmethod
    def _update_shapes(obj):
        before, after = model_shape(obj.BeforeWall), model_shape(obj.AfterWall)
        frame = change_wall_frame(obj)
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
        _set_window_shape(obj, obj.ChangeWindow, _placed(Part.makeCompound(edges), frame))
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

    def onDocumentRestored(self, obj):
        if App.GuiUp:
            from PySide import QtCore

            doc_name, name = obj.Document.Name, obj.Name
            QtCore.QTimer.singleShot(0, lambda: _restore_preview(doc_name, name))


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


class PhaseChangeView:
    def doubleClicked(self, view):
        if not _has_comparison_inputs(view.Object):
            return False
        _queue_preview(view.Object, from_double_click=True)
        return True

    def dumps(self):
        return None

    def loads(self, _state):
        pass


def _ensure_preview_view(result):
    """Keep the TechDraw projection out of 3D while the tree row is visible."""
    if not App.GuiUp:
        return
    from pivy import coin

    view = result.ViewObject
    if type(view.Proxy) is not PhaseChangeView:
        view.Proxy = PhaseChangeView()
    root = view.RootNode
    name = "RenovationDrawingSource"
    if any(str(root.getChild(index).getName()) == name for index in range(root.getNumChildren())):
        return
    style = coin.SoDrawStyle()
    style.setName(name)
    style.style = coin.SoDrawStyle.INVISIBLE
    style.setOverride(True)
    root.insertChild(style, 0)


def _restore_preview_view(result):
    _ensure_preview_view(result)
    if type(result.Proxy) is not PhaseChangeGeometry:
        result.Proxy = PhaseChangeGeometry()
    if not _has_comparison_inputs(result):
        result.Visibility = False
        if not result.isValid() or not result.Shape.isNull():
            result.touch()
            result.Document.recompute([result])
    elif result.Visibility and not preview_solids(result):
        # Older files could save the tree row as visible before creating its preview.
        result.Visibility = False
    _update_preview_visibility(result)


def _restore_preview(doc_name, name):
    doc = App.listDocuments().get(doc_name)
    result = doc.getObject(name) if doc else None
    if result is not None and "ChangeWindow" in result.PropertiesList:
        _restore_preview_view(result)


def _attach_change_to_window(result, window):
    if "Group" not in window.PropertiesList:
        # BIM's native view provider already claims Group entries. The hidden
        # link keeps that tree relationship out of the recompute graph.
        window.addProperty("App::PropertyLinkListHidden", "Group", "Lifecycle",
                           "Derived change geometry displayed under this window")
        window.setEditorMode("Group", 2)
    if result not in window.Group:
        window.Group = [*window.Group, result]
        result.touch()
    for group in result.InList:
        if getattr(group, "PhaseChangeGroup", False):
            group.removeObject(result)
            if not group.Group:
                group.Document.removeObject(group.Name)


def ensure_phase_change(window):
    """Keep one wall comparison linked to the preceding window state."""
    preceding = previous_window(window)
    if preceding is None:
        raise ValueError("Select a window version with a preceding wall state.")
    result = phase_change_result(window) or _add_result(window)
    if type(result.Proxy) is not PhaseChangeGeometry:
        result.Proxy = PhaseChangeGeometry()
        result.touch()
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
    _attach_change_to_window(result, window)
    _ensure_preview_view(result)
    _update_tree_visibility(result)
    return result


def phase_windows(phase):
    return [member for member in phase_members(phase) if previous_window(member) is not None]


class PhaseChangeSolid:
    def execute(self, obj):
        source = obj.ChangeComparison
        if source and _has_comparison_inputs(source):
            shape = getattr(source, obj.ChangePreviewShape)
            _set_window_shape(obj, source.ChangeWindow, shape if shape.Solids else Part.Shape())
        else:
            obj.Shape = Part.Shape()
        _set_solid_visibility(obj, bool(source and source.Visibility))

    def dumps(self):
        return None

    def loads(self, _state):
        pass


def preview_solids(result):
    return [obj for obj in result.InList if getattr(obj, "ChangeComparison", None) == result]


def _set_solid_visibility(solid, show):
    visible = show and not solid.Shape.isNull()
    if solid.Visibility != visible:
        solid.Visibility = visible


def _sync_preview_visibility(result):
    for solid in preview_solids(result):
        _set_solid_visibility(solid, result.Visibility)


def _update_preview_visibility(result):
    solids = preview_solids(result)
    if result.Visibility and _has_comparison_inputs(result) and (
            len(solids) < 3 or result.ChangeWindow.Visibility
            or result.AfterWall.Visibility):
        _queue_preview(result)
    else:
        _sync_preview_visibility(result)


def _queue_preview(result, *, from_double_click=False):
    from PySide import QtCore

    doc_name, name = result.Document.Name, result.Name
    QtCore.QTimer.singleShot(0, lambda: _open_preview(doc_name, name, from_double_click))


def _open_preview(doc_name, name, from_double_click):
    import FreeCADGui as Gui

    doc = App.listDocuments().get(doc_name)
    result = doc.getObject(name) if doc else None
    if result is None or "ChangeWindow" not in result.PropertiesList or not _has_comparison_inputs(result):
        return
    if not from_double_click and not result.Visibility:
        return
    try:
        show_phase_change_solids(result.ChangeWindow)
    except (ValueError, RuntimeError, Part.OCCError) as error:
        result.Visibility = False
        App.Console.PrintError(f"Show Phase Changes: {error}\n")
        return
    if doc == App.ActiveDocument:
        Gui.activateView("Gui::View3DInventor", True)


class PhasePreviewObserver:
    def slotChangedObject(self, obj, prop):
        if prop != "Visibility" or obj.Document.Restoring:
            return
        if "ChangeWindow" in obj.PropertiesList:
            _update_preview_visibility(obj)
            return
        if obj.Visibility:
            return
        if getattr(obj, "LifecycleTimeline", False):
            phases = obj.Group
        elif "LifecycleOrder" in obj.PropertiesList and is_phase(obj):
            phases = [obj]
        else:
            return
        for phase in phases:
            if is_phase(phase):
                for window in phase_windows(phase):
                    result = phase_change_result(window)
                    if result is not None:
                        result.Visibility = False
                        _sync_preview_visibility(result)


def install_preview_observer():
    import FreeCADGui as Gui

    from .lifecycle import install_membership_observer

    name = "_renovation_preview_observer"
    # Replace the observer from earlier development reloads. Observing GUI
    # changes can expose a generic Python view provider to native BIM objects.
    previous_gui = getattr(Gui, name, None)
    if previous_gui is not None:
        Gui.removeDocumentObserver(previous_gui)
        delattr(Gui, name)
    previous = getattr(App, name, None)
    if previous is not None:
        App.removeDocumentObserver(previous)
    observer = PhasePreviewObserver()
    App.addDocumentObserver(observer)
    setattr(App, name, observer)
    install_membership_observer()
    for doc in App.listDocuments().values():
        for result in doc.Objects:
            if "ChangeWindow" in result.PropertiesList:
                _restore_preview_view(result)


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
            if App.GuiUp:
                solid.ViewObject.ShowInTree = False
                solid.ViewObject.ShapeColor = color
                solid.ViewObject.Selectable = False
            solids[prop] = solid
        solid = solids[prop]
        if type(solid.Proxy) is not PhaseChangeSolid:
            solid.Proxy = PhaseChangeSolid()
            solid.touch()


def hide_phase_previews(doc):
    for obj in doc.Objects:
        if obj.Visibility and ("ChangeWindow" in obj.PropertiesList or "ChangeComparison" in obj.PropertiesList):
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
        _ensure_solids(result)
        doc.recompute()
        if App.GuiUp:
            from .lifecycle import _timeline

            for group in (_timeline(doc), result.TargetPhase):
                if not group.Visibility:
                    group.Visibility = True
        _show_window_phase(doc, result.TargetPhase)
        result.AfterWall.Visibility = False
        window.Visibility = False
        result.Visibility = True
        _sync_preview_visibility(result)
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


if App.GuiUp:
    from PySide import QtCore

    # Register once the GUI is ready, including after a development reload.
    QtCore.QTimer.singleShot(0, install_preview_observer)
