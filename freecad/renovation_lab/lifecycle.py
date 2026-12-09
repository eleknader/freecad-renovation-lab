"""Project phases and phase membership on native BIM objects."""

import FreeCAD as App


PHASE_LINK_DESCRIPTION = "Select a phase, or clear the link for an original object."
_refreshing_documents = set()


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
    return [obj for obj in phase.Document.Objects if getattr(obj, "LifecyclePhase", None) == phase]


def _member_node(phase):
    return next((obj for obj in phase.Group if "PhaseMembers" in obj.PropertiesList), None)


class PhaseMembersView:
    def attach(self, provider):
        self.Object = provider.Object

    def claimChildren(self):
        return self.Object.PhaseMembers

    def canRemoveChildrenFromRoot(self):
        return True

    def finishRestoring(self):
        from PySide import QtCore

        name = self.Object.Document.Name
        QtCore.QTimer.singleShot(0, lambda: _refresh_open_document(name))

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
    return node


def _refresh_open_document(name):
    doc = App.listDocuments().get(name)
    if doc is not None:
        _refresh_members(doc)


def _switch_to_hidden_phase_link(obj, phase):
    """Maintain the phase link independently of the recompute graph."""
    if obj.getTypeIdOfProperty("LifecyclePhase") != "App::PropertyLinkHidden":
        obj.removeProperty("LifecyclePhase")
        obj.addProperty("App::PropertyLinkHidden", "LifecyclePhase", "Lifecycle", PHASE_LINK_DESCRIPTION)
        obj.LifecyclePhase = phase
        obj.setEditorMode("LifecyclePhase", 1)


def _can_group_host(host, phase):
    # Preserve other group ownership and avoid a cycle through another dependency.
    return not any(parent != phase and parent.hasExtension("App::GroupExtension") and host in parent.Group
                   for parent in host.InList) and not any(
        dependency != phase and phase in dependency.OutListRecursive for dependency in host.OutList
    )


def _refresh_phase_members(phase, members):
    member_set = set(members)
    for obj in members:
        source = getattr(obj, "LifecycleSource", None)
        if source:
            label = f"{source.Label} - {phase.Label}"
            if obj.Label != label:
                obj.Label = label
    windows = {obj: obj.Hosts[0] for obj in members
               if (getattr(obj, "LifecycleSource", None) or getattr(obj, "LifecycleOpening", False))
               and getattr(obj, "IfcType", None) in ("Window", "Opening Element")
               and len(getattr(obj, "Hosts", [])) == 1}
    hosts = [host for host in dict.fromkeys(windows.values()) if host in member_set
             and getattr(host, "LifecycleSource", None) and _can_group_host(host, phase)]
    for host in hosts:
        _switch_to_hidden_phase_link(host, phase)
    removals = [obj for obj in members if getattr(obj, "RemovedWindow", None)
                or getattr(obj, "RemovedOpening", None)]
    for removal in removals:
        _switch_to_hidden_phase_link(removal, phase)
    group = [*phase.Group, *(obj for obj in (*hosts, *removals) if obj not in phase.Group)]
    if phase.Group != group:
        phase.Group = group

    hosted = {window for window, host in windows.items() if host in phase.Group}
    hosted.update(obj for obj in members if getattr(obj, "FillsOpening", None) in windows
                  and windows[obj.FillsOpening] in phase.Group)
    for window in hosted:
        _switch_to_hidden_phase_link(window, phase)
    indirect = [obj for obj in members if obj not in phase.Group and obj not in hosted]
    node = _member_node(phase)
    if node is None and indirect:
        node = _add_member_node(phase)
    if node is not None:
        if not indirect and all(parent == phase for parent in node.InList):
            phase.Document.removeObject(node.Name)
            return
        if node.PhaseMembers != indirect:
            node.PhaseMembers = indirect
        if App.GuiUp and node.ViewObject.ShowInTree != bool(indirect):
            node.ViewObject.ShowInTree = bool(indirect)


def _refresh_members(doc):
    if doc.Restoring or doc.Transacting or doc.Name in _refreshing_documents:
        return
    _refreshing_documents.add(doc.Name)
    try:
        by_phase = {phase: [] for phase in phases(doc)}
        if by_phase:
            for obj in doc.Objects:
                phase = getattr(obj, "LifecyclePhase", None)
                if phase in by_phase:
                    by_phase[phase].append(obj)
        for phase, members in by_phase.items():
            _refresh_phase_members(phase, members)
    finally:
        _refreshing_documents.remove(doc.Name)


