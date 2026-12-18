import cadquery as cq
result = cq.Workplane("XY").rect(30, 5).twistExtrude(150, 360)
