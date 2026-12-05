"""Persist ordered BIM states for an opening lifecycle."""

from dataclasses import replace
from uuid import uuid4

import FreeCAD as App

from .geometry import compare_shapes, model_shape
from .opening import (
    Dimensions, TOLERANCE, _placed, _preset, _property, _sketch_placement, _source_geometry,
    _stable_id, _store_dimensions, evaluate, resolve,
)

PHASE_LABELS = ("Original wall", "Window installed", "Window enlarged")


def is_phase(obj):
    return obj is not None and "OpeningHistoryOrder" in obj.PropertiesList


def history_for(phase):
    if is_phase(phase):
        return next((obj for obj in phase.InList if "HistoryDrawing" in obj.PropertiesList), None)
    return None


def phase_for_target(obj):
    """Find a phase from its group or one of its native BIM elements."""
    if obj is None or is_phase(obj):
        return obj
    return next((phase for phase in obj.InList if is_phase(phase)
                 and obj in (phase.Wall, phase.Opening, phase.Window)), None)


def can_append(phase):
    history = history_for(phase)
    return bool(history and history.Group and history.Group[-1] == phase and phase.Opening)


def phase_source(phase):
    if not can_append(phase):
        raise ValueError("Select the latest opening history phase with an opening.")
    wall, opening, window = phase.Wall, phase.Opening, phase.Window
    if (wall is None or wall.Subtractions != [opening]
            or window and window.FillsOpening != opening):
        raise ValueError("The opening phase no longer has its original wall and opening links.")
    return _source_geometry(wall, opening, opening, window)


def create(selected, enlarged_width, document=None):
    """Derive three snapshots from one BIM window or opening and its host wall."""
    from .drawing import create_history_drawing

    source = resolve(selected)
    doc = document if document is not None else source.wall.Document
    if doc != App.ActiveDocument:
        raise ValueError("Activate the destination document before creating the opening history.")
    if doc.getObject("OpeningPhaseHistory"):
        raise ValueError("This document already has an opening phase history.")

    initial = Dimensions(source.original.XLength, source.original.ZLength, 0,
                         source.original.ZMin - source.bounds.ZMin, True)
    if enlarged_width <= initial.width + TOLERANCE:
        raise ValueError("Enter a width greater than the installed opening width.")
    enlarged = replace(initial, width=enlarged_width)
    cuts = [(dimensions, *evaluate(source, dimensions)[1:]) for dimensions in (initial, enlarged)]
    source_is_local = doc == source.wall.Document

    doc.openTransaction("Create Opening Phase History")
    try:
        history = doc.addObject("App::DocumentObjectGroup", "OpeningPhaseHistory")
        history.Label = "Opening phase history"
        _property(history, "Link", "ReferenceWall", source.wall if source_is_local else None)
        _property(history, "Link", "ReferenceWindow", source.window if source_is_local else None)
        _property(history, "Link", "ReferenceOpening", source.opening if source_is_local else None)
        for name in ("ProjectId", "SiteId", "BuildingId", "StoreyId"):
            _property(history, "String", name, uuid4().hex)
        _property(history, "String", "WallId", _stable_id(source.wall))
        _property(history, "String", "OpeningId",
                  _stable_id(source.opening) if source.opening else uuid4().hex)

        previous = None
        for label, cut in zip(PHASE_LABELS, [None, *cuts]):
            previous = _add_phase(history, source, previous, label, cut)

        page = create_history_drawing(history.Group, source.frame, "Opening history elevations")
        _property(history, "Link", "HistoryDrawing", page)
        show_phase(history.Group[0])
        doc.recompute()
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        doc.recompute()
        raise
    return history


def append_phase(previous, label, dimensions):
    """Apply one opening modification as a new phase following the latest state."""
    from .drawing import create_history_drawing

    doc = previous.Document
    if doc != App.ActiveDocument:
        raise ValueError("Activate the document containing the opening history.")
    name = label.strip()
    if not name:
        raise ValueError("Enter a name for the new phase.")
    source = phase_source(previous)
    history = history_for(previous)
    _, cutter, left, bottom = evaluate(source, dimensions)
    doc.openTransaction("Modify Opening in New Phase")
    try:
        phase = _add_phase(history, source, previous, name, (dimensions, cutter, left, bottom))
        page = create_history_drawing(
            [previous, phase], source.frame, f"Opening history elevations · phase {phase.OpeningHistoryOrder}"
        )
        _property(history, "LinkList", "AdditionalDrawings",
                  [*getattr(history, "AdditionalDrawings", []), page])
        show_phase(phase)
        doc.recompute()
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        doc.recompute()
        raise
    return phase


