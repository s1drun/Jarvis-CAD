import cadquery as cq


def capsule(r):
    c = cq.Workplane("XY").workplane(offset=20).circle(r).extrude(60)
    return c.union(cq.Workplane("XY").sphere(r).translate((0, 0, 20))).union(cq.Workplane("XY").sphere(r).translate((0, 0, 80)))


r = capsule(20).union(cq.Workplane("XY").workplane(offset=95).circle(3).extrude(15))
r = r.cut(capsule(18)).cut(cq.Workplane("XY").workplane(offset=90).circle(1.5).extrude(20))
result = r
