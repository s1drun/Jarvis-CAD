import cadquery as cq
result = cq.Workplane("XY").rect(60, 60).workplane(offset=40).rect(30, 30).loft()
