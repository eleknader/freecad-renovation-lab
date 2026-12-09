"""Export an IFC4.3 snapshot of a wall state and its openings."""

from dataclasses import dataclass
from math import isclose
from types import SimpleNamespace
from uuid import UUID, uuid5

import FreeCAD as App

from .geometry import compare_shapes, model_shape
from .opening import (OPENING_TYPE, _hosted_objects, _placed, _validate_wall, _wall_geometry,
                      evaluate, opening_fillings, output, resolve)


@dataclass(frozen=True)
class _OpeningSnapshot:
    label: str
    identity: str
    cut: object
    status: str
    window: object
    window_id: str
    window_status: str


def export_phase(operation, phase, path):
    if phase not in ("Existing", "Proposed"):
        raise ValueError("Select the Existing or Proposed phase.")
    source = resolve(operation)
    existing = phase == "Existing"
    wall = source.wall if existing else output(operation, "Wall")
    opening = source.opening if existing else output(operation, "Opening")
    window = source.window if existing else output(operation, "Window")
    if not wall or not opening or (not existing and operation.ReplaceWindow and not window):
        raise ValueError("The BIM phase is incomplete. Reapply Modify Opening before exporting.")
    if not existing:
        _, cutter, _, _ = evaluate(source, source.initial_dimensions())
        mismatch, _, _ = compare_shapes(model_shape(wall), source.gross.cut(cutter))
        if max(mismatch.demolition_m3, mismatch.infill_m3) > 1e-8:
            raise ValueError("The original wall changed. Reapply Modify Opening before exporting.")

    window_id = operation.ExistingWindowId if existing else operation.ReplacementId
    aperture = _OpeningSnapshot(opening.Label, operation.OpeningId,
                                opening.Proxy.getSubVolume(opening, host=wall), "EXISTING",
                                window, window_id, "DEMOLISH" if existing else "NEW")
    _write_snapshot(operation, phase, source.frame, wall, [aperture], path)


def export_history_phase(phase, path):
    from .history import history_for

    history = history_for(phase)
    if history is None:
        raise ValueError("Select an opening history phase.")
    opening_status = "EXISTING" if phase.PreviousPhase and phase.PreviousPhase.Opening else "NEW"
    openings = []
    if phase.Opening:
        opening = phase.Opening
        openings.append(_OpeningSnapshot(
            opening.Label, history.OpeningId, opening.Proxy.getSubVolume(opening, host=phase.Wall),
            opening_status, phase.Window, phase.WindowId, "NEW"))
    _write_snapshot(history, phase.Label, phase.Wall.Placement, phase.Wall, openings, path)


def export_window_phase(selected, phase, path):
    """Export the complete host selected through a lifecycle window or wall."""
    from .window_version import _original, _phase_order, version_for_phase, wall_phase_versions

    states = wall_phase_versions(selected)
    if len(states) < 2:
        raise ValueError("Select a wall with lifecycle history or one of its windows.")
    wall = version_for_phase(states, phase)
    if wall is None:
        raise ValueError("This wall is absent from the selected phase.")
    wall.Document.recompute()
    original_wall = states[0]
    order = phase.LifecycleOrder if phase else 0
    removed = {obj.RemovedWindow for obj in wall.Document.Objects
               if getattr(obj, "RemovedWindow", None) and _phase_order(obj) <= order}
    hosted = sorted(_hosted_objects(wall), key=lambda obj: _original(obj).Name)
    windows = [window for window in hosted if window.IfcType == "Window"]
    originals = {window for window in _hosted_objects(original_wall) if window.IfcType == "Window"} - removed
    if len(windows) != len(originals) or {_original(window) for window in windows} != originals:
        raise ValueError("The selected wall state is missing one or more window versions.")
    _validate_wall(wall)
    solid, frame, bounds, gross = _wall_geometry(wall)
    source = SimpleNamespace(wall=wall, frame=frame, bounds=bounds, gross=gross)
    namespace = UUID(wall.Document.Uid)
    ids = _wall_snapshot_ids(original_wall, namespace)
    openings = []
    reconstructed = gross
    for filling in hosted:
        if filling.IfcType not in ("Window", OPENING_TYPE) or filling.Hosts != [wall]:
            raise ValueError("The wall contains an unsupported hosted object for IFC export.")
        aperture = _window_opening(filling, source, phase, namespace)
        openings.append(aperture)
        reconstructed = reconstructed.cut(aperture.cut)
    difference, _, _ = compare_shapes(solid, reconstructed)
    if max(difference.demolition_m3, difference.infill_m3) > 1e-8:
        raise ValueError("The rectangular IFC representation does not match the selected wall state.")
    phase_name = phase.Label if phase else "Original"
    _write_snapshot(ids, phase_name, source.frame, wall, openings, path)


