import cadquery as cq
result = cq.Workplane("XY").polygon(6, 40).workplane(offset=30).polygon(6, 0.02).loft()
