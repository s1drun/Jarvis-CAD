import cadquery as cq
result = cq.Workplane("XY").circle(25).rect(20, 20).extrude(30)
