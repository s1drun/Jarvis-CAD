import cadquery as cq


def half_egg(a, b, c):
    m = cq.Matrix([[a, 0, 0, 0], [0, b, 0, 0], [0, 0, c, 0]])
    return cq.Workplane("XY").add(cq.Solid.makeSphere(1, angleDegrees1=0, angleDegrees2=90).transformGeometry(m))


result = half_egg(55, 30, 38).cut(half_egg(53, 28, 36))
