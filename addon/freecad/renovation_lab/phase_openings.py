"""Add empty openings and remove window fillings in native BIM wall phases."""

from math import isfinite

import FreeCAD as App

from .geometry import WALL_TYPES, compare_shapes, model_shape
from .lifecycle import _set_membership, is_phase, phases
from .opening import (OPENING_TYPE, TOLERANCE, _box, _hosted_objects, _placed, _preset,
                      _set_filled_opening, _sketch_placement, _validate_wall, _wall_geometry, opening_fillings)
from .phase_changes import ensure_opening_action
from .window_version import (_original, _phase_order, _show_window_phase, can_version_window,
                             ensure_wall_version, preceding_wall, version_for_phase, wall_phase_versions)


def action_phases(selected, *, removal=False):
    if removal and not can_version_window(selected):
        return []
    wall = selected.Hosts[0] if removal else selected
    if getattr(wall, "IfcType", None) not in WALL_TYPES:
        return []
    versions = wall_phase_versions(wall)
    return [phase for phase in phases(wall.Document)
            if phase.LifecycleOrder >= max(_phase_order(state) for state in versions)]


def _check_action(selected, phase, *, removal=False):
    if (not is_phase(phase) or phase.Document != selected.Document or phase.Document != App.ActiveDocument
            or phase not in action_phases(selected, removal=removal)):
        raise ValueError("Select a phase at or after the latest wall version in the active document.")
    wall = selected.Hosts[0] if removal else selected
    _validate_wall(wall)
    return preceding_wall(wall, phase)


def _new_opening(wall, phase, name, frame, bounds, width, height, x, z):
    opening = _preset("Opening only", width, height, _sketch_placement(frame, x, bounds.YMin, z))
    opening.Label = name
    opening.addProperty("App::PropertyBool", "LifecycleOpening", "Lifecycle")
    opening.LifecycleOpening = True
    opening.setEditorMode("LifecycleOpening", 2)
    opening.Hosts = [wall]
    opening.Visibility = opening.Base.Visibility = False
    _set_membership(wall.Document, [opening], phase)
    opening.setEditorMode("LifecyclePhase", 1)
    return opening


def _finish_action(target, phase, before, wall, expected, *, previous=None):
    doc = wall.Document
    doc.recompute()
    difference, _, _ = compare_shapes(expected, model_shape(wall))
    if max(difference.demolition_m3, difference.infill_m3) > 1e-8:
        raise ValueError("The resulting wall does not match the planned opening work.")
    ensure_opening_action(target, phase, before, wall, previous)
    doc.recompute()
    _show_window_phase(doc, phase)
    doc.commitTransaction()
    return target


def add_opening(wall, phase, *, width, height, left, sill, name="Opening"):
    """Place an empty native through-opening using offsets from the wall's local left and bottom."""
    before = _check_action(wall, phase)
    doc = wall.Document
    doc.openTransaction("Add Opening in Phase")
    try:
        host = ensure_wall_version(wall, phase)
        solid, frame, bounds, _ = _wall_geometry(host)
        if (not all(isfinite(value) for value in (width, height, left, sill))
                or min(width, height) <= TOLERANCE or min(left, sill) < 0
                or left + width > bounds.XLength or sill + height > bounds.ZLength):
            raise ValueError("Enter positive opening dimensions and offsets that fit inside the wall.")
        x, z = bounds.XMin + left, bounds.ZMin + sill
        cut = _placed(_box(bounds, x, z, width, height), frame)
        expected = solid.cut(cut)
        volume = width * height * bounds.YLength
        if abs(solid.Volume - expected.Volume - volume) > max(0.1, volume * 1e-8):
            raise ValueError("The new opening overlaps an existing opening or the wall boundary.")
        opening = _new_opening(host, phase, name.strip() or "Opening", frame, bounds, width, height, x, z)
        return _finish_action(opening, phase, before, host, expected)
    except Exception:
        doc.abortTransaction()
        raise


def _opening_in_wall(opening, wall):
    return next((item for item in _hosted_objects(wall) if _original(item) == _original(opening)), None)


def fitting_phases(opening):
    if (getattr(opening, "IfcType", None) != OPENING_TYPE
            or not getattr(_original(opening), "LifecycleOpening", False) or len(opening.Hosts) != 1):
        return []
    wall, = opening.Hosts
    states = wall_phase_versions(wall)
    available = []
    for phase in action_phases(wall):
        current = _opening_in_wall(opening, version_for_phase(states, phase))
        if current is not None and not opening_fillings(current):
            available.append(phase)
    return available


