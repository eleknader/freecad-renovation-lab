"""Install and remove native windows and openings in lifecycle wall phases."""

from math import isfinite

import FreeCAD as App

from .geometry import WALL_TYPES, compare_shapes, model_shape
from .lifecycle import _refreshing_documents, _set_membership, is_phase, phases
from .opening import (OPENING_TYPE, TOLERANCE, _box, _hosted_objects, _placed, _preset,
                      _set_filled_opening, _sketch_placement, _validate_wall, _wall_geometry, opening_fillings,
                      wall_cutter, wall_opening_objects)
from .phase_changes import ensure_opening_action, phase_change_result, remove_comparison
from .window_version import (_original, _phase_order, _show_window_phase,
                             ensure_wall_version, preceding_wall, version_for_phase, wall_phase_versions)


def action_phases(wall):
    from .element_history import manages_element

    if getattr(wall, "IfcType", None) not in WALL_TYPES or manages_element(wall):
        return []
    versions = wall_phase_versions(wall)
    return [phase for phase in phases(wall.Document)
            if phase.LifecycleOrder >= max(_phase_order(state) for state in versions)]


def _check_action(wall, phase):
    if (not is_phase(phase) or phase.Document != wall.Document or phase.Document != App.ActiveDocument
            or phase not in action_phases(wall)):
        raise ValueError("Select a phase at or after the latest wall version in the active document.")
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
    return next((item for item in wall_opening_objects(wall) if _original(item) == _original(opening)), None)


def _is_lifecycle_opening(opening):
    return (getattr(opening, "IfcType", None) == OPENING_TYPE
            and getattr(_original(opening), "LifecycleOpening", False) and len(opening.Hosts) == 1)


def fitting_phases(opening):
    if not _is_lifecycle_opening(opening):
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


def removal_phases(element, *, opening=False):
    if opening:
        if not _is_lifecycle_opening(element):
            return []
    elif getattr(element, "IfcType", None) != "Window":
        return []
    cutter = wall_cutter(element)
    if len(cutter.Hosts) != 1:
        return []
    wall, = cutter.Hosts
    states = wall_phase_versions(wall)
    available = []
    for phase in action_phases(wall):
        current = _opening_in_wall(element, version_for_phase(states, phase))
        if current is None or _opening_in_wall(element, preceding_wall(wall, phase)) is None:
            continue
        if _phase_order(current) == phase.LifecycleOrder:
            claimed = [current, *opening_fillings(current)] if opening else [current]
            if any(not getattr(item, "LifecycleRetained", False) for item in claimed):
                continue
        available.append(phase)
    return available


def _record_removal(phase, previous, removed_window, removed_opening, retained_opening):
    record = phase.Document.addObject("Part::Feature", "OpeningClosure" if removed_opening else "WindowRemoval")
    record.Placement = previous.getGlobalPlacement()
    record.Label = f"Fill {_original(removed_opening).Label}" if removed_opening else f"Remove {_original(previous).Label}"
    for name, value in (("RemovedWindow", removed_window), ("RemovedOpening", removed_opening),
                        ("RetainedOpening", retained_opening)):
        record.addProperty("App::PropertyLink", name, "Lifecycle")
        setattr(record, name, _original(value) if name != "RetainedOpening" and value else value)
        record.setEditorMode(name, 1)
    record.Visibility = False
    _set_membership(phase.Document, [record], phase)
    record.setEditorMode("LifecyclePhase", 1)
    return record


