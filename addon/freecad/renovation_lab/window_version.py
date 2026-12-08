"""Editable native window and host versions for a lifecycle phase."""

from math import isclose, isfinite

import FreeCAD as App

from .geometry import WALL_TYPES, compare_shapes, model_shape
from .lifecycle import _set_membership, is_phase, phase_members, phases
from .opening import _hosted_objects, make_rectangular_wall, resolve


def can_version_window(window):
    return getattr(window, "IfcType", None) == "Window" and len(getattr(window, "Hosts", ())) == 1


def _original(obj):
    return getattr(obj, "LifecycleSource", None) or obj


def window_versions(window):
    """Return the original first, followed by its editable phase versions."""
    if not can_version_window(window):
        return []
    original = _original(window)
    return [original, *(obj for obj in original.InList
                        if getattr(obj, "LifecycleSource", None) == original
                        and can_version_window(obj) and is_phase(obj.LifecyclePhase))]


def version_for_phase(versions, phase):
    """Resolve the most recent state in the requested phase."""
    if not versions:
        return None
    if phase is not None and (not is_phase(phase) or phase.Document != versions[0].Document):
        raise ValueError("Select a phase from the window's document.")
    order = phase.LifecycleOrder if phase else 0
    available = [window for window in versions if _phase_order(window) <= order]
    return max(available, key=_phase_order, default=None)


window_for_phase = version_for_phase


def _phase_order(window):
    phase = getattr(window, "LifecyclePhase", None)
    return phase.LifecycleOrder if is_phase(phase) else 0


def window_version_phases(window):
    """Include the current phase when the selected window can become editable there."""
    if not can_version_window(window):
        return []
    current = getattr(window, "LifecyclePhase", None)
    order = _phase_order(window)
    convertible = window == _original(window) or getattr(window, "LifecycleRetained", False)
    return [phase for phase in phases(window.Document)
            if phase.LifecycleOrder > order or (convertible and phase == current)]


def window_version_sources(doc):
    """Find the native original windows with versions in this document."""
    versions = {_original(window) for window in doc.Objects if getattr(window, "LifecycleSource", None)
                and can_version_window(window) and is_phase(window.LifecyclePhase)}
    # A comparison can retain the original after the last version was deleted.
    versions.update(_original(obj.PreviousWindow) for obj in doc.Objects
                    if "ChangeWindow" in obj.PropertiesList and can_version_window(obj.PreviousWindow))
    return versions


def show_window_phase(doc, phase):
    """Display one state of each versioned window and its corresponding host."""
    from .phase_changes import ensure_phase_change, phase_windows

    doc.openTransaction("Set Active Phase")
    try:
        if phase is not None:
            for window in phase_windows(phase):
                ensure_phase_change(window)
        doc.recompute()
        _show_window_phase(doc, phase)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise


def _show_window_phase(doc, phase):
    from .phase_changes import hide_phase_previews

    hide_phase_previews(doc)
    window_states = set()
    active_windows = set()
    for original in window_version_sources(doc):
        versions = window_versions(original)
        window_states.update(versions)
        active = window_for_phase(versions, phase)
        if active is not None:
            active_windows.add(active)

    active_hosts = {window.Hosts[0] for window in active_windows}
    for host in {window.Hosts[0] for window in window_states}:
        host.Visibility = host in active_hosts
    for window in window_states:
        window.Visibility = window in active_windows
        if window in active_windows and window.Base:
            window.Base.Visibility = False


