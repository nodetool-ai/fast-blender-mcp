# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared validation and scoped Cycles device selection inside Blender."""

from contextlib import contextmanager

import bpy


class RequestError(ValueError):
    """Expected request failure safe to display without a worker traceback."""


@contextmanager
def cycles_device(device):
    if device == "cpu":
        yield "CPU"
        return
    prefs = bpy.context.preferences.addons["cycles"].preferences
    previous = prefs.compute_device_type
    available = {item[0] for item in prefs.get_device_types(bpy.context)}
    for kind in dict.fromkeys((previous, "OPTIX", "METAL", "HIP", "ONEAPI", "CUDA")):
        if kind == "NONE" or kind not in available:
            continue
        devices = prefs.get_devices_for_type(kind)
        enabled = [
            d.type == kind and getattr(d, "meets_driver_requirement", True)
            for d in devices
        ]
        if not any(enabled):
            continue
        saved = [(d, d.use) for d in devices]
        try:
            prefs.compute_device_type = kind
            for d, use in zip(devices, enabled):
                d.use = use
            yield "GPU"
        finally:
            for d, use in saved:
                d.use = use
            prefs.compute_device_type = previous
        return
    raise RequestError("No compatible Cycles GPU found. Use device='cpu'.")
