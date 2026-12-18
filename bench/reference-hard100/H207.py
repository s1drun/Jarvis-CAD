import cadquery as cq
result = cq.Workplane("XY").rect(40, 40).twistExtrude(120, 90)
