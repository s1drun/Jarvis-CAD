import cadquery as cq
result = cq.Workplane("XY").add(cq.Solid.makeTorus(25, 5))
