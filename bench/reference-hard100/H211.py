import cadquery as cq
pts = [(0, 0), (8, 0), (8, 6), (1.6, 6), (1.6, 26), (0, 26), (-1.2, 22.5), (-1.2, 21), (0, 21)]
result = cq.Workplane("XZ").polyline(pts).close().extrude(-10)
