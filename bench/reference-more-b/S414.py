import cadquery as cq
result = cq.Workplane("XZ").polyline([(0, 0), (150, 0), (0, 80)]).close().extrude(50, both=True)
