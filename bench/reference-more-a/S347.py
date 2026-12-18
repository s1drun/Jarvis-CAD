import cadquery as cq
import math

result = cq.Workplane("XY").polyline([(40, 0), (0, 25), (-40, 0), (0, -25)]).close().extrude(5).faces(">Z").workplane().hole(10)
