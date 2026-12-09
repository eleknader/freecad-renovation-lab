"""Read wall-opening and independent BIM element work for a lifecycle phase."""

from dataclasses import dataclass
from math import fsum, isclose

import Part

from .element_history import event_states
from .geometry import WALL_TYPES, compare_shapes, element_shape, model_shape
from .lifecycle import is_phase, phase_members, phases
from .phase_changes import _has_comparison_inputs, _is_opening_action, phase_change_result
from .window_version import version_for_phase, wall_phase_versions


@dataclass(frozen=True)
class OpeningQuantity:
    window: object
    result: object
    demolition_m3: float = 0.0
    infill_m3: float = 0.0
    status: str = ""


@dataclass(frozen=True)
class WallQuantity:
    wall: object
    openings: tuple[OpeningQuantity, ...]
    demolition_m3: float = 0.0
    infill_m3: float = 0.0
    retained_m3: float = 0.0
    status: str = ""


@dataclass(frozen=True)
class ElementQuantity:
    event: object
    before: object
    after: object
    demolition_m3: float = 0.0
    infill_m3: float = 0.0
    retained_m3: float = 0.0
    status: str = ""


@dataclass(frozen=True)
class PhaseSummary:
    walls: tuple[WallQuantity, ...]
    demolition_m3: float
    infill_m3: float
    retained_m3: float
    windows_removed: int = 0
    windows_installed: int = 0
    elements: tuple[ElementQuantity, ...] = ()


def _opening_quantity(window, phase, before, wall):
    result = phase_change_result(window)
    if result is None:
        return OpeningQuantity(window, None, status="Opening comparison is missing.")
    status = getattr(result, "ComparisonStatus", "")
    if not status and (not result.isValid() or not _has_comparison_inputs(result) or result.Shape.isNull()):
        status = "Opening comparison is unavailable."
    if not status and (result.TargetPhase != phase or result.BeforeWall != before or result.AfterWall != wall):
        status = "Opening comparison uses a different wall state."
    if status:
        return OpeningQuantity(window, result, status=status)
    return OpeningQuantity(window, result, result.DemolitionVolume.Value / 1e9, result.InfillVolume.Value / 1e9)


def _wall_quantity(wall, windows, phase, preceding):
    before = version_for_phase(wall_phase_versions(wall), preceding) if wall is not None else None
    openings = tuple(_opening_quantity(window, phase, before, wall) for window in windows)
    if wall is None or before is None:
        return WallQuantity(wall, openings, status="Wall history is unavailable.")
    if not openings or any(row.status for row in openings):
        return WallQuantity(wall, openings, status="One or more opening comparisons are unavailable.")

    demolition = fsum(row.demolition_m3 for row in openings)
    infill = fsum(row.infill_m3 for row in openings)
    retained = openings[0].result.RetainedVolume.Value / 1e9
    try:
        before_m3 = model_shape(before).Volume / 1e9
        after_m3 = model_shape(wall).Volume / 1e9
    except (ValueError, Part.OCCError):
        return WallQuantity(wall, openings, status="Wall geometry is unavailable.")

    # Each opening carries the whole retained wall. Count it once and check
    # that the attributed work accounts for both wall solids.
    balances = [(before_m3, retained + demolition), (after_m3, retained + infill)]
    balances.extend((retained, row.result.RetainedVolume.Value / 1e9) for row in openings[1:])
    if any(not isclose(actual, expected, rel_tol=1e-8, abs_tol=1e-9) for actual, expected in balances):
        return WallQuantity(wall, openings, status="Opening quantities do not reconcile with the wall volumes.")
    return WallQuantity(wall, openings, demolition, infill, retained)


def _element_quantity(event, before, after):
    try:
        old_shape = element_shape(before) if before else None
        new_shape = element_shape(after) if after else None
        if old_shape is not None and new_shape is not None:
            volumes, _, _ = compare_shapes(old_shape, new_shape)
            return ElementQuantity(event, before, after, volumes.demolition_m3, volumes.infill_m3,
                                   volumes.retained_m3)
        if old_shape is not None:
            return ElementQuantity(event, before, after, demolition_m3=old_shape.Volume / 1e9)
        if new_shape is not None:
            return ElementQuantity(event, before, after, infill_m3=new_shape.Volume / 1e9)
        raise ValueError("This work record has no available element state.")
    except (ValueError, RuntimeError, Part.OCCError) as error:
        return ElementQuantity(event, before, after, status=str(error))


def phase_summary(phase):
    """Summarize evaluated building work without modifying the document."""
    if not is_phase(phase):
        raise ValueError("Select a phase under Lifecycle Phases.")
    preceding = max((item for item in phases(phase.Document) if item.LifecycleOrder < phase.LifecycleOrder),
                    key=lambda item: item.LifecycleOrder, default=None)
    members = phase_members(phase)
    by_wall = {obj: [] for obj in members if getattr(obj, "IfcType", None) in WALL_TYPES
               and getattr(obj, "LifecycleSource", None)}
    for window in members:
        if _is_opening_action(window):
            result = phase_change_result(window)
            host = result.AfterWall if result else None
            by_wall.setdefault(host if host in by_wall else None, []).append(window)
            continue
        if (getattr(window, "IfcType", None) != "Window" or getattr(window, "LifecycleRetained", False)
                or not getattr(window, "LifecycleSource", None)):
            continue
        hosts = window.Hosts
        wall = hosts[0] if len(hosts) == 1 and hosts[0] in by_wall else None
        by_wall.setdefault(wall, []).append(window)

    walls = tuple(_wall_quantity(wall, windows, phase, preceding) for wall, windows in by_wall.items() if windows)
    elements = tuple(_element_quantity(*states) for states in event_states(phase))
    rows = (*walls, *elements)
    return PhaseSummary(walls, fsum(row.demolition_m3 for row in rows),
                        fsum(row.infill_m3 for row in rows), fsum(row.retained_m3 for row in rows),
                        sum(bool(getattr(obj, "RemovedWindow", None)) for obj in members),
                        sum(bool(getattr(obj, "FillsOpening", None)) and _is_opening_action(obj) for obj in members),
                        elements)
