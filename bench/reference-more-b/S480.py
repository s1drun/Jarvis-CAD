import cadquery as cq
result = cq.Workplane("XY").circle(30).extrude(20).union(cq.Workplane("XY").sphere(30).translate((0, 0, 20)).intersect(cq.Workplane("XY").box(70, 70, 40, centered=(True, True, False)).translate((0, 0, 20))))
