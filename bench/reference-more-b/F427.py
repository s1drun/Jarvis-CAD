import cadquery as cq
r = cq.Workplane("XY").polyline([(-45, 0), (45, 0), (25, 40), (-25, 40)]).close().extrude(3)
pts = [(x, 34) for x in (-16, -8, 0, 8, 16)] + [(-35, 5), (35, 5)]
r = r.cut(cq.Workplane("XY").pushPoints(pts).circle(1.5).extrude(3))
result = r
