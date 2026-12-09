"""Chronological addition, change and removal of independent native BIM elements."""

import FreeCAD as App

from .geometry import element_shape
from .lifecycle import _timeline, is_bim_element, is_phase, phases
from .opening import _hosted_objects

ADD = "Add"
CHANGE = "Change"
REMOVE = "Remove"
_ACTIONS = (ADD, CHANGE, REMOVE)
_NATIVE_TYPES = ("Wall", "Structure", "Truss")


def is_element_event(obj):
    return "LifecycleElementAction" in obj.PropertiesList


def _histories(doc):
    histories = {}
    for event in doc.Objects:
        if not is_element_event(event):
            continue
        if event.LifecycleElement is not None and is_phase(event.LifecyclePhase):
            histories.setdefault(event.LifecycleElement, []).append(event)
    for events in histories.values():
        events.sort(key=lambda event: event.LifecyclePhase.LifecycleOrder)
    return histories


def _versions(root, events):
    return [root, *(event.LifecycleRevision for event in events if event.LifecycleRevision)]


def _roots(histories):
    return {element: root for root, events in histories.items() for element in _versions(root, events)}


def manages_element(obj):
    if obj is None:
        return False
    return any(is_element_event(event) for event in obj.InList)


def _current(root, events, order):
    state = None if events and events[0].LifecycleElementAction == ADD else root
    for event in events:
        if event.LifecyclePhase.LifecycleOrder > order:
            break
        state = root if event.LifecycleElementAction == ADD else event.LifecycleRevision
    return state


def _supported(obj):
    return (obj is not None and is_bim_element(obj)
            and getattr(getattr(obj, "Proxy", None), "Type", None) in _NATIVE_TYPES
            and not getattr(obj, "LifecyclePhase", None) and not getattr(obj, "CloneOf", None)
            and not obj.Additions and not obj.Subtractions and not _hosted_objects(obj)
            and not any(is_bim_element(dependent) and obj not in getattr(dependent, "Group", ())
                        for dependent in obj.InList)
            and not any(getattr(dependent, "LifecycleSource", None) == obj for dependent in obj.InList))


def _shape_dependencies(obj):
    return {dep for dep in obj.OutListRecursive if "Shape" in dep.PropertiesList}


def element_action_phases(objects, action):
    """List phases that can accept the selected BIM elements in the given order."""
    if (action not in _ACTIONS or not objects or (len(objects) != 2 and action == CHANGE)
            or len(set(objects)) != len(objects)):
        return []
    doc = objects[0].Document
    if any(obj.Document != doc or not _supported(obj) for obj in objects):
        return []
    histories = _histories(doc)
    states = _roots(histories)
    if action == ADD:
        return phases(doc) if all(obj not in states for obj in objects) else []
    if action == CHANGE:
        old, revised = objects
        if revised in states or old.IfcType != revised.IfcType:
            return []
        if ({old, *_shape_dependencies(old)} & {revised, *_shape_dependencies(revised)}):
            return []
    subjects = objects[:1] if action == CHANGE else objects
    eligible = phases(doc)
    for obj in subjects:
        root = states.get(obj, obj)
        events = histories.get(root, [])
        if events:
            latest = events[-1].LifecyclePhase.LifecycleOrder
            if _current(root, events, latest) != obj:
                return []
            eligible = [phase for phase in eligible if phase.LifecycleOrder > latest]
    return eligible


def record_element_work(objects, phase, action):
    """Record physical work using independently modelled native element states."""
    objects = list(objects)
    if phase not in element_action_phases(objects, action) or phase.Document != App.ActiveDocument:
        raise ValueError("Select independent BIM elements and an eligible phase. For a change, select the current element, then an unused revision of the same IFC type.")
    doc = phase.Document
    states = _roots(_histories(doc))
    doc.openTransaction(f"{action} Elements in Phase")
    try:
        doc.recompute()
        for obj in objects:
            element_shape(obj)
        pairs = [(objects[0], objects[1])] if action == CHANGE else [(obj, None) for obj in objects]
        events = []
        for obj, revision in pairs:
            root = states.get(obj, obj)
            event = doc.addObject("App::FeaturePython", "LifecycleElementWork")
            event.Label = f"{action} {root.Label}"
            for kind, name, value in (
                    ("Enumeration", "LifecycleElementAction", action),
                    ("Link", "LifecycleElement", root),
                    ("Link", "LifecycleRevision", revision),
                    ("LinkHidden", "LifecyclePhase", phase)):
                event.addProperty(f"App::Property{kind}", name, "Lifecycle")
                if kind == "Enumeration":
                    setattr(event, name, list(_ACTIONS))
                setattr(event, name, value)
                event.setEditorMode(name, 1)
            phase.addObject(event)
            events.append(event)
        from .window_version import _show_window_phase

        _show_window_phase(doc, phase)
        doc.recompute()
        doc.commitTransaction()
        return events
    except Exception:
        doc.abortTransaction()
        raise


def event_states(phase):
    """Yield each work record and its model states immediately before and after it."""
    order = phase.LifecycleOrder
    for root, events in _histories(phase.Document).items():
        for event in events:
            if event.LifecyclePhase == phase:
                yield event, _current(root, events, order - 1), _current(root, events, order)


def _display(histories, phase):
    order = phase.LifecycleOrder if phase else 0
    for root, events in histories.items():
        state = _current(root, events, order)
        for element in _versions(root, events):
            element.Visibility = element == state


def show_element_phase(doc, phase):
    histories = _histories(doc)
    if histories:
        timeline = _timeline(doc)
        if "ElementDisplayPhase" not in timeline.PropertiesList:
            timeline.addProperty("App::PropertyLinkHidden", "ElementDisplayPhase", "Lifecycle")
            timeline.setEditorMode("ElementDisplayPhase", 2)
        timeline.ElementDisplayPhase = phase
        _display(histories, phase)


def cleanup_element_history(obj):
    """Remove event links on native deletion, preserving independently modelled solids."""
    doc = obj.Document
    deleting_phase = is_phase(obj)
    if not deleting_phase and not is_element_event(obj) and not manages_element(obj):
        return
    timeline = _timeline(doc)
    if timeline is None:
        return
    phase = getattr(timeline, "ElementDisplayPhase", None)
    if phase == obj:
        phase = max((item for item in phases(doc) if item.LifecycleOrder < obj.LifecycleOrder),
                    key=lambda item: item.LifecycleOrder, default=None)
        timeline.ElementDisplayPhase = phase
    for root, events in _histories(doc).items():
        removed = [event for event in events if root == obj or event == obj
                   or event.LifecyclePhase == obj or event.LifecycleRevision == obj]
        if any(event.LifecycleElementAction == ADD for event in removed):
            removed = events
        if not removed:
            if deleting_phase:
                _display({root: events}, phase)
            continue
        remaining = [event for event in events if event not in removed]
        for event in removed:
            revision = event.LifecycleRevision
            if revision is not None and revision != obj:
                revision.Visibility = False
            if event != obj:
                doc.removeObject(event.Name)
        if root == obj:
            continue
        if remaining:
            _display({root: remaining}, phase)
        else:
            root.Visibility = removed[0].LifecycleElementAction != ADD
