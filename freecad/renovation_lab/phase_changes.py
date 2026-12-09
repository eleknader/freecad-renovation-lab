"""Live quantities, 3D solids and elevation geometry for a versioned wall opening."""

from contextlib import contextmanager
from math import ceil, isclose

import FreeCAD as App
import Part

from .geometry import WALL_TYPES, compare_shapes, model_shape
from .lifecycle import is_phase, phase_members
from .opening import _hosted_objects, _placed, _wall_frame, wall_cutter
from .window_version import _original, _phase_order, _show_wall_openings, window_versions


HATCH_SPACING = 150
PREVIEW_COLORS = {
    "DemolitionShape": (0.82, 0.20, 0.16),
    "InfillShape": (0.26, 0.68, 0.34),
    "RetainedShape": (0.67, 0.69, 0.72),
}
_updating_previews = set()
WALL_BOUNDS_MISMATCH = (
    "Wall versions must share their outer bounds for an opening comparison. "
    "Undo the individual edit or move the wall in all phases."
)


def previous_window(window):
    if getattr(window, "LifecycleRetained", False):
        return None
    versions = window_versions(window)
    if window not in versions[1:]:
        return None
    order = _phase_order(window)
    return max((version for version in versions if _phase_order(version) < order),
               key=_phase_order, default=None)


def change_window(selected):
    """Resolve a window from its own row, its host or an unambiguous phase."""
    selected = getattr(selected, "ChangeComparison", selected)
    selected = getattr(selected, "ChangeWindow", selected)
    if is_phase(selected):
        candidates = phase_members(selected)
    elif getattr(selected, "IfcType", None) in WALL_TYPES:
        candidates = _hosted_objects(selected)
        candidates.extend(obj.ChangeWindow for obj in selected.InList if getattr(obj, "AfterWall", None) == selected
                          and _is_removal(getattr(obj, "ChangeWindow", None)))
    else:
        candidates = [selected]
    windows = []
    for window in candidates:
        result = phase_change_result(window) if window is not None else None
        if previous_window(window) is not None or (_is_opening_action(window) and result
                and (result.DemolitionVolume.Value or result.InfillVolume.Value)):
            windows.append(window)
    return windows[0] if len(windows) == 1 else None


def phase_change_result(window):
    return next((obj for obj in window.InList if getattr(obj, "ChangeWindow", None) == window), None)


