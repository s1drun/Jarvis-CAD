import cadquery as cq
result = cq.Workplane("XY").rect(40, 40).rect(34, 34).extrude(100)
