import cadquery as cq
import math

board = cq.Workplane("XY").box(250, 180, 15, centered=False).translate((0, 0, 20))
top = cq.Workplane("XY").box(30, 160, 20, centered=False).translate((0, 0, 35))
bot = cq.Workplane("XY").box(30, 180, 20, centered=False).translate((220, 0, 0))
result = board.union(top).union(bot)
