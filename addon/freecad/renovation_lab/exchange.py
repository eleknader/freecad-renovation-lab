"""Export one opening modification as an IFC4.3 phase snapshot."""

import FreeCAD as App

from .geometry import compare_shapes, model_shape
from .opening import _placed, evaluate, output, resolve


def export_phase(operation, phase, path):
    import ifcopenshell.guid
    from ifcopenshell.api import aggregate, context, feature, geometry, project, pset, root, spatial, unit
    import numpy as np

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

    model = project.create_file(version="IFC4X3")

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
        enumeration = model.create_entity(
            "IfcPropertyEnumeratedValue", Name="Status",
            EnumerationValues=[model.create_entity("IfcLabel", value)],
        )
        properties.HasProperties = [enumeration]

    project_obj = entity("IfcProject", "Opening renovation", operation.ProjectId)
    site = entity("IfcSite", "Site", operation.SiteId)
    building = entity("IfcBuilding", "Building", operation.BuildingId)
    storey = entity("IfcBuildingStorey", "Storey", operation.StoreyId)
    for parent, child in ((project_obj, site), (site, building), (building, storey)):
        aggregate.assign_object(model, relating_object=parent, products=[child])

    unit.assign_unit(model, units=[unit.add_si_unit(model, unit_type=kind)
                                  for kind in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")])
    body = context.add_context(model, context_type="Model", context_identifier="Body",
                               target_view="MODEL_VIEW", parent=context.add_context(model, context_type="Model"))
    wall_obj = entity("IfcWall", wall.Label, operation.WallId)
    opening_obj = entity("IfcOpeningElement", opening.Label, operation.OpeningId)
    opening_obj.PredefinedType = "OPENING"
    spatial.assign_container(model, relating_structure=storey, products=[wall_obj])
    placement = wall.Placement
    inverse = placement.inverse()
    gross = _placed(model_shape(wall), inverse).BoundBox
    cut = opening.Proxy.getSubVolume(opening, host=wall)
    extrusion(wall_obj, gross, placement)
    extrusion(opening_obj, _placed(cut, inverse).BoundBox, placement)
    feature.add_feature(model, feature=opening_obj, element=wall_obj)
    status(wall_obj, "Pset_WallCommon", "EXISTING")
    status(opening_obj, "Pset_OpeningElementCommon", "EXISTING")

    if window:
        window_obj = entity("IfcWindow", window.Label,
                            operation.ExistingWindowId if existing else operation.ReplacementId)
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
        status(window_obj, "Pset_WindowCommon", "DEMOLISH" if existing else "NEW")
    model.write(str(path))