class MembershipObserver:
    def slotDeletedObject(self, obj):
        doc = obj.Document
        if doc.Restoring or doc.Transacting or doc.Name in _refreshing_documents:
            return
        if is_phase(obj):
            self._delete_phase(obj)
        elif is_phase(getattr(obj, "LifecyclePhase", None)):
            from .opening import wall_cutter
            from .phase_openings import _is_lifecycle_opening, delete_lifecycle_opening_object

            if (_is_lifecycle_opening(obj) or getattr(obj, "FillsOpening", None)
                    and _is_lifecycle_opening(wall_cutter(obj))):
                _refreshing_documents.add(doc.Name)
                try:
                    delete_lifecycle_opening_object(obj)
                finally:
                    _refreshing_documents.remove(doc.Name)
        else:
            from .element_history import cleanup_element_history

            _refreshing_documents.add(doc.Name)
            try:
                cleanup_element_history(obj)
            finally:
                _refreshing_documents.remove(doc.Name)

    @staticmethod
    def _delete_phase(obj):
        from .element_history import cleanup_element_history
        from .window_version import remove_phase_versions

        doc = obj.Document
        # FreeCAD signals removal before clearing links. Keep the cleanup in the
        # native Delete transaction so the phase and its data undo together.
        _refreshing_documents.add(doc.Name)
        try:
            cleanup_element_history(obj)
            remove_phase_versions(obj)
            node = _member_node(obj)
            if node is not None and all(parent == obj for parent in node.InList):
                doc.removeObject(node.Name)
            for group in obj.Group:
                if getattr(group, "PhaseChangeGroup", False) and not group.Group:
                    doc.removeObject(group.Name)
        finally:
            _refreshing_documents.remove(doc.Name)

    def slotChangedObject(self, obj, prop):
        if prop == "LifecyclePhase":
            _refresh_members(obj.Document)
        elif prop == "Label" and (is_phase(obj) or any(
                getattr(dependent, "LifecycleSource", None) == obj for dependent in obj.InList)):
            _refresh_members(obj.Document)
        elif prop == "Base" and getattr(obj, "IfcType", None) == "Window" and not obj.Base:
            if obj.Document.Restoring or obj.Document.Transacting or not obj.Hosts:
                return
            if getattr(obj, "LifecycleSource", None) or any(
                getattr(result, "PreviousWindow", None) == obj for result in obj.InList
            ):
                # The native wall cutter requires a window sketch. Keep this
                # detachment in the deletion transaction so Undo restores it.
                obj.Hosts = []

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
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    return phase


def assign_phase(doc, objects, phase):
    """Assign selected BIM elements, or clear their phase to mark them as original."""
    from .element_history import manages_element

    if phase is not None and (phase.Document != doc or not is_phase(phase)):
        raise ValueError("Select a phase from this document.")
    if not objects or any(obj.Document != doc or not is_bim_element(obj) for obj in objects):
        raise ValueError("Select native BIM elements in this document.")
    if any(manages_element(obj) or getattr(obj, "LifecycleSource", None) or getattr(obj, "FillsOpening", None)
           or getattr(obj, "LifecycleOpening", False) for obj in objects):
        raise ValueError("A phase version belongs to the phase in which it was created.")
    doc.openTransaction("Assign Lifecycle Phase")
    try:
        _set_membership(doc, objects, phase)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise


def _set_membership(doc, objects, phase):
    already_refreshing = doc.Name in _refreshing_documents
    _refreshing_documents.add(doc.Name)
    try:
        for obj in objects:
            if "LifecyclePhase" not in obj.PropertiesList:
                if phase is None:
                    continue
                generated = (getattr(obj, "LifecycleSource", None) or getattr(obj, "LifecycleOpening", False)
                             or getattr(obj, "RemovedWindow", None) or getattr(obj, "RemovedOpening", None)
                             or getattr(obj, "FillsOpening", None))
                link_type = "App::PropertyLinkHidden" if generated else "App::PropertyLink"
                obj.addProperty(link_type, "LifecyclePhase", "Lifecycle", PHASE_LINK_DESCRIPTION)
            if obj.LifecyclePhase != phase:
                obj.LifecyclePhase = phase
    finally:
        if not already_refreshing:
            _refreshing_documents.remove(doc.Name)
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
