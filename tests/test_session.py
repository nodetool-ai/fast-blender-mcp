# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with python tests/test_session.py from the checkout."""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fast_blender_mcp import server


class Session(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        env = patch.dict(os.environ, BLENDER_OUTPUT=folder.name)
        env.start()
        cls.addClassCleanup(env.stop)
        cls.addClassCleanup(server.close)

    def test_rollback(self):
        server.execute("bpy.context.scene.cursor.location.x=3")
        with self.assertRaisesRegex(RuntimeError, "Scene restored"):
            server.execute("bpy.context.scene.cursor.location.x=8\nraise ValueError()", rollback=True)
        self.assertEqual(server.execute("result=bpy.context.scene.cursor.location.x")["result"], 3)

    def test_timeout(self):
        server.inspect_scene()
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            server.execute("while True: pass", timeout=0.5)
        self.assertTrue(server.inspect_scene()["session_restarted"])

    def test_mesh(self):
        server.execute("""
for index in range(51):
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("Empty",None))
mesh=bpy.data.meshes.new("Cross")
mesh.from_pydata([(-1,-1,0),(1,-1,0),(0,1,0),(0,0,-1),(0,0,1),(0,1,1)],[],[(0,1,2),(3,4,5)])
bpy.context.scene.collection.objects.link(bpy.data.objects.new("Cross",mesh))
""")
        page = server.inspect_scene(geometry=True, intersections=True)
        self.assertEqual(len(page["objects"]), page["count"])
        self.assertEqual(len(server.inspect_scene()["objects"]), 50)
        self.assertEqual(len(server.inspect_scene(geometry=True, limit=2)["objects"]), 2)
        checks = {o["name"]: o["geometry"] for o in page["objects"]}
        self.assertEqual(checks["Cube"]["self_intersections"], 0)
        self.assertEqual(checks["Cross"]["self_intersections"], 1)
        self.assertIsNone(checks["Camera"])

    def test_solids(self):
        reply = server.execute("""
from solids import box, cylinder, revolve, tube
turned=revolve([(0,0),(1,0),(.5,1),(0,1)])
bar=tube([(0,0,0),(0,0,2),(1,1,2)],.2,12)
cut=box(3,3,1).cut(cylinder(.2,4).rotate((30,0,0)))
result=[turned.commit("Turned"), bar.commit("Tube"), cut.join(box(1,1,1), [(1,0,1)]).commit("Joined")]
""")
        for item in reply["result"]:
            self.assertEqual(item["non_manifold_edges"], 0)

    def test_color_export(self):
        import io
        from PIL import Image

        text, image = server.execute("""
bpy.context.scene.camera=None
mat=bpy.data.materials.new("Red")
if bpy.app.version < (5,0,0):
    mat.use_nodes=True
mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value=(1,0,0,1)
cube=bpy.data.objects["Cube"]
cube.data.materials.clear()
cube.data.materials.append(mat)
""", export_glb="test.glb", preview_mode="color", preview_target="Cube", preview_width=96)
        self.assertIn("exported", text)
        self.assertEqual((Path(os.environ["BLENDER_OUTPUT"])/"test.glb").read_bytes()[:4], b"glTF")
        rgb = Image.open(io.BytesIO(image.data)).convert("RGB")
        r,g,b = rgb.getpixel((48,48))
        self.assertGreater(r, 2 * max(g,b))

    def test_result(self):
        reply = server.execute("import numpy as np\nprint('x'*3000)\nresult=[bpy.context.scene.cursor.location,np.float32(2)]")
        self.assertEqual(reply["result"][1], 2)
        self.assertEqual(len(reply["stdout"]), 2000)
        self.assertIn("result_error", server.execute("result=float('nan')"))

    def test_trace(self):
        with self.assertRaisesRegex(RuntimeError, "1 / 0"):
            server.execute("def inner():\n    return 1 / 0\ndef mid(): inner()\ndef outer(): mid()\nouter()")

    def test_exit(self):
        server.execute("marker=42")
        with self.assertRaisesRegex(RuntimeError, "SystemExit"):
            server.execute("import sys\nsys.exit()")
        self.assertEqual(server.execute("result=marker")["result"], 42)


if __name__ == "__main__":
    unittest.main()
