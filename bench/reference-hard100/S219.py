import cadquery as cq
tile = cq.Workplane("XY").polygon(6, 50).extrude(8)
result = tile.faces(">Z").workplane().hole(30, 3)
