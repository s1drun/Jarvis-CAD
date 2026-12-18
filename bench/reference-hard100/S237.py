import cadquery as cq
plate = cq.Workplane("XY").box(65, 65, 4)
pts = [(x, y) for x in (-20, 0, 20) for y in (-20, 0, 20)]
result = plate.faces(">Z").workplane().pushPoints(pts).rect(15, 15).cutThruAll()
