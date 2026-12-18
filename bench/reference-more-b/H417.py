import cadquery as cq
secs = [(0, 17.5, 13), (30, 15, 11), (180, 13.5, 9), (300, 12.5, 8)]
wires = [cq.Workplane("XY").workplane(offset=z).ellipse(a, b).wires().val() for z, a, b in secs]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, False))
