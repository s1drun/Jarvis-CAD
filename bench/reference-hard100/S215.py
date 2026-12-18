import cadquery as cq
result = (cq.Workplane("XY").moveTo(40, 0).lineTo(60, 0).threePointArc((42.426, 42.426), (0, 60))
          .lineTo(0, 40).threePointArc((28.284, 28.284), (40, 0)).close().extrude(10))
