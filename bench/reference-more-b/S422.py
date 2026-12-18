import cadquery as cq
result = cq.Workplane("XY").circle(30).extrude(5).cut(cq.Workplane("XY").box(31, 3, 5, centered=(False, True, False)))
