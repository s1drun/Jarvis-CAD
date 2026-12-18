import cadquery as cq
prof = cq.Workplane("YZ").polyline([(0, 0), (15, 0), (15, 3), (3, 3), (3, 25), (0, 25)]).close().extrude(50, both=True)
pockets = cq.Workplane("XY").pushPoints([(-30, 1, 14), (30, 1, 14)]).cylinder(2, 5, direct=(0, 1, 0))
result = prof.cut(pockets)
