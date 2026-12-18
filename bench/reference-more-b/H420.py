import cadquery as cq
pts = [(343.5, -25), (351.5, -25), (351.5, 25), (343.5, 25), (343.5, 23.5), (350, 23.5), (350, -23.5), (343.5, -23.5)]
result = cq.Workplane("XY").polyline(pts).close().revolve(120, (0, 0, 0), (0, 1, 0))
