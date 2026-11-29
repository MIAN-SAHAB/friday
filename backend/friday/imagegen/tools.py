"""Tool group "image": image_generate (FLUX.1-schnell, local)."""

from __future__ import annotations

from typing import Literal

from friday.imagegen.service import ImageService
from friday.tools.registry import ToolRegistry, build_tool

GROUP = "image"


def register_image_tools(registry: ToolRegistry, images: ImageService) -> None:
    async def image_generate(prompt: str,
                             size: Literal["square", "landscape", "portrait"] = "square") -> str:
        """Create a picture from a description, locally on this PC (takes about a minute).

        prompt: a detailed English description of the picture: subject, setting, style,
            lighting, colours (e.g. "a cozy wooden cabin in a snowy pine forest at night, warm
            light in the windows, digital painting")
        size: square (default), landscape (wide) or portrait (tall)
        """
        r = await images.generate(prompt, size)
        return (f"Done in {r.seconds:.0f} s. image_id: {r.name}. The picture is already shown to the "
                "user in the chat; describe it in one short sentence and don't repeat the id.")

    registry.add(build_tool(image_generate, group=GROUP))
