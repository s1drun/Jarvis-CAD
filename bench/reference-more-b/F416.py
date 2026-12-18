import cadquery as cq
blade = (cq.Workplane("XZ").moveTo(0, 0).lineTo(15, 0).threePointArc((25.607, 4.393), (30, 15))
         .lineTo(30, 60).lineTo(0, 60).close().extrude(1.5, both=True))
shaft = cq.Workplane("XY").circle(2).extrude(100)
result = blade.union(shaft)
