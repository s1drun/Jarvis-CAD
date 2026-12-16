import cadquery as cq
result = (cq.Workplane("XY").circle(50).extrude(6).faces(">Z").workplane().hole(20)
          .faces(">Z").workplane().polarArray(35, 0, 360, 6).hole(8))