def _window_opening(window, source, phase, namespace):
    from .window_version import _original

    original = _original(window)
    physical = window.CloneOf if getattr(window, "LifecycleRetained", False) else window
    if physical is None:
        raise ValueError(f"{window.Label} has no retained window to export.")
    cutter = window.Proxy.getSubVolume(window, host=source.wall)
    if not cutter or cutter.isNull():
        raise ValueError(f"{window.Label} has no wall cutter to export.")
    cut = source.gross.common(cutter)
    if not cut.Solids:
        raise ValueError(f"{window.Label} has no opening inside its host wall.")
    bounds = _placed(cut, source.frame.inverse()).BoundBox
    if (not isclose(bounds.YLength, source.bounds.YLength, abs_tol=0.001)
            or not isclose(bounds.XLength * bounds.YLength * bounds.ZLength, cut.Volume,
                           rel_tol=1e-8, abs_tol=0.1)):
        raise ValueError(f"{window.Label} requires a rectangular through-opening for IFC export.")
    if window.IfcType == OPENING_TYPE:
        former = getattr(original, "FormerFilling", None)
        identity = (f"IFC snapshot: opening of {former.Name}" if former
                    else f"IFC snapshot: empty opening {original.Name}")
        status = "NEW" if phase and not former and getattr(original, "LifecyclePhase", None) == phase else "EXISTING"
        fillings = opening_fillings(window)
        if len(fillings) > 1:
            raise ValueError(f"{window.Label} has more than one filling.")
        filling = next(iter(fillings), None)
        filling_source = _original(filling) if filling else None
        filling_id = _object_id(filling_source, namespace) if filling_source else ""
        installed = phase and getattr(filling_source, "LifecyclePhase", None) == phase
        return _OpeningSnapshot(original.Label, uuid5(namespace, identity).hex, cut, status,
                                filling, filling_id, "NEW" if installed else "EXISTING")
    new = phase and physical != original and getattr(physical, "LifecyclePhase", None) == phase
    return _OpeningSnapshot(
        f"{original.Label} opening", uuid5(namespace, f"IFC snapshot: opening of {original.Name}").hex,
        cut, "EXISTING", window, _object_id(physical, namespace), "NEW" if new else "EXISTING")


def _object_id(obj, namespace):
    return (getattr(obj, "GlobalId", "") or getattr(obj, "IfcData", {}).get("IfcUID")
            or uuid5(namespace, obj.Name).hex)


def _wall_snapshot_ids(original_wall, namespace):
    return SimpleNamespace(
        ProjectId=uuid5(namespace, "IFC snapshot: project").hex,
        SiteId=uuid5(namespace, "IFC snapshot: site").hex,
        BuildingId=uuid5(namespace, "IFC snapshot: building").hex,
        StoreyId=uuid5(namespace, "IFC snapshot: storey").hex,
        WallId=_object_id(original_wall, namespace),
    )


