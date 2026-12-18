import cadquery as cq
pts = [(0, 0), (60, 0), (60, 20), (40, 20), (40, 40), (20, 40), (20, 60), (0, 60)]
result = cq.Workplane("XZ").polyline(pts).close().extrude(30, both=True)
