import cadquery as cq
result = cq.Workplane("XY").circle(4).extrude(40).edges().chamfer(1)
