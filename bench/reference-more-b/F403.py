import cadquery as cq
pad = cq.Workplane("XY").ellipse(30, 17.5).extrude(5)
cup = cq.Workplane("XY").workplane(offset=5).circle(11).circle(8).extrude(25)
result = pad.union(cup)
