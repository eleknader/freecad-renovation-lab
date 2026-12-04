"""Exercise the installed add-on with the workspace BIM model in FreeCADCmd."""

import os
from math import isclose

import FreeCAD as App

from freecad.renovation_lab.geometry import compare_walls


def check_close(actual, expected):
    if not isclose(actual, expected, rel_tol=0, abs_tol=1e-7):
        raise AssertionError(f"Expected {expected:.6f} m³, calculated {actual:.6f} m³")


def main():
    doc = App.openDocument(os.environ["RENOVATION_REFERENCE_MODEL"])
    try:
        if doc.Window.Hosts != [doc.Wall] or doc.Window001.Hosts != [doc.Wall001]:
            raise AssertionError("The reference BIM windows must retain their host walls.")
        initial = compare_walls(doc.Wall, doc.Wall001)
        check_close(initial.existing_m3, 3.078)
        check_close(initial.proposed_m3, 2.862)
        check_close(initial.demolition_m3, 0.216)
        check_close(initial.infill_m3, 0.0)
        check_close(initial.retained_m3, 2.862)

        reversed_phases = compare_walls(doc.Wall001, doc.Wall)
        check_close(reversed_phases.demolition_m3, 0.0)
        check_close(reversed_phases.infill_m3, 0.216)

        doc.Dimensions.ProposedWidth = 1700
        doc.recompute()
        updated = compare_walls(doc.Wall, doc.Wall001)
        check_close(updated.existing_m3, initial.existing_m3)
        check_close(updated.demolition_m3, 0.288)
        check_close(updated.infill_m3, 0.0)

        doc.Dimensions.ProposedWidth = doc.Dimensions.ExistingWidth
        doc.recompute()
        unchanged = compare_walls(doc.Wall, doc.Wall001)
        check_close(unchanged.demolition_m3, 0.0)
        check_close(unchanged.infill_m3, 0.0)

        x_position = "-Dimensions.ProposedWidth / 2 + 300 mm"
        doc.Window001.Base.setExpression("Placement.Base.x", x_position)
        doc.Window001.Subvolume.setExpression("Placement.Base.x", x_position)
        doc.recompute()
        relocated = compare_walls(doc.Wall, doc.Wall001)
        check_close(relocated.existing_m3, relocated.proposed_m3)
        check_close(relocated.demolition_m3, 0.108)
        check_close(relocated.infill_m3, 0.108)
    finally:
        App.closeDocument(doc.Name)

    version = ".".join(App.Version()[:3])
    print(f"FreeCAD {version} · BIM wall comparison")
    print("Widening: 0.216 m³ demolition. Reversed states: 0.216 m³ infill.")
    print("Updated width: 0.288 m³ demolition. Equal openings: zero change.")
    print("Relocated opening: 0.108 m³ demolition and 0.108 m³ infill.")
    print("RENOVATION_CHECK_OK")


if __name__ == "__main__":
    main()
