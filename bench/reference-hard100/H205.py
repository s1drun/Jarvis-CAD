import cadquery as cq


def duct(w, h, d, z0, z1):
    return cq.Workplane("XY").workplane(offset=z0).rect(w, h).workplane(offset=z1 - z0).circle(d / 2).loft()


outer = duct(150, 50, 75, 0, 100)
inner = duct(146, 46, 71, -0.01, 100.01)
result = outer.cut(inner)
