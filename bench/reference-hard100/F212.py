import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (100, 0), (100, 25), (0, 2)]).close().extrude(-30)
