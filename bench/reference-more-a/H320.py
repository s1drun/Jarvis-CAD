import cadquery as cq
import math

handle = cq.Workplane("YZ").ellipse(10, 6).extrude(150)
blade = cq.Workplane("YZ").workplane(offset=149).rect(20, 4).workplane(offset=101).rect(60, 1.5).loft()
result = handle.union(blade)
