import cadquery as cq
result = cq.Workplane("XY").circle(40).extrude(4).cut(cq.Workplane("XY").box(20, 100, 4, centered=(False, True, False)).translate((30, 0, 0)))
