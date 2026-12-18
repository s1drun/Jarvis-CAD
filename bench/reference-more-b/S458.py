import cadquery as cq
result = cq.Workplane("XY").circle(30).extrude(5).cut(cq.Workplane("XY").center(15, 0).circle(25).extrude(5))
