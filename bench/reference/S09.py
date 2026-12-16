import cadquery as cq
result = cq.Workplane("XY").circle(5).workplane(offset=25).circle(2).loft()
