import cadquery as cq
pts = [(-30, 120), (30, 120), (30, 160), (-30, 160)]
sign = cq.Workplane("XY").polyline(pts).close().extrude(2)
stick = cq.Workplane("XY").polyline([(0, 0), (6, 20), (6, 120.5), (-6, 120.5), (-6, 20)]).close().extrude(2)
result = sign.union(stick)
