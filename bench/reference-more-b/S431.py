import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (150, 0), (100, 30), (50, 30)]).close().extrude(50, both=True)
