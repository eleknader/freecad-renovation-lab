"""Editable native window and host versions for a lifecycle phase."""

import FreeCAD as App

from .geometry import compare_walls
from .lifecycle import _set_membership, is_phase
from .opening import make_rectangular_wall, resolve


def can_version_window(window):
    return getattr(window, "IfcType", None) == "Window" and len(getattr(window, "Hosts", ())) == 1


def _original(obj):
    return getattr(obj, "LifecycleSource", None) or obj


def create_window_version(selected, phase):
    """Create or find the editable window representing this element in the phase."""
    doc = selected.Document
    if doc != App.ActiveDocument or not is_phase(phase) or phase.Document != doc:
        raise ValueError("Select a phase from the active document.")
    if not can_version_window(selected):
        raise ValueError("Select a native BIM window hosted by one wall.")
    original = _original(selected)
    for candidate in original.InList:
        if (getattr(candidate, "LifecycleSource", None) == original
                and getattr(candidate, "LifecyclePhase", None) == phase
                and can_version_window(candidate)):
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
        _set_membership(doc, [wall, window], phase)
        for version, parent in ((wall, source.wall), (window, selected)):
            version.addProperty("App::PropertyLink", "LifecycleSource", "Lifecycle",
                                "Original BIM element represented by this phase version")
            version.LifecycleSource = _original(parent)
            version.setEditorMode("LifecycleSource", 1)
            version.setEditorMode("LifecyclePhase", 1)
        doc.recompute()
        volumes = compare_walls(source.wall, wall)
        if not window.Shape.Solids or max(volumes.demolition_m3, volumes.infill_m3) > 1e-8:
            raise ValueError("The native phase version could not reproduce the source window opening.")
        if App.GuiUp:
            source.wall.Visibility = False
            selected.Visibility = False
            wall.Visibility = True
            window.Visibility = True
            window.Base.Visibility = False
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