def remove_phase_versions(phase):
    """Remove the native versions and generated geometry owned by a deleted phase."""
    from .drawing import hide_deleted_phase_elevation
    from .phase_changes import previous_window, preview_solids

    doc = phase.Document
    versions = [obj for obj in phase_members(phase) if "LifecycleSource" in obj.PropertiesList]
    windows = {obj for obj in versions if getattr(obj, "IfcType", None) == "Window"}
    sources = {window.LifecycleSource for window in windows if can_version_window(window.LifecycleSource)}
    comparisons = [obj for obj in doc.Objects if "ChangeWindow" in obj.PropertiesList]
    owned = [obj for obj in comparisons if obj.TargetPhase == phase or obj.ChangeWindow in windows]
    affected = [obj for obj in comparisons if obj not in owned and obj.PreviousWindow in windows]
    preview_hosts = {_original(result.ChangeWindow).Hosts[0] for result in owned
                     if result.Visibility and can_version_window(
                         getattr(result.ChangeWindow, "LifecycleSource", None))}
    sources_to_show = {source for window in windows for source in (window.LifecycleSource,)
                       if can_version_window(source) and (source.Hosts[0] in preview_hosts
                           or window.Visibility or any(host.Visibility for host in window.Hosts))}

    sketches = {window.Base for window in windows
                if window.Base and window.Base.isDerivedFrom("Sketcher::SketchObject")
                and window.Base != getattr(window.LifecycleSource, "Base", None)
                and all(parent in windows for parent in window.Base.InList)}
    for result in owned:
        hide_deleted_phase_elevation(result)
        for solid in preview_solids(result):
            doc.removeObject(solid.Name)
        doc.removeObject(result.Name)
    for obj in (*windows, *(obj for obj in versions if obj not in windows), *sketches):
        doc.removeObject(obj.Name)

    for source in sources:
        _refresh_retained_windows(source)
    for result in affected:
        preceding = previous_window(result.ChangeWindow)
        result.PreviousWindow = preceding
        result.BeforeWall = preceding.Hosts[0] if preceding is not None else None
    for source in sources_to_show:
        earlier = [window for window in window_versions(source) if _phase_order(window) < phase.LifecycleOrder]
        if earlier:
            previous = max(earlier, key=_phase_order)
            previous.Hosts[0].Visibility = True
            previous.Visibility = True


def create_window_version(selected, phase):
    """Create or find the editable window representing this element in the phase."""
    from .phase_changes import ensure_phase_change, phase_change_result

    doc = selected.Document
    if doc != App.ActiveDocument or not is_phase(phase) or phase.Document != doc:
        raise ValueError("Select a phase from the active document.")
    if not can_version_window(selected):
        raise ValueError("Select a native BIM window hosted by one wall.")
    original = _original(selected)
    states = window_versions(original)
    existing = next((state for state in states[1:] if state.LifecyclePhase == phase), None)
    if existing is not None and not getattr(existing, "LifecycleRetained", False):
        return existing
    if phase not in window_version_phases(selected):
        raise ValueError("Choose a later phase than the selected window's phase.")

    previous = _preceding_window(original, phase)
    source_window = (previous.CloneOf or original) if getattr(previous, "LifecycleRetained", False) else previous
    source = resolve(source_window, allow_other_windows=True)
    base = source_window.Base
    if (source.window != source_window or not base or not base.isDerivedFrom("Sketcher::SketchObject")
            or base.ExternalGeometry or getattr(base, "MapMode", "Deactivated") != "Deactivated"
            or not {"Width", "Height"} <= {constraint.Name for constraint in base.Constraints}):
        raise ValueError("Select a window with an independent sketch and Width and Height constraints.")

    doc.openTransaction("Create Window Phase Version")
    try:
        if getattr(original, "LifecyclePhase", None) == phase:
            _set_membership(doc, [original], None)
        original_wall = original.Hosts[0]
        wall = next((state for state in _wall_versions(original_wall)
                     if getattr(state, "LifecyclePhase", None) == phase and state != original_wall), None)
        new_members = []
        if wall is None:
            wall = make_rectangular_wall(source)
            wall.IfcType = original_wall.IfcType
            _link_version(wall, original_wall)
            new_members.append(wall)

        hosted = {_original(window): window for window in _hosted_objects(wall)}
        expected = source.gross
        for item in _hosted_objects(original_wall):
            in_phase = hosted.get(item)
            baseline = _preceding_window(item, phase)
            cutter_source = source_window if item == original else in_phase or baseline
            cut = cutter_source.Proxy.getSubVolume(cutter_source, host=wall)
            if not cut or cut.isNull():
                raise ValueError(f"{cutter_source.Label} has no wall cutter.")
            expected = expected.cut(cut)
            if item == original:
                window = _copy_window(source_window, wall, existing=in_phase)
                version = window
            elif in_phase is None:
                version = _retain_window(baseline, wall)
            else:
                continue
            if in_phase is None:
                _link_version(version, item)
                new_members.append(version)
        _set_membership(doc, new_members, phase)
        for version in new_members:
            version.setEditorMode("LifecyclePhase", 1)
        doc.recompute()
        volumes, _, _ = compare_shapes(expected, model_shape(wall))
        if not window.Shape.Solids or max(volumes.demolition_m3, volumes.infill_m3) > 1e-8:
            raise ValueError("The native phase version could not reproduce the source window opening.")
        ensure_phase_change(window)
        _refresh_retained_windows(original)
        for later in window_versions(window)[1:]:
            if (_phase_order(later) > phase.LifecycleOrder
                    and not getattr(later, "LifecycleRetained", False) and phase_change_result(later)):
                ensure_phase_change(later)
        doc.recompute()
        if App.GuiUp:
            _show_window_phase(doc, phase)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    return window


