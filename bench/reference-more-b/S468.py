import cadquery as cq
cone = cq.Workplane("XZ").polyline([(0, 0), (15, 0), (0, 35)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
result = cone.cut(cq.Workplane("XY").circle(2.5).extrude(20))
