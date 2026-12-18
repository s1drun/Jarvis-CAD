import cadquery as cq
result = cq.Workplane("XY").circle(25).extrude(50).faces(">Z").edges().chamfer(5)
