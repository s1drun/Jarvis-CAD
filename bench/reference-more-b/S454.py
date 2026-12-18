import cadquery as cq
result = cq.Workplane("XY").circle(7.5).extrude(30).cut(cq.Workplane("XY").box(20, 3, 10).translate((0, 0, 25)))
