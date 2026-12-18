import cadquery as cq
result = cq.Workplane("XY").polyline([(-30, 0), (30, 0), (15, 40), (-15, 40)]).close().extrude(20)
