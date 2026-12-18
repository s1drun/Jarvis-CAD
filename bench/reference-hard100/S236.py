import cadquery as cq
result = cq.Workplane("XZ").moveTo(-20, 0).lineTo(20, 0).threePointArc((0, 20), (-20, 0)).close().extrude(-80)
