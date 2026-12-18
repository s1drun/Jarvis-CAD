import cadquery as cq
import math

t = cq.Workplane("XY").circle(15).circle(12).extrude(40)
result = t.edges(cq.selectors.RadiusNthSelector(0)).chamfer(1.5)
