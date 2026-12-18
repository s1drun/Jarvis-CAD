import cadquery as cq
r = cq.Workplane("XY").polyline([(-75, 0), (75, 0), (75, 150), (0, 200), (-75, 150)]).close().extrude(10)
r = r.cut(cq.Workplane("XY").pushPoints([(0, 140)]).circle(16).extrude(10))
r = r.cut(cq.Workplane("XY").pushPoints([(0, 115)]).circle(4).extrude(10))
result = r
