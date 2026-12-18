import cadquery as cq
pts = [(0, -5), (60, -5), (60, -15), (80, 0), (60, 15), (60, 5), (0, 5)]
result = cq.Workplane("XY").polyline(pts).close().extrude(3)
