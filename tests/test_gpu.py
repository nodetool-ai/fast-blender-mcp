# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise preference restoration without requiring GPU hardware."""

import importlib.util
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch


class DeviceTests(unittest.TestCase):
    def test_scoped_device(self):
        gpu = SimpleNamespace(type="CUDA", use=False)
        cpu = SimpleNamespace(type="CPU", use=True)
        prefs = SimpleNamespace(
            compute_device_type="NONE",
            get_device_types=lambda ctx: [("CUDA",)],
            get_devices_for_type=lambda kind: [cpu, gpu],
        )
        context = SimpleNamespace(
            preferences=SimpleNamespace(
                addons={"cycles": SimpleNamespace(preferences=prefs)}
            )
        )
        spec = importlib.util.find_spec("fast_blender_mcp.preview_settings")
        settings = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"bpy": SimpleNamespace(context=context)}):
            spec.loader.exec_module(settings)
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            with settings.cycles_device("gpu") as selected:
                self.assertEqual(
                    (selected, prefs.compute_device_type, cpu.use, gpu.use),
                    ("GPU", "CUDA", False, True),
                )
                raise RuntimeError("cancelled")
        self.assertEqual(
            (prefs.compute_device_type, cpu.use, gpu.use), ("NONE", True, False)
        )
        gpu.meets_driver_requirement = False
        with self.assertRaises(settings.RequestError):
            with settings.cycles_device("gpu"):
                self.fail("Unsupported GPU must not be used")


if __name__ == "__main__":
    unittest.main()
