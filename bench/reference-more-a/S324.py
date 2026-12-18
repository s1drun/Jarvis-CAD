import cadquery as cq
import math

result = cq.Workplane("XY").circle(30).extrude(50).cut(cq.Workplane("XY").workplane(offset=3).circle(27.5).extrude(47))
