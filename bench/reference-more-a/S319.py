import cadquery as cq
import math

w = cq.Workplane("XY").circle(15).circle(6.5).extrude(5)
result = w.edges(cq.selectors.RadiusNthSelector(1)).chamfer(0.8)
