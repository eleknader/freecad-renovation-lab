"""Editable native window and host versions for a lifecycle phase."""

from math import isclose, isfinite
from types import SimpleNamespace

import FreeCAD as App

from .geometry import WALL_TYPES, compare_shapes, model_shape
from .lifecycle import _set_membership, is_phase, phase_members, phases
from .opening import (OPENING_TYPE, _hosted_objects, _set_filled_opening, _wall_geometry,
                      make_rectangular_wall, opening_fillings, resolve, wall_cutter, wall_opening_objects)


def can_version_window(window):
    from .element_history import manages_element

    return (getattr(window, "IfcType", None) == "Window" and len(window.Hosts) == 1
            and not manages_element(window.Hosts[0]))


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
    removal = next((obj.LifecyclePhase for obj in _original(window).InList
                    if getattr(obj, "RemovedWindow", None) == _original(window)), None)
    return [phase for phase in phases(window.Document)
            if (phase.LifecycleOrder > order or (convertible and phase == current))
            and (removal is None or phase.LifecycleOrder < removal.LifecycleOrder)]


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
    from .element_history import show_element_phase
    from .phase_changes import hide_phase_previews

    hide_phase_previews(doc)
    origins = {obj.LifecycleSource for obj in doc.Objects
               if getattr(obj, "IfcType", None) in WALL_TYPES and getattr(obj, "LifecycleSource", None)}
    origins.update(window.Hosts[0] for window in window_version_sources(doc))
    for original in origins:
        versions = _wall_versions(original)
        active = version_for_phase(versions, phase)
        for wall in versions:
            wall.Visibility = wall == active
            _show_wall_openings(wall, wall == active)
    show_element_phase(doc, phase)


def _show_wall_openings(wall, visible):
    for opening in _hosted_objects(wall):
        opening.Visibility = visible and opening.IfcType == "Window"
        if opening.Base:
            opening.Base.Visibility = False
        for window in opening_fillings(opening):
            window.Visibility = visible
            if window.Base:
                window.Base.Visibility = False