def fit_window(opening, phase, *, name="Window"):
    """Fit a native window to an existing aperture without making another wall cut."""
    doc = opening.Document
    if doc != App.ActiveDocument or phase not in fitting_phases(opening):
        raise ValueError("Select an empty lifecycle opening and a phase where it can be fitted.")
    wall, = opening.Hosts
    before = _check_action(wall, phase)
    doc.openTransaction("Fit Window in Phase")
    try:
        host = ensure_wall_version(wall, phase)
        current = _opening_in_wall(opening, host)
        solid, frame, bounds, gross = _wall_geometry(host)
        cut = gross.common(current.Proxy.getSubVolume(current, host=host))
        aperture = _placed(cut, frame.inverse()).BoundBox
        volume = aperture.XLength * aperture.ZLength * bounds.YLength
        if (not cut.Solids or min(aperture.XLength, aperture.ZLength) <= 100
                or abs(cut.Volume - volume) > max(0.1, volume * 1e-8)):
            raise ValueError("The fixed window requires a rectangular through-opening larger than 100 × 100 mm.")
        placement = _sketch_placement(frame, aperture.XMin, bounds.Center.y, aperture.ZMin)
        window = _preset("Fixed", aperture.XLength, aperture.ZLength, placement)
        window.Label = name.strip() or "Window"
        _set_filled_opening(window, current)
        _set_membership(doc, [window], phase)
        window.setEditorMode("LifecyclePhase", 1)
        doc.recompute()
        if window.Shape.isNull() or not window.Shape.Solids:
            raise ValueError("The native window could not be built inside the opening.")
        return _finish_action(window, phase, before, host, solid)
    except Exception:
        doc.abortTransaction()
        raise


def remove_window(window, phase, *, keep_opening):
    """Record removal while leaving the source window in its earlier wall state."""
    before = _check_action(window, phase, removal=True)
    original = _original(window)
    preceding = next((item for item in _hosted_objects(before) if _original(item) == original), None)
    if preceding is None:
        raise ValueError("This window is already absent from the preceding wall state.")
    doc = window.Document
    doc.openTransaction("Remove Window in Phase")
    try:
        host = ensure_wall_version(window.Hosts[0], phase)
        current = next((item for item in _hosted_objects(host) if _original(item) == original), None)
        if current is None or not getattr(current, "LifecycleRetained", False):
            raise ValueError("Select a retained window. Undo any edits to this window in the removal phase first.")
        solid, frame, bounds, gross = _wall_geometry(host)
        cut = gross.common(current.Proxy.getSubVolume(current, host=host))
        aperture = _placed(cut, frame.inverse()).BoundBox
        volume = aperture.XLength * aperture.ZLength * bounds.YLength
        if not cut.Solids or abs(cut.Volume - volume) > max(0.1, volume * 1e-8):
            raise ValueError("Select a window with a rectangular through-opening.")
        peers = [item for item in _hosted_objects(host) if item != current]
        expected = solid if keep_opening else solid.fuse(cut)
        if not keep_opening:
            for peer in peers:
                expected = expected.cut(peer.Proxy.getSubVolume(peer, host=host))
        doc.removeObject(current.Name)
        opened = None
        if keep_opening:
            opened = _new_opening(host, phase, f"{original.Label} opening", frame, bounds,
                                  aperture.XLength, aperture.ZLength, aperture.XMin, aperture.ZMin)
            opened.addProperty("App::PropertyLink", "FormerFilling", "Lifecycle")
            opened.FormerFilling = original
            opened.setEditorMode("FormerFilling", 1)
        record = doc.addObject("Part::Feature", "WindowRemoval")
        record.Placement = preceding.getGlobalPlacement()
        record.Label = f"Remove {original.Label}"
        for name, value in (("RemovedWindow", original), ("RetainedOpening", opened)):
            record.addProperty("App::PropertyLink", name, "Lifecycle")
            setattr(record, name, value)
            record.setEditorMode(name, 1)
        record.Visibility = False
        _set_membership(doc, [record], phase)
        record.setEditorMode("LifecyclePhase", 1)
        return _finish_action(record, phase, before, host, expected, previous=preceding)
    except Exception:
        doc.abortTransaction()
        raise
