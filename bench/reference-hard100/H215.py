import cadquery as cq
path = cq.Workplane("XZ").moveTo(0, 0).lineTo(0, -80).tangentArcPoint((40, -80), relative=False)
result = cq.Workplane("XY").circle(4).sweep(path)
