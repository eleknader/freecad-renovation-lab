"""Project phases and phase membership on native BIM objects."""

import FreeCAD as App


def _timeline(doc):
    return next((obj for obj in doc.Objects if "LifecycleTimeline" in obj.PropertiesList), None)


def is_phase(obj):
    return obj is not None and "LifecycleOrder" in obj.PropertiesList and any(
        "LifecycleTimeline" in parent.PropertiesList and obj in parent.Group for parent in obj.InList
    )


def phases(doc):
    timeline = _timeline(doc)
    return [phase for phase in timeline.Group if is_phase(phase)] if timeline else []


def is_bim_element(obj):
    return obj.isDerivedFrom("Part::Feature") and "IfcType" in obj.PropertiesList


def phase_members(phase):
    return [obj for obj in phase.InList if getattr(obj, "LifecyclePhase", None) == phase]


def _member_node(phase):
    return next((obj for obj in phase.Group if "PhaseMembers" in obj.PropertiesList), None)


class PhaseMembersView:
    def attach(self, provider):
        self.Object = provider.Object

    def claimChildren(self):
        return self.Object.PhaseMembers

    def canRemoveChildrenFromRoot(self):
        return False

    def dumps(self):
        return None

    def loads(self, _state):
        pass


def _add_member_node(phase):
    node = phase.Document.addObject("App::FeaturePython", "LifecycleMembers")
    node.Label = "Members"
    node.addProperty("App::PropertyLinkListHidden", "PhaseMembers", "Lifecycle")
    node.setEditorMode("PhaseMembers", 2)
    node.setPropertyStatus("PhaseMembers", ["NoModify", "NoRecompute"])
    if App.GuiUp:
        node.ViewObject.Proxy = PhaseMembersView()
    phase.addObject(node)


def _refresh_members(doc):
    for phase in phases(doc):
        node = _member_node(phase)
        if node is not None:
            members = phase_members(phase)
            if node.PhaseMembers != members:
                node.PhaseMembers = members


class MembershipObserver:
    def slotChangedObject(self, obj, prop):
        if prop == "LifecyclePhase":
            _refresh_members(obj.Document)

    def slotRecomputedDocument(self, doc):
        _refresh_members(doc)

    def slotUndoDocument(self, doc):
        _refresh_members(doc)

    def slotRedoDocument(self, doc):
        _refresh_members(doc)


def install_membership_observer():
    name = "_renovation_lifecycle_membership_observer"
    previous = getattr(App, name, None)
    if previous is not None:
        App.removeDocumentObserver(previous)
    observer = MembershipObserver()
    App.addDocumentObserver(observer)
    setattr(App, name, observer)


def _phase_name(name):
    name = name.strip()
    if not name:
        raise ValueError("Enter a phase name.")
    return name


def _set_details(phase, name, effective_date, description):
    phase.Label = name
    phase.EffectiveDate = effective_date.strip()
    phase.Description = description.strip()


def create_phase(doc, name, effective_date="", description=""):
    """Append an empty phase without touching the model elements."""
    name = _phase_name(name)
    doc.openTransaction("Create Lifecycle Phase")
    try:
        timeline = _timeline(doc)
        if timeline is None:
            timeline = doc.addObject("App::DocumentObjectGroup", "LifecyclePhases")
            timeline.Label = "Lifecycle Phases"
            timeline.addProperty("App::PropertyBool", "LifecycleTimeline", "Lifecycle")
            timeline.LifecycleTimeline = True
            timeline.setEditorMode("LifecycleTimeline", 2)

        phase = doc.addObject("App::DocumentObjectGroup", "LifecyclePhase")
        phase.addProperty("App::PropertyInteger", "LifecycleOrder", "Lifecycle", "Phase order")
        phase.LifecycleOrder = max((item.LifecycleOrder for item in timeline.Group
                                    if is_phase(item)), default=0) + 1
        phase.setEditorMode("LifecycleOrder", 1)
        phase.addProperty("App::PropertyString", "EffectiveDate", "Lifecycle", "Date or year")
        if "Description" not in phase.PropertiesList:
            phase.addProperty("App::PropertyString", "Description", "Lifecycle")
        _set_details(phase, name, effective_date, description)
        timeline.addObject(phase)
        _add_member_node(phase)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    return phase


def assign_phase(doc, objects, phase):
    """Assign selected BIM elements, or clear their phase to mark them as original."""
    if phase is not None and (phase.Document != doc or not is_phase(phase)):
        raise ValueError("Select a phase from this document.")
    if not objects or any(obj.Document != doc or not is_bim_element(obj) for obj in objects):
        raise ValueError("Select native BIM elements in this document.")
    if any(getattr(obj, "LifecycleSource", None) for obj in objects):
        raise ValueError("A phase version belongs to the phase in which it was created.")
    doc.openTransaction("Assign Lifecycle Phase")
    try:
        _set_membership(doc, objects, phase)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise


def _set_membership(doc, objects, phase):
    if phase is not None:
        # Earlier project files have phase groups without a member view.
        for existing in phases(doc):
            if _member_node(existing) is None:
                _add_member_node(existing)
    for obj in objects:
        if "LifecyclePhase" not in obj.PropertiesList:
            if phase is None:
                continue
            obj.addProperty("App::PropertyLink", "LifecyclePhase", "Lifecycle",
                            "Select a phase, or clear the link for an original object.")
        if obj.LifecyclePhase != phase:
            obj.LifecyclePhase = phase
    _refresh_members(doc)


def edit_phase(phase, name, effective_date="", description=""):
    """Update an existing phase without changing object membership."""
    if not is_phase(phase):
        raise ValueError("Select a phase under Lifecycle Phases.")
    name = _phase_name(name)
    doc = phase.Document
    doc.openTransaction("Edit Lifecycle Phase")
    try:
        _set_details(phase, name, effective_date, description)
        doc.recompute()
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