def _has_comparison_inputs(result):
    before, after = result.PreviousWindow, result.ChangeWindow
    phase = result.TargetPhase
    if _is_opening_action(after):
        if not (result.BeforeWall and result.AfterWall and is_phase(phase) and after.LifecyclePhase == phase):
            return False
        if _is_removal(after):
            cutter = wall_cutter(before)
            return bool(cutter and cutter.Hosts == [result.BeforeWall] and (cutter.Base or cutter.CloneOf))
        if after_opening := getattr(after, "FillsOpening", None):
            return bool(after.Base and after_opening.Hosts == [result.AfterWall])
        return bool(after.Base and after.Hosts == [result.AfterWall])
    return bool(before and after and (before.Base or before.CloneOf) and after.Base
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
            if getattr(obj, "ComparisonStatus", ""):
                obj.ComparisonStatus = ""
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
            PhaseChangeGeometry._clear_geometry(obj)
            if "ComparisonStatus" in obj.PropertiesList:
                obj.ComparisonStatus = WALL_BOUNDS_MISMATCH
            return

        volumes, removal, addition = compare_shapes(before, after)
        demolition = _opening_work(obj, removal, demolition=True)
        infill = _opening_work(obj, addition, demolition=False)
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
        obj.DemolitionVolume = demolition.Volume if demolition.Solids else 0
        obj.InfillVolume = infill.Volume if infill.Solids else 0

    def dumps(self):
        return None

    def loads(self, _state):
        pass

    def onDocumentRestored(self, obj):
        if App.GuiUp:
            from PySide import QtCore

            doc_name, name = obj.Document.Name, obj.Name
            QtCore.QTimer.singleShot(0, lambda: _restore_preview(doc_name, name))


def _action_cut(result, demolition):
    target = result.ChangeWindow
    if getattr(target, "FillsOpening", None):
        return None
    if _is_removal(target) and (demolition or (not getattr(target, "RemovedOpening", None)
            and (target.RetainedOpening or getattr(result.PreviousWindow, "FillsOpening", None)))):
        return None
    window = target if demolition else wall_cutter(result.PreviousWindow)
    host = result.AfterWall if demolition else result.BeforeWall
    return window.Proxy.getSubVolume(window, host=host) if window else None


def _work_owner(result):
    target = result.ChangeWindow
    source = getattr(target, "RemovedOpening", None) or getattr(target, "RemovedWindow", None) or target
    return _original(source).Name, target.Name


def _opening_work(result, difference, *, demolition):
    """Attribute wall work to its openings, assigning shared regions only once."""
    if not difference.Solids:
        return difference
    cut = _action_cut(result, demolition)
    if not cut or cut.isNull():
        return Part.Shape()
    work = difference.common(cut)
    owner = _work_owner(result)
    for peer in result.AfterWall.InList:
        if (getattr(peer, "AfterWall", None) == result.AfterWall and getattr(peer, "TargetPhase", None) == result.TargetPhase
                and _has_comparison_inputs(peer) and _work_owner(peer) < owner):
            peer_cut = _action_cut(peer, demolition)
            if peer_cut and not peer_cut.isNull():
                work = work.cut(peer_cut)
    return work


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


def _add_comparison_status(result):
    if "ComparisonStatus" not in result.PropertiesList:
        result.addProperty("App::PropertyString", "ComparisonStatus", "Phase Changes",
                           "Reason an opening comparison is unavailable")
        result.setEditorMode("ComparisonStatus", 1)
        result.setPropertyStatus("ComparisonStatus", "Output")
        result.touch()


def _update_tree_visibility(result):
    if not App.GuiUp:
        return
    has_changes = bool(result.DemolitionVolume.Value or result.InfillVolume.Value)
    visible = has_changes or bool(getattr(result, "ComparisonStatus", ""))
    if result.ViewObject.ShowInTree != visible:
        result.ViewObject.ShowInTree = visible
    if not has_changes and result.Visibility:
        result.Visibility = False


class PhaseChangeView:
    def attach(self, view):
        self.Object = view.Object

    def claimChildren(self):
        return preview_solids(self.Object)

    def canRemoveChildrenFromRoot(self):
        return True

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
    had_status = "ComparisonStatus" in result.PropertiesList
    _add_comparison_status(result)
    _ensure_preview_view(result)
    if type(result.Proxy) is not PhaseChangeGeometry:
        result.Proxy = PhaseChangeGeometry()
    existing = preview_solids(result)
    roles = {solid.ChangePreviewShape for solid in existing if solid.Visibility}
    if not _has_comparison_inputs(result):
        _set_preview_visibility(result, False)
        if not result.isValid() or not result.Shape.isNull():
            result.touch()
            result.Document.recompute([result])
        return
    with _preview_update(result.Document):
        _attach_change_to_window(result, result.ChangeWindow)
        _ensure_solids(result)
        _label_change_result(result)
        if (not had_status or not result.isValid() or len(existing) < len(PREVIEW_COLORS)
                or len(_hosted_objects(result.BeforeWall)) > 1):
            result.touch()
            result.Document.recompute([result, *preview_solids(result)])
        _update_tree_visibility(result)
        _set_preview_visibility(result, result.Visibility and _phase_visible(result),
                                roles=roles if existing else None)


def _restore_preview(doc_name, name):
    doc = App.listDocuments().get(doc_name)
    result = doc.getObject(name) if doc else None
    if result is not None and "ChangeWindow" in result.PropertiesList:
        from .lifecycle import _refresh_members

        _refresh_members(doc)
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
    if _is_opening_action(window):
        result = phase_change_result(window)
        if result is None:
            raise ValueError("The opening action has no wall comparison.")
        return result
    preceding = previous_window(window)
    if preceding is None:
        raise ValueError("Select a window version with a preceding wall state.")
    result = phase_change_result(window) or _add_result(window)
    _add_comparison_status(result)
    if type(result.Proxy) is not PhaseChangeGeometry:
        result.Proxy = PhaseChangeGeometry()
        result.touch()
    # Older drawings link back to the phase. Group ownership requires a hidden backlink.
    if result.getTypeIdOfProperty("TargetPhase") != "App::PropertyLinkHidden":
        result.removeProperty("TargetPhase")
        result.addProperty("App::PropertyLinkHidden", "TargetPhase", "Phase Changes",
                           "Phase where the work takes place")
        result.setEditorMode("TargetPhase", 1)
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
    _ensure_solids(result)
    _label_change_result(result)
    _update_tree_visibility(result)
    return result


def _is_removal(obj):
    return bool(getattr(obj, "RemovedWindow", None) or getattr(obj, "RemovedOpening", None))


def _is_opening_action(obj):
    return bool(_is_removal(obj) or
                (getattr(obj, "FillsOpening", None) and not getattr(obj, "LifecycleRetained", False)) or
                (getattr(obj, "LifecycleOpening", False) and not getattr(obj, "FormerFilling", None)))


def ensure_opening_action(target, phase, before, after, previous=None):
    result = _add_result(target)
    _add_comparison_status(result)
    result.TargetPhase, result.BeforeWall, result.AfterWall = phase, before, after
    result.PreviousWindow = previous
    _attach_change_to_window(result, target)
    _label_change_result(result)
    _ensure_preview_view(result)
    _ensure_solids(result)
    return result


def phase_windows(phase):
    return [member for member in phase_members(phase)
            if _is_opening_action(member) or previous_window(member) is not None]


class PhaseChangeSolid:
    def execute(self, obj):
        source = obj.ChangeComparison
        was_empty = obj.Shape.isNull()
        if source and _has_comparison_inputs(source):
            shape = getattr(source, obj.ChangePreviewShape)
            _set_window_shape(obj, source.ChangeWindow, shape if shape.Solids else Part.Shape())
        else:
            obj.Shape = Part.Shape()
        _set_solid_visibility(obj, bool(source and source.Visibility and (was_empty or obj.Visibility)))
        _update_solid_row(obj)

    def dumps(self):
        return None

    def loads(self, _state):
        pass


def preview_solids(result):
    solids = {obj.ChangePreviewShape: obj for obj in result.InList
              if getattr(obj, "ChangeComparison", None) == result}
    return [solids[prop] for prop in PREVIEW_COLORS if prop in solids]


def remove_comparison(result):
    from .drawing import hide_deleted_phase_elevation

    doc = result.Document
    hide_deleted_phase_elevation(result)
    for solid in preview_solids(result):
        doc.removeObject(solid.Name)
    doc.removeObject(result.Name)


def _label_change_result(result):
    window = result.ChangeWindow
    phase = result.TargetPhase
    original = getattr(window, "LifecycleSource", None)
    if _is_opening_action(window) and phase:
        result.Label = f"{window.Label} - {phase.Label}"
    elif original and phase:
        label = f"{original.Label} opening change - {phase.Label}"
        if result.Label != label:
            result.Label = label


def _update_solid_row(solid):
    source = solid.ChangeComparison
    role = solid.ChangePreviewShape.removesuffix("Shape")
    if source and source.ChangeWindow:
        label = f"{role} - {source.ChangeWindow.Label}"
        if solid.Label != label:
            solid.Label = label
    if App.GuiUp:
        visible = role != "Retained" and not solid.Shape.isNull()
        if solid.ViewObject.ShowInTree != visible:
            solid.ViewObject.ShowInTree = visible


def _set_solid_visibility(solid, show):
    visible = show and not solid.Shape.isNull()
    if solid.Visibility != visible:
        solid.Visibility = visible


@contextmanager
def _preview_update(doc):
    nested = doc.Name in _updating_previews
    _updating_previews.add(doc.Name)
    try:
        yield
    finally:
        if not nested:
            _updating_previews.remove(doc.Name)


def _phase_visible(result):
    from .lifecycle import _timeline

    phase = result.TargetPhase
    timeline = _timeline(result.Document)
    return bool(phase and phase.Visibility and timeline and timeline.Visibility)


def _set_preview_visibility(result, visible, *, roles=None, restore_bim=False):
    with _preview_update(result.Document):
        if visible:
            for obj in (result.AfterWall, result.ChangeWindow):
                if obj.Visibility:
                    obj.Visibility = False
        if result.Visibility != visible:
            result.Visibility = visible
        for solid in preview_solids(result):
            role = solid.ChangePreviewShape
            _set_solid_visibility(solid, visible and (roles is None or role in roles))
        host = result.AfterWall
        active = sorted((obj for obj in host.InList if getattr(obj, "AfterWall", None) == host
                         and "ChangeWindow" in obj.PropertiesList and obj.Visibility),
                        key=lambda obj: obj.Name) if host else []
        for index, preview in enumerate(active):
            for solid in preview_solids(preview):
                if solid.ChangePreviewShape == "RetainedShape":
                    _set_solid_visibility(solid, index == 0)
        if restore_bim and not active and _has_comparison_inputs(result) and _phase_visible(result):
            result.AfterWall.Visibility = True
            _show_wall_openings(result.AfterWall, True)


def _queue_preview(result, *, from_double_click=False, solid=None):
    from PySide import QtCore

    doc_name, name = result.Document.Name, result.Name
    solid_name = solid.Name if solid else None
    QtCore.QTimer.singleShot(0, lambda: _open_preview(doc_name, name, from_double_click, solid_name))


def _open_preview(doc_name, name, from_double_click, solid_name):
    import FreeCADGui as Gui

    doc = App.listDocuments().get(doc_name)
    result = doc.getObject(name) if doc else None
    if result is None or "ChangeWindow" not in result.PropertiesList or not _has_comparison_inputs(result):
        return
    solid = doc.getObject(solid_name) if solid_name else None
    if solid_name and (not solid or not solid.Visibility):
        return
    if not (from_double_click or solid or result.Visibility):
        return
    try:
        roles = {solid.ChangePreviewShape} if solid is not None else None
        show_phase_change_solids(result.ChangeWindow, roles=roles)
    except (ValueError, RuntimeError, Part.OCCError) as error:
        _set_preview_visibility(result, False)
        App.Console.PrintError(f"Show Phase Changes: {error}\n")
        return
    if doc == App.ActiveDocument:
        Gui.activateView("Gui::View3DInventor", True)


class PhasePreviewObserver:
    def slotChangedObject(self, obj, prop):
        if obj.Document.Restoring or obj.Document.Transacting or obj.Document.Name in _updating_previews:
            return
        if prop == "Label" and getattr(obj, "LifecycleSource", None):
            result = phase_change_result(obj)
            if result:
                _label_change_result(result)
                for solid in preview_solids(result):
                    _update_solid_row(solid)
        if prop != "Visibility":
            return
        if "ChangeWindow" in obj.PropertiesList:
            if obj.Visibility:
                _queue_preview(obj)
            else:
                _set_preview_visibility(obj, False, restore_bim=any(
                    solid.Visibility for solid in preview_solids(obj)))
            return
        if "ChangeComparison" in obj.PropertiesList:
            result = obj.ChangeComparison
            if result and obj.Visibility:
                if obj.Shape.isNull() or (obj.ChangePreviewShape == "RetainedShape" and not result.Visibility):
                    _set_solid_visibility(obj, False)
                elif not result.Visibility:
                    _queue_preview(result, solid=obj)
            return
        if obj.Visibility:
            for result in obj.InList:
                if (result.Visibility and
                        obj in (getattr(result, "ChangeWindow", None), getattr(result, "AfterWall", None))):
                    _set_preview_visibility(result, False, restore_bim=True)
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
                        _set_preview_visibility(result, False)


def install_preview_observer():
    import FreeCADGui as Gui

    from .lifecycle import _refresh_members, install_membership_observer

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
        _refresh_members(doc)
        for result in doc.Objects:
            if "ChangeWindow" in result.PropertiesList:
                _restore_preview_view(result)


def _ensure_solids(result):
    solids = {solid.ChangePreviewShape: solid for solid in preview_solids(result)}
    for prop, color in PREVIEW_COLORS.items():
        if prop not in solids:
            solid = result.Document.addObject("Part::FeaturePython", "PhaseChangeSolid")
            solid.addProperty("App::PropertyLink", "ChangeComparison", "Phase Changes")
            solid.addProperty("App::PropertyString", "ChangePreviewShape", "Phase Changes")
            solid.ChangeComparison = result
            solid.ChangePreviewShape = prop
            solid.setEditorMode("ChangeComparison", 2)
            solid.setEditorMode("ChangePreviewShape", 2)
            solid.Visibility = False
            solids[prop] = solid
        solid = solids[prop]
        if App.GuiUp:
            view = solid.ViewObject
            if view.Proxy is None:
                # Enable the native Part display modes for a scripted feature.
                view.Proxy = 1
            if any(not isclose(actual, target, abs_tol=1e-6)
                   for actual, target in zip(view.ShapeColor, color)):
                view.ShapeColor = color
            if view.Selectable != (prop != "RetainedShape"):
                view.Selectable = prop != "RetainedShape"
        _update_solid_row(solid)
        if type(solid.Proxy) is not PhaseChangeSolid:
            solid.Proxy = PhaseChangeSolid()
            solid.touch()


def hide_phase_previews(doc):
    for result in doc.Objects:
        if "ChangeWindow" in result.PropertiesList:
            _set_preview_visibility(result, False)


def show_phase_change_solids(window, *, roles=None):
    """Show retained, demolished and infill solids for one opening in 3D."""
    from .window_version import _show_window_phase

    doc = window.Document
    doc.openTransaction("Show Phase Changes")
    try:
        with _preview_update(doc):
            result = ensure_phase_change(window)
            doc.recompute()
            if result.ComparisonStatus:
                raise ValueError(result.ComparisonStatus)
            if not result.isValid() or not (result.DemolitionVolume.Value or result.InfillVolume.Value):
                raise ValueError("The selected opening has no valid change geometry.")
            if App.GuiUp:
                from .lifecycle import _timeline

                for group in (_timeline(doc), result.TargetPhase):
                    if not group.Visibility:
                        group.Visibility = True
            if not any(other != result and other.Visibility and not other.AfterWall.Visibility
                       for other in (phase_change_result(member) for member in phase_windows(result.TargetPhase))
                       if other and _has_comparison_inputs(other)):
                _show_window_phase(doc, result.TargetPhase)
            _set_preview_visibility(result, True, roles=roles)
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
        if result.ComparisonStatus:
            raise ValueError(result.ComparisonStatus)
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
