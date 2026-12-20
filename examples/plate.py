"""Pass this script to execute with the optional geometry optimizer enabled."""
from solids import box, cylinder

plate = box(10, 10, 0.5)
plate.cut(cylinder(0.15, 1), [(i % 10 - 4.5, i // 10 - 4.5, 0) for i in range(100)])
result = plate.commit("Plate")
