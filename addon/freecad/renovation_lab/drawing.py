"""Generate phase elevations from independent BIM sources."""

from pathlib import Path

import FreeCAD as App

from .opening import _placed, mark_output, output

SCALE = 0.02


def phase_change_elevation(result):
    return next((view for view in result.InList if view.Name.startswith("PhaseChangeElevation")
                 and view.isDerivedFrom("TechDraw::DrawViewPart") and view.Source == [result]), None)


def hide_deleted_phase_elevation(result):
    view = phase_change_elevation(result)
    if view is None:
        return
    # A native TechDraw projection can still be computing in the background.
    # Preserve the drawing objects and let FreeCAD clear the deleted source link.
    view.Visibility = False
    view.setExpression("Caption", None)
    for dependent in view.InList:
        if (dependent.Name.startswith("PhaseChangeLegend")
                and dependent.isDerivedFrom("TechDraw::DrawViewAnnotation")):
            dependent.Visibility = False


def add_phase_change_elevation(result, page=None):
    """Place the retained outline and both hatch patterns in one native view."""
    from .phase_changes import change_wall_frame

    doc = result.Document
    if page is None:
        page = doc.addObject("TechDraw::DrawPage", "PhaseChangeSheet")
        page.Label = "Phase changes"
        template = doc.addObject("TechDraw::DrawSVGTemplate", "PhaseChangeTemplate")
        template.Template = str(Path(App.getResourceDir()) / "Mod/TechDraw/Templates"
                                / "Default_Template_A4_Landscape.svg")
        page.Template = template

    frame = change_wall_frame(result)
    bounds = _placed(result.Shape, frame.inverse()).BoundBox
    sheet_width = getattr(page.Template.Width, "Value", page.Template.Width)
    sheet_height = getattr(page.Template.Height, "Value", page.Template.Height)
    view = doc.addObject("TechDraw::DrawViewPart", "PhaseChangeElevation")
    view.Label = "Change elevation"
    page.addView(view)
    view.Source = [result]
    view.Direction = frame.Rotation.multVec(App.Vector(0, -1, 0))
    view.XDirection = frame.Rotation.multVec(App.Vector(1, 0, 0))
    view.X = sheet_width / 2
    view.Y = sheet_height / 2 + 5
    view.ScaleType = "Custom"
    view.Scale = min(SCALE, (sheet_width - 30) / bounds.XLength, (sheet_height - 45) / bounds.ZLength)
    view.setExpression("Caption", f"{result.TargetPhase.Name}.Label")
    if App.GuiUp:
        view.ViewObject.KeepLabel = True

    legend = doc.addObject("TechDraw::DrawViewAnnotation", "PhaseChangeLegend")
    legend.Label = "Change legend"
    legend.Text = ["/  Demolition          \\  Infill"]
    page.addView(legend)
    legend.setExpression("X", f"{view.Name}.X")
    legend.setExpression("Y", f"{view.Name}.Y - {view.Name}.Scale * {bounds.ZLength / 2} mm - 16 mm")
    return view


def hide_reference_comparison(wall):
    """Hide the manually assembled states in the bundled reference model."""
    doc = wall.Document
    elevation = doc.getObject("ExistingElevation")
    if elevation and elevation.Source == [wall] and doc.getObject("Dimensions"):
        for name in ("Existing", "Demolition", "Proposed"):
            group = doc.getObject(name)
            if group:
                group.Visibility = False


