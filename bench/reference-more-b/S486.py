import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(8).cut(cq.Workplane("XY").box(50, 20, 4).translate((0, 0, 6)))
