import cadquery as cq
box = cq.Workplane("XY").box(120, 80, 35, centered=(True, True, False)).faces(">Z").shell(-2.5)
pts = [(x, y) for x in (-47.5, 47.5) for y in (-27.5, 27.5)]
posts = cq.Workplane("XY").workplane(offset=2.5).pushPoints(pts).circle(3).circle(1.25).extrude(8)
result = box.union(posts)
