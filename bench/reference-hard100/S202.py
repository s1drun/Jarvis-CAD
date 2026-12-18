import cadquery as cq
result = cq.Workplane("XY").add(cq.Solid.makeCone(25, 0, 70))
