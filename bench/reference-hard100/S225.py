import cadquery as cq
shaft = cq.Workplane("XY").circle(5).extrude(80)
key = cq.Workplane("XY").box(3, 5, 20, centered=(True, False, False)).translate((0, 5 - 1.8, 60))
result = shaft.cut(key)
