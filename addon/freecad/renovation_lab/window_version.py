"""Editable native window and host versions for a lifecycle phase."""

import FreeCAD as App

from .geometry import compare_walls
from .lifecycle import _set_membership, is_phase, phase_members, phases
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


def window_version_phases(window):
    """Include the phase of a membership-only window so it can be converted in place."""
    if not can_version_window(window):
        return []
    current = getattr(window, "LifecyclePhase", None)
    order = _phase_order(window)
    convertible = window == _original(window)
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
            if active.Base:
                active.Base.Visibility = False


def remove_phase_versions(phase):
    """Remove the native versions and generated geometry owned by a deleted phase."""
    from .drawing import hide_deleted_phase_elevation
    from .phase_changes import previous_window, preview_solids

    doc = phase.Document
    versions = [obj for obj in phase_members(phase) if "LifecycleSource" in obj.PropertiesList]
    windows = {obj for obj in versions if getattr(obj, "IfcType", None) == "Window"}
    comparisons = [obj for obj in doc.Objects if "ChangeWindow" in obj.PropertiesList]
    owned = [obj for obj in comparisons if obj.TargetPhase == phase or obj.ChangeWindow in windows]
    affected = [obj for obj in comparisons if obj not in owned and obj.PreviousWindow in windows]
    visible = {window for window in windows
               if window.Visibility or any(host.Visibility for host in window.Hosts)}
    visible.update(result.ChangeWindow for result in owned
                   if result.Visibility and result.ChangeWindow in windows)
    sources_to_show = {window.LifecycleSource for window in visible
                       if can_version_window(window.LifecycleSource)}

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
    for candidate in window_versions(selected)[1:]:
        if candidate.LifecyclePhase == phase:
            return candidate

    if phase not in window_version_phases(selected):
        raise ValueError("Choose a later phase than the selected window's phase.")

    source = resolve(selected)
    base = selected.Base
    if (source.window != selected or not base or not base.isDerivedFrom("Sketcher::SketchObject")
            or base.ExternalGeometry or getattr(base, "MapMode", "Deactivated") != "Deactivated"
            or not {"Width", "Height"} <= {constraint.Name for constraint in base.Constraints}):
        raise ValueError("Select a window with an independent sketch and Width and Height constraints.")

    doc.openTransaction("Create Window Phase Version")
    try:
        if getattr(selected, "LifecyclePhase", None) == phase:
            _set_membership(doc, [selected], None)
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
