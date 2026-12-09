"""Read-only volume comparison for evaluated BIM solids."""

from dataclasses import dataclass
from math import isclose, isfinite

WALL_TYPES = ("Wall", "Wall Standard Case")


@dataclass(frozen=True)
class WallVolumes:
    existing_m3: float
    proposed_m3: float
    retained_m3: float
    demolition_m3: float
    infill_m3: float


def compare_walls(existing, proposed):
    """Compare two Arch Walls in model coordinates, in chronological order."""
    if existing is proposed or existing.Document != proposed.Document:
        raise ValueError("Select two different BIM walls in the same document.")

    return compare_shapes(model_shape(existing), model_shape(proposed))[0]


def compare_shapes(before, after):
    """Return quantities and the demolition and addition shapes."""
    demolition_shape = before.cut(after)
    infill_shape = after.cut(before)
    demolition = _volume(demolition_shape)
    infill = _volume(infill_shape)
    retained = _volume(before.common(after))

    before_volume = _volume(before)
    after_volume = _volume(after)
    if not (
        isclose(before_volume, retained + demolition, rel_tol=1e-8, abs_tol=0.1)
        and isclose(after_volume, retained + infill, rel_tol=1e-8, abs_tol=0.1)
    ):
        raise ValueError("The Boolean results do not account for both solid volumes.")

    volumes = WallVolumes(
        existing_m3=before_volume / 1e9,
        proposed_m3=after_volume / 1e9,
        retained_m3=retained / 1e9,
        demolition_m3=demolition / 1e9,
        infill_m3=infill / 1e9,
    )
    return volumes, demolition_shape, infill_shape


def model_shape(wall):
    if getattr(wall, "IfcType", None) not in WALL_TYPES:
        raise ValueError(f"{wall.Label} is not a BIM wall.")
    return element_shape(wall)


def element_shape(element):
    """Read an element's evaluated solid in model coordinates."""
    shape = element.Shape.copy()
    if not shape.Solids or _volume(shape) <= 0:
        raise ValueError(f"{element.Label} has no valid solid geometry.")

    parent_to_model = element.getGlobalPlacement().multiply(element.Placement.inverse())
    shape.Placement = parent_to_model.multiply(shape.Placement)
    return shape


def _volume(shape):
    if shape.isNull():
        return 0.0
    if not shape.isValid() or not isfinite(shape.Volume) or shape.Volume < 0:
        raise ValueError("The wall comparison produced an invalid shape.")
    return shape.Volume
