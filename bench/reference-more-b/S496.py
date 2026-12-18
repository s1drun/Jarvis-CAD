import cadquery as cq
result = cq.Workplane("XY").polyline([(0, 0), (80, 0), (80, 25), (25, 25), (25, 50), (0, 50)]).close().extrude(6)
