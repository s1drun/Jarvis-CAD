import cadquery as cq
leaf = cq.Workplane("XY").box(50, 20, 2.5, centered=False)
leaf = leaf.faces(">Z").workplane(origin=(0, 0, 2.5)).pushPoints([(12, 8), (38, 8)]).hole(4)
for x0 in (0, 35):
    k = cq.Workplane("YZ").center(20, 3.5).circle(3.5).extrude(15).translate((x0, 0, 0))
    leaf = leaf.union(k)
pin = cq.Workplane("YZ").center(20, 3.5).circle(1.5).extrude(60).translate((-5, 0, 0))
result = leaf.cut(pin)
