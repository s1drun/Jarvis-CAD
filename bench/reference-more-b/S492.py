import cadquery as cq
r = cq.Workplane("XY").box(60, 20, 20, centered=(True, True, False))
v = cq.Workplane("YZ").polyline([(-10, 20), (10, 20), (0, 10)]).close().extrude(30, both=True)
result = r.cut(v)
