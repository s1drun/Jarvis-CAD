import cadquery as cq
result = cq.Workplane("XZ").polyline([(5, 0), (30, 0), (15, 40), (5, 40)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
