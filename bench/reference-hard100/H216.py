import cadquery as cq
path = cq.Workplane("XZ").moveTo(0, 0).lineTo(20, 0).tangentArcPoint((70, 50), relative=False).lineTo(70, 70)
result = cq.Workplane("YZ").circle(12.5).circle(10.5).sweep(path)
