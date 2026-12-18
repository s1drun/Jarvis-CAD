import cadquery as cq
result = cq.Workplane("XY").rect(30, 30).workplane(offset=150).rect(20, 20).loft()
