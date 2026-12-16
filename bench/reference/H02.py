import cadquery as cq
profile = cq.Workplane("XZ").polyline([(6, 0), (6, 30), (40, 90), (38, 90), (4, 31.2), (4, 0)]).close()
result = profile.revolve(360, (0, 0, 0), (0, 1, 0))