def _remove_in_phase(element, phase, *, opening, keep_opening):
    doc = element.Document
    if doc != App.ActiveDocument or phase not in removal_phases(element, opening=opening):
        raise ValueError("Select a later phase where this opening or window is still present.")
    wall, = wall_cutter(element).Hosts
    before = _check_action(wall, phase)
    preceding = _opening_in_wall(element, before)
    doc.openTransaction("Fill Opening in Phase" if opening else "Remove Window in Phase")
    try:
        host = ensure_wall_version(wall, phase)
        current = _opening_in_wall(element, host)
        cutter = wall_cutter(current)
        standalone = cutter.IfcType == OPENING_TYPE
        removed_opening = _original(cutter) if standalone and not keep_opening else None
        fillings = opening_fillings(cutter) if standalone else []
        if any(not getattr(item, "LifecycleRetained", False) for item in fillings):
            raise ValueError("Remove or undo the window installed in this phase before closing the opening.")
        removed_window = next(iter(fillings), None) if opening else current
        if removed_window is not None:
            removed_window = _original(removed_window)
        solid, frame, bounds, gross = _wall_geometry(host)
        cut = gross.common(cutter.Proxy.getSubVolume(cutter, host=host))
        aperture = _placed(cut, frame.inverse()).BoundBox
        volume = aperture.XLength * aperture.ZLength * bounds.YLength
        if not cut.Solids or abs(cut.Volume - volume) > max(0.1, volume * 1e-8):
            raise ValueError("Select a rectangular through-opening.")
        expected = solid if keep_opening else solid.fuse(cut)
        if not keep_opening:
            for peer in _hosted_objects(host):
                if peer != cutter:
                    expected = expected.cut(peer.Proxy.getSubVolume(peer, host=host))
        discard = fillings if standalone else [current]
        if standalone and not keep_opening:
            discard = [*discard, cutter]
        _refreshing_documents.add(doc.Name)
        try:
            for obj in discard:
                doc.removeObject(obj.Name)
        finally:
            _refreshing_documents.remove(doc.Name)
        opened = cutter if keep_opening and standalone else None
        if keep_opening and not standalone:
            opened = _new_opening(host, phase, f"{removed_window.Label} opening", frame, bounds,
                                  aperture.XLength, aperture.ZLength, aperture.XMin, aperture.ZMin)
            opened.addProperty("App::PropertyLink", "FormerFilling", "Lifecycle")
            opened.FormerFilling = removed_window
            opened.setEditorMode("FormerFilling", 1)
        record = _record_removal(phase, preceding, removed_window, removed_opening, opened)
        return _finish_action(record, phase, before, host, expected, previous=preceding)
    except Exception:
        doc.abortTransaction()
        raise


def remove_window(window, phase, *, keep_opening):
    """Record removal without deleting the window in its earlier wall state."""
    return _remove_in_phase(window, phase, opening=False, keep_opening=keep_opening)


def fill_opening(opening, phase):
    """Close the aperture and remove any retained window from the resulting phase."""
    return _remove_in_phase(opening, phase, opening=True, keep_opening=False)


def delete_lifecycle_opening_object(obj):
    """Keep native Delete consistent when editing an opening or a fitted window."""
    doc = obj.Document
    phase = obj.LifecyclePhase
    opening = obj.IfcType == OPENING_TYPE
    host, = wall_cutter(obj).Hosts
    before = preceding_wall(host, phase)
    previous = _opening_in_wall(obj, before)

    dependents = [obj]
    for source in dependents:
        for item in source.InList:
            if (item not in dependents and is_phase(getattr(item, "LifecyclePhase", None))
                    and any(getattr(item, prop, None) == source for prop in ("LifecycleSource", "CloneOf", "FillsOpening"))):
                dependents.append(item)
    profiles = {item.Base for item in dependents
                if item.Base and all(parent in dependents for parent in item.Base.InList)}
    for result in [item for item in doc.Objects if "ChangeWindow" in item.PropertiesList]:
        target = result.ChangeWindow
        if target in dependents:
            remove_comparison(result)
        elif target and (getattr(target, "RemovedOpening", None) in dependents
                         or getattr(target, "RemovedWindow", None) in dependents
                         or result.PreviousWindow in dependents):
            previous_cutter = wall_cutter(result.PreviousWindow)
            if getattr(target, "RemovedOpening", None) and previous_cutter not in dependents:
                result.PreviousWindow = previous_cutter
            else:
                remove_comparison(result)
                doc.removeObject(target.Name)

    filling = next(iter(opening_fillings(obj)), None) if opening else obj
    removed_window = _original(filling) if filling is not None else None
    for dependent in reversed(dependents[1:]):
        doc.removeObject(dependent.Name)
    for profile in profiles:
        doc.removeObject(profile.Name)

    if previous is not None and getattr(obj, "LifecycleRetained", False):
        record = _record_removal(phase, previous, removed_window, obj if opening else None,
                                 None if opening else obj.FillsOpening)
        ensure_opening_action(record, phase, before, host, previous)
