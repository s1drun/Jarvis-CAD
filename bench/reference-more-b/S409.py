import cadquery as cq
result = cq.Workplane("XY").rect(30, 15).rect(26, 11).extrude(120)
