import cadquery as cq


def half_ellipsoid(a, c):
    m = cq.Matrix([[a, 0, 0, 0], [0, a, 0, 0], [0, 0, c, 0]])
    return cq.Solid.makeSphere(1, angleDegrees1=-90, angleDegrees2=0).transformGeometry(m)


bowl = cq.Workplane("XY").add(half_ellipsoid(75, 60)).cut(cq.Workplane("XY").add(half_ellipsoid(72, 57)))
foot = cq.Workplane("XY").circle(30).circle(27).extrude(11).translate((0, 0, -65))
result = bowl.union(foot)
