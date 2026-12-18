import cadquery as cq
pts = [(-35, 0), (35, 0), (35, 6), (10, 6), (10, 12), (33, 12), (35, 15), (33, 18), (-33, 18), (-35, 15), (-33, 12),
       (-10, 12), (-10, 6), (-35, 6)]
r = cq.Workplane("XZ").polyline(pts).close().extrude(9, both=True)
r = r.cut(cq.Workplane("XY").pushPoints([(-20, 0), (20, 0)]).circle(2.5).extrude(6))
result = r
