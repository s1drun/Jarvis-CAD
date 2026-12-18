import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (12, 0), (0, 60)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