def remove_phase_versions(phase):
    """Remove the native versions and generated geometry owned by a deleted phase."""
    from .phase_changes import _is_opening_action, _is_removal, previous_window, remove_comparison

    doc = phase.Document
    versions = [obj for obj in phase_members(phase) if "LifecycleSource" in obj.PropertiesList
                or getattr(obj, "LifecycleOpening", False) or getattr(obj, "RemovedWindow", None)
                or getattr(obj, "FillsOpening", None) or getattr(obj, "RemovedOpening", None)]
    opening_sources = {obj for obj in versions if getattr(obj, "LifecycleOpening", False)}
    versions.extend(obj for obj in doc.Objects if getattr(obj, "LifecycleSource", None) in opening_sources
                    and obj not in versions)
    removed_fillings = {window for obj in versions if getattr(obj, "IfcType", None) == OPENING_TYPE
                        for window in opening_fillings(obj)}
    filling_sources = removed_fillings | {obj for obj in versions if getattr(obj, "FillsOpening", None)}
    versions.extend(obj for obj in doc.Objects if obj not in versions and
                    (obj in removed_fillings or getattr(obj, "LifecycleSource", None) in filling_sources))
    windows = {obj for obj in versions if getattr(obj, "IfcType", None) == "Window"}
    sources = {window.LifecycleSource for window in windows
               if can_version_window(getattr(window, "LifecycleSource", None))}
    comparisons = [obj for obj in doc.Objects if "ChangeWindow" in obj.PropertiesList]
    dependent_removals = [obj.ChangeWindow for obj in comparisons if obj.ChangeWindow not in versions
                          and (getattr(obj.ChangeWindow, "RemovedOpening", None) in versions
                               or (getattr(obj.ChangeWindow, "RemovedWindow", None) in windows
                                   and not getattr(obj.ChangeWindow, "RemovedOpening", None)))]
    versions.extend(dict.fromkeys(dependent_removals))
    owned = [obj for obj in comparisons if obj.TargetPhase == phase or obj.ChangeWindow in versions]
    affected = [obj for obj in comparisons if obj not in owned
                and (obj.PreviousWindow in versions or obj.BeforeWall in versions)]
    preview_hosts = {_original(result.ChangeWindow).Hosts[0] for result in owned
                     if result.Visibility and can_version_window(
                         getattr(result.ChangeWindow, "LifecycleSource", None))}
    sources_to_show = {source for window in windows for source in (getattr(window, "LifecycleSource", None),)
                       if can_version_window(source) and (source.Hosts[0] in preview_hosts
                           or window.Visibility or any(host.Visibility for host in window.Hosts))}

    openings = {obj for obj in versions if getattr(obj, "IfcType", None) == OPENING_TYPE}
    profiles = windows | openings
    sketches = {window.Base for window in profiles
                if window.Base and window.Base.isDerivedFrom("Sketcher::SketchObject")
                and window.Base != getattr(getattr(window, "LifecycleSource", None), "Base", None)
                and all(parent in profiles for parent in window.Base.InList)}
    hosts_to_restore = {_original(obj) for obj in versions if getattr(obj, "IfcType", None) in WALL_TYPES
                        and obj.Visibility}
    restores = []
    for result in owned:
        if (_is_removal(result.ChangeWindow) and result.ChangeWindow not in dependent_removals
                and result.PreviousWindow and result.PreviousWindow not in versions and result.AfterWall):
            closed = bool(getattr(result.ChangeWindow, "RemovedOpening", None))
            restores.extend((result.PreviousWindow, closed, later) for later in _wall_versions(result.AfterWall)
                            if _phase_order(later) > phase.LifecycleOrder and later not in versions)
    for result in owned:
        remove_comparison(result)
    for obj in (*windows, *(obj for obj in versions if obj not in windows), *sketches):
        doc.removeObject(obj.Name)

    for source in sources:
        _refresh_retained_windows(source)
    for previous, closed, wall in restores:
        _restore_removed_objects(previous, closed, wall)
    for result in affected:
        if _is_opening_action(result.ChangeWindow) and result.AfterWall and result.TargetPhase:
            before = preceding_wall(result.AfterWall, result.TargetPhase)
            removed = getattr(result.ChangeWindow, "RemovedOpening", None) or getattr(result.ChangeWindow, "RemovedWindow", None)
            result.BeforeWall = before
            result.PreviousWindow = next((window for window in wall_opening_objects(before)
                                          if _original(window) == removed), None)
            continue
        preceding = previous_window(result.ChangeWindow)
        result.PreviousWindow = preceding
        result.BeforeWall = preceding.Hosts[0] if preceding is not None else None
    for source in sources_to_show:
        earlier = [window for window in window_versions(source) if _phase_order(window) < phase.LifecycleOrder]
        if earlier:
            previous = max(earlier, key=_phase_order)
            previous.Hosts[0].Visibility = True
            previous.Visibility = True
    for original in hosts_to_restore:
        previous = preceding_wall(original, phase)
        previous.Visibility = True
        _show_wall_openings(previous, True)


