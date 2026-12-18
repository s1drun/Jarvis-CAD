import cadquery as cq
path = cq.Workplane("XZ").moveTo(0, 0).lineTo(5, 0).tangentArcPoint((5, 62), relative=False).lineTo(0, 62)
result = cq.Workplane("YZ").ellipse(6, 4).sweep(path)