def _add_phase(history, source, previous, name, cut):
    import Arch

    doc = history.Document
    phase = doc.addObject("App::DocumentObjectGroup", "OpeningHistoryPhase")
    phase.Label = name
    bounds = source.bounds
    origin = App.Vector(bounds.Center.x, bounds.Center.y, bounds.ZMin)
    wall = Arch.makeWall(length=bounds.XLength, width=bounds.YLength,
                         height=bounds.ZLength, align="Center", name="Wall")
    wall.Offset = 0
    wall.Placement = App.Placement(source.frame.multVec(origin), source.frame.Rotation)
    if source.wall.Document == doc:
        wall.Material = source.wall.Material
    opening, window = _add_opening(doc, source, wall, cut) if cut else (None, None)
    doc.recompute()

    actual = model_shape(wall)
    expected = source.gross.cut(cut[1]) if cut else source.gross
    mismatch, _, _ = compare_shapes(expected, actual)
    if max(mismatch.demolition_m3, mismatch.infill_m3) > 1e-8:
        raise ValueError(f"{name} does not match the expected wall geometry.")
    if window and not window.Shape.Solids:
        raise ValueError(f"{name} has no native BIM window geometry.")
    before = model_shape(previous.Wall) if previous else actual
    volumes, _, _ = compare_shapes(before, actual)
    for prop, value in (("WallVolume", volumes.proposed_m3),
                        ("DemolitionVolume", volumes.demolition_m3),
                        ("InfillVolume", volumes.infill_m3)):
        _property(phase, "Volume", prop, value * 1e9)
    if cut:
        _store_dimensions(phase, cut[0])
    _property(phase, "Integer", "OpeningHistoryOrder", previous.OpeningHistoryOrder + 1 if previous else 1)
    _property(phase, "Link", "PreviousPhase", previous)
    _property(phase, "Link", "Wall", wall)
    _property(phase, "Link", "Opening", opening)
    _property(phase, "Link", "Window", window)
    _property(phase, "String", "WindowId", uuid4().hex if window else "")
    phase.Group = [wall, window] if window else [wall]
    history.addObject(phase)
    return phase


def _add_opening(doc, source, wall, cut):
    dimensions, shape, left, bottom = cut
    frame = source.frame
    bounds = source.bounds
    opening = _preset("Opening only", dimensions.width, dimensions.height,
                      _sketch_placement(frame, left, bounds.YMin, bottom))
    opening.Label = "Opening"
    cutter = doc.addObject("Part::Feature", "OpeningHistoryCutter")
    opening.Subvolume = cutter
    wall.Subtractions = [opening]
    window = None
    if dimensions.replace_window:
        window = _preset("Fixed", dimensions.width, dimensions.height,
                         _sketch_placement(frame, left, bounds.Center.y, bottom))
        window.Label = "Window"
        _property(window, "Link", "FillsOpening", opening)
    doc.recompute()
    # The native opening applies its placement when reading Subvolume.
    cutter.Shape = _placed(shape, opening.Placement.inverse())
    return opening, window


def show_phase(phase):
    """Display one phase without changing the saved geometry or drawing sources."""
    from .drawing import hide_reference_comparison

    history = history_for(phase)
    if history is None:
        raise ValueError("Select an opening history phase.")
    if history.ReferenceWall:
        hide_reference_comparison(history.ReferenceWall)
    for obj in (history.ReferenceWall, history.ReferenceWindow, history.ReferenceOpening):
        if obj:
            obj.Visibility = False
    for state in history.Group:
        if not is_phase(state):
            continue
        visible = state == phase
        state.Visibility = visible
        state.Wall.Visibility = visible
        if state.Window:
            state.Window.Visibility = visible
            state.Window.Base.Visibility = False
        if state.Opening:
            for obj in (state.Opening, state.Opening.Base, state.Opening.Subvolume):
                obj.Visibility = False
