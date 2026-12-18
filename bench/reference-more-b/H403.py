import cadquery as cq
levels = [(0, 75, 15), (5, 100, 27), (20, 130, 43), (40, 145, 52), (60, 150, 55)]
wires = [cq.Workplane("XY").workplane(offset=z).ellipse(a, b).wires().val() for z, a, b in levels]
hull = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, False))
result = hull.faces(">Z").shell(-2)
