import cadquery as cq
result = cq.Workplane("XY").circle(32).circle(29).extrude(8).edges().chamfer(1)
