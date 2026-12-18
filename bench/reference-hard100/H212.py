import cadquery as cq
pts = [(10, 0), (12, 0), (12, 17), (0, 17), (0, 15), (10, 15), (10, 3), (9.5, 2.2), (9.5, 1.4), (10, 0.6)]
result = cq.Workplane("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0))