def _wall_versions(wall):
    original = _original(wall)
    return [original, *(obj for obj in original.InList
                        if getattr(obj, "LifecycleSource", None) == original
                        and getattr(obj, "IfcType", None) in WALL_TYPES and is_phase(obj.LifecyclePhase))]


def wall_phase_versions(selected):
    """Return all states of the selected wall or of the selected window's host."""
    if can_version_window(selected):
        selected = selected.Hosts[0]
    return _wall_versions(selected) if getattr(selected, "IfcType", None) in WALL_TYPES else []


def is_versioned_wall(wall):
    return getattr(wall, "IfcType", None) in WALL_TYPES and len(_wall_versions(wall)) > 1


def _global_translation(obj, offset):
    placement = App.Placement(obj.Placement)
    parent_rotation = obj.getGlobalPlacement().Rotation.multiply(placement.Rotation.inverted())
    placement.move(parent_rotation.inverted().multVec(offset))
    return placement


def _window_centre(window):
    parent = window.getGlobalPlacement().multiply(window.Placement.inverse())
    return parent.multVec(window.Shape.BoundBox.Center)


def move_wall_history(selected, offset):
    """Translate a supported wall, its phase versions and their hosted windows in one Undo step."""
    if not is_versioned_wall(selected):
        raise ValueError("Select an original or versioned BIM wall with lifecycle history.")
    if not all(isfinite(value) for value in (offset.x, offset.y, offset.z)):
        raise ValueError("Enter finite translation distances.")
    if offset.Length == 0:
        return

    doc = selected.Document
    walls = _wall_versions(selected)
    windows = list(dict.fromkeys(window for wall in walls for window in _hosted_objects(wall)))
    if any(not can_version_window(window) for window in windows):
        raise ValueError("Moving a wall history currently supports native windows with one host.")
    if any(wall.Additions or wall.Subtractions for wall in walls):
        raise ValueError("Moving a wall history currently supports walls with hosted windows only.")

    from .phase_changes import _has_comparison_inputs

    comparisons = [result for wall in walls for result in wall.InList
                   if getattr(result, "AfterWall", None) == wall and _has_comparison_inputs(result)]
    doc.recompute()
    if any(not result.isValid() or result.Shape.isNull() for result in comparisons):
        raise ValueError("Restore the wall's opening comparisons before moving it in all phases.")
    bounds = {wall: model_shape(wall).BoundBox for wall in walls}
    centres = {window: _window_centre(window) for window in windows if not window.Shape.isNull()}
    # Native wall placements leave the Draft line's coupled Start/End fields out of Undo.
    editable = [window for window in windows if not getattr(window, "LifecycleRetained", False)]
    manual = [window for window in editable if not window.MoveWithHost]
    for obj in (*walls, *editable):
        if any(path.lstrip(".").startswith("Placement") for path, _ in obj.ExpressionEngine):
            raise ValueError(f"{obj.Label} has an expression-driven placement.")

    doc.openTransaction("Move Wall in All Phases")
    try:
        # Let BIM move its hosted windows while recording the native wall edit.
        for obj in (*walls, *manual):
            obj.Placement = _global_translation(obj, offset)
        doc.recompute()
        for wall, before in bounds.items():
            after = model_shape(wall).BoundBox
            if ((after.Center - before.Center - offset).Length > 0.001
                    or not isclose(after.DiagonalLength, before.DiagonalLength, abs_tol=0.001)):
                raise ValueError(f"{wall.Label} could not be moved by the requested distance.")
        for window, centre in centres.items():
            if window.Shape.isNull() or (_window_centre(window) - centre - offset).Length > 0.001:
                raise ValueError(f"{window.Label} could not follow its host wall.")
        if any(not result.isValid() or result.Shape.isNull() for result in comparisons):
            raise ValueError("The opening comparisons could not be updated after the move.")
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise


