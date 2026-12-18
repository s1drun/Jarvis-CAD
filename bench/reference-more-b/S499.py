import cadquery as cq
r = cq.Workplane("XY").circle(15).extrude(80)
result = r.cut(cq.Workplane("XY").box(10, 40, 40, centered=(False, True, False)).translate((10, 0, 20)))
