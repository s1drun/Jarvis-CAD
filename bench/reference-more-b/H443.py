import cadquery as cq
R = 250
a = cq.Workplane("XY").center(0, -150).circle(R).extrude(40)
b = cq.Workplane("XY").center(0, 150).circle(R).extrude(40)
leaf = a.intersect(b)
result = leaf.faces(">Z").edges().fillet(5)