def _preceding_window(window, phase):
    original = _original(window)
    earlier = [state for state in window_versions(original)[1:]
               if _phase_order(state) < phase.LifecycleOrder]
    return max(earlier, key=_phase_order, default=original)


def _link_version(version, source):
    version.addProperty("App::PropertyLink", "LifecycleSource", "Lifecycle",
                        "Original BIM element represented by this phase version")
    version.LifecycleSource = source
    version.setEditorMode("LifecycleSource", 1)


def _set_retained_source(retained, source):
    retained.CloneOf = source
    retained.Material = source.Material
    retained.Normal = source.Normal
    retained.setExpression("Placement", f"{source.Name}.Placement")


def _refresh_retained_windows(original):
    source = original
    for version in sorted(window_versions(original)[1:], key=_phase_order):
        if getattr(version, "LifecycleRetained", False):
            if version.CloneOf != source:
                _set_retained_source(version, source)
        else:
            source = version


def _retain_window(peer, host):
    import Arch

    source = peer.CloneOf if getattr(peer, "LifecycleRetained", False) else peer
    retained = Arch.makeWindow()
    retained.IfcType = source.IfcType
    _set_retained_source(retained, source)
    retained.Hosts = [host]
    retained.addProperty("App::PropertyBool", "LifecycleRetained", "Lifecycle",
                         "Uses the preceding window in this wall state")
    retained.LifecycleRetained = True
    retained.setEditorMode("LifecycleRetained", 2)
    for prop in ("CloneOf", "Hosts", "Placement", "Width", "Height", "Normal", "HoleWire", "HoleDepth"):
        retained.setEditorMode(prop, 1)
    return retained


def _copy_window(original, host, *, existing=None):
    import Arch

    sketch = original.Document.copyObject(original.Base, False)
    # Keep the evaluated profile and placement independent from the original's inputs.
    for path, _ in sketch.ExpressionEngine:
        sketch.setExpression(path, None)
    sketch.Placement = original.Base.Placement
    if existing is None:
        window = Arch.makeWindow(sketch, original.Width.Value, original.Height.Value, original.WindowParts)
    else:
        window = existing
        window.setExpression("Placement", None)
        window.CloneOf = None
        window.Base = sketch
        window.WindowParts = original.WindowParts
        window.Width = original.Width
        window.Height = original.Height
        window.LifecycleRetained = False
        for prop in ("CloneOf", "Hosts", "Placement", "Width", "Height", "Normal", "HoleWire", "HoleDepth"):
            window.setEditorMode(prop, 0)
        if App.GuiUp:
            sketch.Visibility = False
    window.IfcType = "Window"
    window.Placement = original.Placement
    for prop in ("Frame", "Offset", "Normal", "AutoNormalReversed", "HoleDepth", "HoleWire",
                 "Material", "Opening"):
        if prop not in original.PropertiesList:
            continue
        setattr(window, prop, getattr(original, prop))
    window.Hosts = [host]
    return window
