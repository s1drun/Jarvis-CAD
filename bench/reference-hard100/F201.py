import cadquery as cq
# wall plate with two screw holes, a ring around the pipe standing on it
plate = cq.Workplane("XY").box(70, 20, 4, centered=(True, True, False))
plate = plate.faces(">Z").workplane().pushPoints([(-27, 0), (27, 0)]).hole(5)
cz = 4 + 15.25 + 1  # ring centre: bore clears the plate top
ring = cq.Workplane("XZ").center(0, cz).circle(19).extrude(10, both=True)
bore = cq.Workplane("XZ").center(0, cz).circle(15.25).extrude(20, both=True)
result = plate.union(ring).cut(bore)
