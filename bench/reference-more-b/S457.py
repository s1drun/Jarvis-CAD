import cadquery as cq
result = cq.Workplane("XY").rect(200, 150).rect(160, 110).extrude(5)
