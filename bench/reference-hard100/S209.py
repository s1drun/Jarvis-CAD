import cadquery as cq
result = (cq.Workplane("XY").polyline([(0, 0), (40, 0), (40, 20), (38, 20), (38, 2), (2, 2), (2, 20), (0, 20)])
          .close().extrude(150))
