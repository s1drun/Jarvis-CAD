import cadquery as cq
result = cq.Workplane("XY").polyline([(0, 0), (40, 0), (20, 34.641)]).close().extrude(100)
