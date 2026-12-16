import cadquery as cq
base = cq.Workplane("XY").box(20, 12, 3, centered=(True, True, False))
base = base.faces(">Z").workplane().center(-5, 0).hole(3.5)
# loop: a ring around the cable, its bore 6 mm, sitting on the base next to the hole
ring = (cq.Workplane("YZ").center(0, 3 + 3).circle(4.5).circle(3).extrude(6, both=True).translate((5, 0, 0)))
result = base.union(ring)
