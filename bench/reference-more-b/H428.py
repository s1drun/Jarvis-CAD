import cadquery as cq
low = cq.Workplane("XY").rect(40, 4).extrude(30)
mid = cq.Workplane("XY").workplane(offset=30).rect(40, 4).twistExtrude(60, 90)
high = cq.Workplane("XY").workplane(offset=90).rect(4, 40).extrude(30)
r = low.union(mid).union(high)
r = r.cut(cq.Workplane("XY").cylinder(10, 3, direct=(0, 1, 0)).translate((0, 0, 15)))
r = r.cut(cq.Workplane("XY").cylinder(10, 3, direct=(1, 0, 0)).translate((0, 0, 105)))
result = r
