import cadquery as cq
side = cq.Workplane("XZ").polyline([(30, 0), (170, 0), (200, 25), (0, 25)]).close().extrude(50, both=True)
sec = cq.Workplane("YZ").polyline([(-20, 0), (20, 0), (30, 25), (-30, 25)]).close().extrude(250)
result = side.intersect(sec.translate((-20, 0, 0))).faces(">Z").shell(-2)
