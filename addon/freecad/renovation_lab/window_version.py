"""Editable native window and host versions for a lifecycle phase."""

import FreeCAD as App

from .geometry import compare_walls
from .lifecycle import _set_membership, is_phase
from .opening import make_rectangular_wall, resolve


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


def window_for_phase(versions, phase):
    """Resolve the most recent window state in the requested phase."""
    if not versions:
        return None
    if phase is not None and (not is_phase(phase) or phase.Document != versions[0].Document):
        raise ValueError("Select a phase from the window's document.")
    order = phase.LifecycleOrder if phase else 0
    available = [window for window in versions if _phase_order(window) <= order]
    return max(available, key=_phase_order, default=None)


def _phase_order(window):
    phase = getattr(window, "LifecyclePhase", None)
    return phase.LifecycleOrder if is_phase(phase) else 0


def window_version_sources(doc):
    """Find the native original windows with versions in this document."""
    return {_original(window) for window in doc.Objects if getattr(window, "LifecycleSource", None)
            and can_version_window(window) and is_phase(window.LifecyclePhase)}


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
    from .phase_changes import hide_change_solids

    hide_change_solids(doc)
    for original in window_version_sources(doc):
        versions = window_versions(original)
        active = window_for_phase(versions, phase)
        for version in versions:
            if version != active:
                version.Hosts[0].Visibility = False
                version.Visibility = False
        if active is not None:
            active.Hosts[0].Visibility = True
            active.Visibility = True
            active.Base.Visibility = False


def create_window_version(selected, phase):
    """Create or find the editable window representing this element in the phase."""
    from .phase_changes import ensure_phase_change, phase_change_result

    doc = selected.Document
    if doc != App.ActiveDocument or not is_phase(phase) or phase.Document != doc:
        raise ValueError("Select a phase from the active document.")
    if not can_version_window(selected):
        raise ValueError("Select a native BIM window hosted by one wall.")
    original = _original(selected)
    for candidate in window_versions(selected)[1:]:
        if candidate.LifecyclePhase == phase:
            return candidate

    preceding = getattr(selected, "LifecyclePhase", None)
    if is_phase(preceding) and preceding.LifecycleOrder >= phase.LifecycleOrder:
        raise ValueError("Choose a later phase than the selected window's phase.")

    source = resolve(selected)
    base = selected.Base
    if (source.window != selected or not base or not base.isDerivedFrom("Sketcher::SketchObject")
            or base.ExternalGeometry or getattr(base, "MapMode", "Deactivated") != "Deactivated"
            or not {"Width", "Height"} <= {constraint.Name for constraint in base.Constraints}):
        raise ValueError("Select a window with an independent sketch and Width and Height constraints.")

    doc.openTransaction("Create Window Phase Version")
    try:
        wall = make_rectangular_wall(source)
        wall.Label = f"{_original(source.wall).Label} · phase version"
        wall.IfcType = source.wall.IfcType
        window = _copy_window(source, wall)
        for version, parent in ((wall, source.wall), (window, selected)):
            version.addProperty("App::PropertyLink", "LifecycleSource", "Lifecycle",
                                "Original BIM element represented by this phase version")
            version.LifecycleSource = _original(parent)
            version.setEditorMode("LifecycleSource", 1)
        _set_membership(doc, [window, wall], phase)
        for version in (wall, window):
            version.setEditorMode("LifecyclePhase", 1)
        doc.recompute()
        volumes = compare_walls(source.wall, wall)
        if not window.Shape.Solids or max(volumes.demolition_m3, volumes.infill_m3) > 1e-8:
            raise ValueError("The native phase version could not reproduce the source window opening.")
        ensure_phase_change(window)
        for later in window_versions(window)[1:]:
            if _phase_order(later) > phase.LifecycleOrder and phase_change_result(later):
                ensure_phase_change(later)
        doc.recompute()
        if App.GuiUp:
            _show_window_phase(doc, phase)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    return window


def _copy_window(source, host):
    import Arch

    original = source.window
    sketch = original.Document.copyObject(original.Base, False)
    # Keep the evaluated profile and placement independent from the original's inputs.
    for path, _ in sketch.ExpressionEngine:
        sketch.setExpression(path, None)
    sketch.Placement = original.Base.Placement
    window = Arch.makeWindow(sketch, original.Width.Value, original.Height.Value,
                             original.WindowParts, f"{_original(original).Label} · phase version")
    window.IfcType = "Window"
    window.Placement = original.Placement
    for prop in ("Frame", "Offset", "Normal", "AutoNormalReversed", "HoleDepth", "HoleWire",
                 "Material", "Opening"):
        if prop not in original.PropertiesList:
            continue
        setattr(window, prop, getattr(original, prop))
    window.Hosts = [host]
    return window
