import cadquery as cq
pts = [(-20, 0), (20, 0), (20, 5), (2, 5), (2, 45), (20, 45), (20, 50), (-20, 50), (-20, 45), (-2, 45),
       (-2, 5), (-20, 5)]
result = cq.Workplane("XY").polyline(pts).close().extrude(100)
