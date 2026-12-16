import cadquery as cq
# hull from sections lofted bow to stern; deck at z = 40, keel at z = 0
def section(x, half_beam, depth):
    w = max(half_beam, 0.5)
    return (cq.Workplane("YZ").workplane(offset=x)
            .moveTo(-w, 40).lineTo(w, 40)
            .spline([(0, 40 - depth)], includeCurrent=True).close())
xs = [(0, 40, 36), (100, 40, 40), (200, 34, 38), (270, 18, 30), (300, 0.8, 18)]
wires = [section(x, hb, d).wires().val() for x, hb, d in xs]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, True))
