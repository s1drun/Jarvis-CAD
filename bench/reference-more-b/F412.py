import cadquery as cq
base = cq.Workplane("XY").box(40, 40, 4, centered=(True, True, False))
pitch = (40 - 1.5) / 8
xs = [-20 + 0.75 + i * pitch for i in range(9)]
fins = cq.Workplane("XY").workplane(offset=4).pushPoints([(x, 0) for x in xs]).rect(1.5, 40).extrude(20)
result = base.union(fins)