def _write_snapshot(ids, phase_name, placement, wall, openings, path):
    import ifcopenshell.guid
    from ifcopenshell.api import aggregate, context, feature, geometry, project, pset, root, spatial, unit
    from ifcopenshell.util.pset import get_template
    import numpy as np

    model = project.create_file(version="IFC4X3")
    templates = get_template(model.schema_identifier)

    def entity(class_name, name, identity):
        obj = root.create_entity(model, ifc_class=class_name, name=name)
        obj.GlobalId = ifcopenshell.guid.compress(identity) if len(identity) == 32 else identity
        return obj

    def place(product, placement):
        transform = np.array(placement.toMatrix().A).reshape(4, 4)
        transform[:3, 3] /= 1000
        geometry.edit_object_placement(model, product=product, matrix=transform)

    def extrusion(product, bounds, placement):
        rep = geometry.add_wall_representation(
            model, context=body, length=bounds.XLength / 1000,
            thickness=bounds.YLength / 1000, height=bounds.ZLength / 1000,
        )
        geometry.assign_representation(model, product=product, representation=rep)
        origin = App.Vector(bounds.XMin, bounds.YMin, bounds.ZMin)
        placement = placement.multiply(App.Placement(origin, App.Rotation()))
        place(product, placement)

    def status(product, pset_name, value):
        properties = pset.add_pset(model, product=product, name=pset_name)
        pset.edit_pset(model, pset=properties, pset_template=templates.get_by_name(pset_name),
                       properties={"Status": [value]})
        properties.HasProperties[0].EnumerationReference.Name = "PEnum_ElementStatus"

    project_obj = entity("IfcProject", "Opening renovation", ids.ProjectId)
    project_obj.Phase = phase_name
    site = entity("IfcSite", "Site", ids.SiteId)
    building = entity("IfcBuilding", "Building", ids.BuildingId)
    storey = entity("IfcBuildingStorey", "Storey", ids.StoreyId)
    for parent, child in ((project_obj, site), (site, building), (building, storey)):
        aggregate.assign_object(model, relating_object=parent, products=[child])

    unit.assign_unit(model, units=[unit.add_si_unit(model, unit_type=kind)
                                  for kind in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")])
    body = context.add_context(model, context_type="Model", context_identifier="Body",
                               target_view="MODEL_VIEW", parent=context.add_context(model, context_type="Model"))
    wall_obj = entity("IfcWall", wall.Label, ids.WallId)
    spatial.assign_container(model, relating_structure=storey, products=[wall_obj])
    inverse = placement.inverse()
    gross = _placed(model_shape(wall), inverse).BoundBox
    extrusion(wall_obj, gross, placement)
    status(wall_obj, "Pset_WallCommon", "EXISTING")

    for opening in openings:
        opening_obj = entity("IfcOpeningElement", opening.label, opening.identity)
        opening_obj.PredefinedType = "OPENING"
        extrusion(opening_obj, _placed(opening.cut, inverse).BoundBox, placement)
        feature.add_feature(model, feature=opening_obj, element=wall_obj)
        status(opening_obj, "Pset_OpeningElementCommon", opening.status)

        window = opening.window
        if window is None:
            continue
        window_obj = entity("IfcWindow", window.Label, opening.window_id)
        window_obj.OverallWidth = window.Width.Value / 1000
        window_obj.OverallHeight = window.Height.Value / 1000
        spatial.assign_container(model, relating_structure=storey, products=[window_obj])
        # Each solid of the native frame/glazing becomes a separate closed mesh.
        representations = []
        for solid in window.Shape.Solids:
            vertices, faces = solid.tessellate(0.1)
            representations.append(geometry.add_mesh_representation(
                model, context=body,
                vertices=[[(v.x / 1000, v.y / 1000, v.z / 1000) for v in vertices]],
                faces=[faces],
            ))
        if not representations:
            raise ValueError(f"{window.Label} has no solid geometry to export.")
        rep, *extra = representations
        rep.Items = [item for representation in representations for item in representation.Items]
        for representation in extra:
            model.remove(representation)
        geometry.assign_representation(model, product=window_obj, representation=rep)
        geometry.edit_object_placement(model, product=window_obj)
        feature.add_filling(model, opening=opening_obj, element=window_obj)
        status(window_obj, "Pset_WindowCommon", opening.window_status)
    model.write(str(path))