def create_history_drawing(phases, frame, title):
    doc = phases[0].Document
    page = doc.addObject("TechDraw::DrawPage", "OpeningHistoryElevations")
    page.Label = title
    template = doc.addObject("TechDraw::DrawSVGTemplate", "OpeningHistoryTemplate")
    template.Template = str(Path(App.getResourceDir()) / "Mod/TechDraw/Templates"
                            / "Default_Template_A4_Landscape.svg")
    page.Template = template
    direction = frame.Rotation.multVec(App.Vector(0, -1, 0))
    right = frame.Rotation.multVec(App.Vector(1, 0, 0))
    positions = (95, 202) if len(phases) == 2 else (55, 148, 241)
    for phase, x in zip(phases, positions):
        view = doc.addObject("TechDraw::DrawViewPart", "OpeningHistoryElevation")
        page.addView(view)
        view.Source = [phase.Wall, phase.Window] if phase.Window else [phase.Wall]
        view.Direction = direction
        view.XDirection = right
        view.X = x
        view.Y = 125
        view.ScaleType = "Custom"
        view.Scale = min(SCALE, 84 / phase.Wall.Length.Value, 100 / phase.Wall.Height.Value)
        view.setExpression("Caption", f"{phase.Name}.Label")
    return page


def update_drawing(source, operation, wall, opening, window, demolition, infill):
    doc = operation.Document
    page = output(operation, "Drawing")
    if page is None:
        page = mark_output(doc.addObject("TechDraw::DrawPage", "OpeningPhaseElevations"),
                           operation, "Drawing")
        page.Label = "Opening phase elevations"
        template = doc.addObject("TechDraw::DrawSVGTemplate", "OpeningElevationTemplate")
        template.Template = str(Path(App.getResourceDir()) / "Mod/TechDraw/Templates"
                                / "Default_Template_A4_Landscape.svg")
        page.Template = template
    rotation = source.frame.Rotation
    direction = rotation.multVec(App.Vector(0, -1, 0))
    right = rotation.multVec(App.Vector(1, 0, 0))
    _view(page, operation, "Existing elevation", [source.wall, source.window], direction, right, 55, 125)
    _view(page, operation, "Proposed elevation", [wall, window], direction, right, 245, 125)
    work = _view(page, operation, "Work elevation", [source.wall], direction, right, 150, 125)
    work.Caption = "Work · demolition in red, infill in blue"

    for label, shape, color in (("Demolition", demolition, (0.8, 0.18, 0.12)),
                                ("Infill", infill, (0.12, 0.35, 0.7))):
        role = label + " volume"
        solid = output(operation, role)
        if shape.isNull() or shape.Volume < 0.1:
            view = output(operation, label)
            if view:
                page.removeView(view)
                doc.removeObject(view.Name)
            if solid:
                doc.removeObject(solid.Name)
            continue
        if solid is None:
            solid = mark_output(doc.addObject("Part::Feature", "Opening" + label), operation, role)
            solid.Label = role
        solid.Shape = shape
        local = _placed(shape, source.frame.inverse()).BoundBox.Center
        centre = source.bounds.Center
        view = _view(page, operation, label, [solid], direction, right,
                     150 + (local.x - centre.x) * SCALE, 125 + (local.z - centre.z) * SCALE,
                     caption=False)
        if App.GuiUp:
            view.ViewObject.FaceColor = color
            view.ViewObject.FaceTransparency = 0
            view.ViewObject.StackOrder = 1
            solid.ViewObject.ShapeColor = color
            solid.Visibility = False

    if App.GuiUp:
        hide_reference_comparison(source.wall)
        for obj in (source.wall, source.window, operation.OriginalOpening, opening,
                    opening.Base, opening.Subvolume):
            if obj:
                obj.Visibility = False
        wall.Visibility = True
        if window:
            window.Base.Visibility = False
            window.Visibility = True


def _view(page, operation, role, sources, direction, right, x, y, caption=True):
    view = output(operation, role)
    if view is None:
        view = mark_output(page.Document.addObject("TechDraw::DrawViewPart", "OpeningElevation"),
                           operation, role)
        page.addView(view)
        view.Label = role
        view.ScaleType = "Custom"
        view.Scale = SCALE
    view.Source = [obj for obj in sources if obj]
    view.Direction = direction
    view.XDirection = right
    view.X = x
    view.Y = y
    if caption:
        view.Caption = role
        if App.GuiUp:
            view.ViewObject.KeepLabel = True
    return view
