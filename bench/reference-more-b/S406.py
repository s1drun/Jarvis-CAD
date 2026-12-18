import cadquery as cq
result = cq.Workplane("XY").circle(150).extrude(40).faces(">Z").edges().fillet(10)
