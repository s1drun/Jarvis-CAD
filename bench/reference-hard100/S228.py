import cadquery as cq
result = (cq.Workplane("XY").moveTo(0, 0).lineTo(50, 0).threePointArc((35.355, 35.355), (0, 50)).close()
          .extrude(10))
