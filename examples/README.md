# Examples

[Back to the README](../README.md)

An agent built each scene from the prompt below. We did not edit the prompts or the models. Each run used Claude Code with Claude Opus 5.5, Blender 5.2.1 LTS on macOS, and only the four Fast Blender MCP tools. Results change between runs and models.

The images are fresh 256-sample Cycles renders of the saved scenes. We removed a local folder path from each `.blend` file before publication.

| Scene | Agent time | Tool calls | File |
| --- | ---: | ---: | --- |
| [Machined rotor](#machined-rotor) | 3 min 35 s | 12 | [rotor.blend](scenes/rotor.blend) |
| [Desk lamp](#desk-lamp) | 3 min 30 s | 12 | [desk-lamp.blend](scenes/desk-lamp.blend) |
| [Coffee shop](#coffee-shop) | 4 min 35 s | 10 | [coffee-shop.blend](scenes/coffee-shop.blend) |
| [Sculpture](#sculpture) | 30 s | 2 | [sculpture.blend](scenes/sculpture.blend) |

Agent time includes model inference.

## Machined rotor

> Build a machined rotor with two concentric rings of holes. Give it a brushed metal finish and studio lighting. Check it from four angles, verify that the mesh is watertight, fix what looks wrong, render a preview and save the scene as rotor.blend.

![Brushed steel rotor with a raised hub and two rings of holes](../docs/images/example-rotor.jpg)

The mesh passed the watertight check. The agent then found 32 zero-length edges that this check does not report, and merged them. It also made the brush marks finer and reduced the glare.

## Desk lamp

> Design a minimalist adjustable desk lamp with warm lighting. Check it from several angles, fix what looks wrong, render a preview and save the scene as desk-lamp.blend.

![Dark green desk lamp with brass joints on a wooden desk](../docs/images/example-desk-lamp.jpg)

The joints move. Rotate `Lamp_LowerArm`, `Lamp_UpperArm` or `Lamp_Head` around Y. The agent moved each joint through its range, found that the shade could go through the desk, and tightened the limit.

## Coffee shop

> Create a tiny Japanese coffee shop with a tiled roof and glowing lanterns, as an isometric miniature. Check it from several angles, fix what looks wrong, render a preview and save the scene as coffee-shop.blend.

![Isometric miniature of a Japanese coffee shop at night](../docs/images/example-coffee-shop.jpg)

The agent corrected the lantern color and lettering, moved a lantern that hid the door curtain, and added a door and a window to the blank back wall.

![The lanterns and the back wall before and after the corrections](../docs/images/correction.jpg)

## Sculpture

> Create a matte orange torus sitting on a dark graphite pedestal. Add soft studio lighting, render a preview and save the scene as sculpture.blend.

![Matte orange torus on a dark graphite pedestal](../docs/images/example-sculpture.jpg)

## Scripts

These scripts are for `execute`. They do not need an agent.

- [rotor.py](rotor.py) builds the orange rotor assembly from the cover. Run it in a fresh session.
- [plate.py](plate.py) builds a perforated plate.

To make the cover render, pass `rotor.py` as `code` to `execute`. Then call these tools:

| Tool | Arguments | Result |
| --- | --- | --- |
| `inspect_scene` | `name="Rotor", geometry=True` | 4,496 triangles and zero non-manifold edges |
| `preview` | `width=1600, samples=24` | The cover render before typography |
| `save_blend` | `filename="rotor.blend"` | An editable project with materials, lights and camera |