def _restore_removed_objects(previous, closed, wall):
    """Reinstate earlier occupants in surviving descendants of a deleted phase."""
    earlier_aperture = wall_cutter(previous)

    def restore(source, *, opening=None):
        retained = _retain_window(source, wall if opening is None else None)
        if opening is not None:
            _set_filled_opening(retained, opening)
        _link_version(retained, _original(source))
        retained.addProperty("App::PropertyLinkHidden", "LifecyclePhase", "Lifecycle")
        retained.LifecyclePhase = wall.LifecyclePhase
        retained.setEditorMode("LifecyclePhase", 1)
        retained.Visibility = wall.Visibility and retained.IfcType == "Window"
        return retained

    current = next((item for item in _hosted_objects(wall) if _original(item) == _original(earlier_aperture)), None)
    if earlier_aperture.IfcType == "Window":
        if current is None:
            restore(previous)
        return
    if current is None and closed:
        current = restore(earlier_aperture)
    if current is not None and not opening_fillings(current):
        for filling in opening_fillings(earlier_aperture):
            restore(filling, opening=current)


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
        wall = ensure_wall_version(original_wall, phase, editable=source_window)
        phase_window = next((item for item in _hosted_objects(wall) if _original(item) == original), None)
        if phase_window is None:
            raise ValueError("The window is absent from the selected wall phase.")
        version = (_copy_window(source_window, wall, existing=phase_window)
                   if getattr(phase_window, "LifecycleRetained", False) else phase_window)
        doc.recompute()
        expected = source.gross
        for item in _hosted_objects(wall):
            cut = item.Proxy.getSubVolume(item, host=wall)
            if not cut or cut.isNull():
                raise ValueError(f"{item.Label} has no wall cutter.")
            expected = expected.cut(cut)
        volumes, _, _ = compare_shapes(expected, model_shape(wall))
        if not version.Shape.Solids or max(volumes.demolition_m3, volumes.infill_m3) > 1e-8:
            raise ValueError("The native phase version could not reproduce the source window opening.")
        ensure_phase_change(version)
        _refresh_retained_windows(original)
        for later in window_versions(version)[1:]:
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
    return version


def _wall_versions(wall):
    original = _original(wall)
    return [original, *(obj for obj in original.InList
                        if getattr(obj, "LifecycleSource", None) == original
                        and getattr(obj, "IfcType", None) in WALL_TYPES and is_phase(obj.LifecyclePhase))]


def preceding_wall(wall, phase):
    return max((state for state in _wall_versions(wall) if _phase_order(state) < phase.LifecycleOrder),
               key=_phase_order)


def ensure_wall_version(wall, phase, *, editable=None):
    """Prepare the host and its carried openings within the caller's transaction."""
    original = _original(wall)
    current = next((state for state in _wall_versions(original) if _phase_order(state) == phase.LifecycleOrder), None)
    if current is not None:
        return current
    previous = preceding_wall(original, phase)
    solid, frame, bounds, _ = _wall_geometry(previous)
    new = make_rectangular_wall(SimpleNamespace(wall=previous, frame=frame, bounds=bounds))
    new.IfcType = previous.IfcType
    _link_version(new, original)
    members = [new]
    for source in _hosted_objects(previous):
        if source.IfcType not in ("Window", OPENING_TYPE) or source.Hosts != [previous]:
            raise ValueError(f"{source.Label} is not a supported single-host opening.")
        original_object = _original(source)
        if editable is not None and _original(editable) == original_object:
            member = _copy_window(editable, new)
        else:
            member = _retain_window(source, new)
        _link_version(member, original_object)
        members.append(member)
        for filling in opening_fillings(source):
            carried = _retain_window(filling, None)
            _set_filled_opening(carried, member)
            _link_version(carried, _original(filling))
            members.append(carried)
    _set_membership(wall.Document, members, phase)
    for obj in members:
        obj.setEditorMode("LifecyclePhase", 1)
    phase.addObject(new)
    wall.Document.recompute()
    difference, _, _ = compare_shapes(solid, model_shape(new))
    if max(difference.demolition_m3, difference.infill_m3) > 1e-8:
        raise ValueError("The new phase wall does not reproduce the preceding wall state.")
    return new


def wall_phase_versions(selected):
    """Return all states of the selected wall or of the selected window's host."""
    selected = getattr(selected, "FillsOpening", None) or selected
    if (getattr(selected, "IfcType", None) in ("Window", OPENING_TYPE)
            and len(getattr(selected, "Hosts", ())) == 1):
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
    if host is not None:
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
