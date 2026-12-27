from __future__ import annotations

from typing import Dict

# Each picture's prompt starts with one of these. Say only what should be visible: image models
# draw what a prompt names, so "no text" and "poster" both put lettering in the picture.
STYLE_PACKS: Dict[str, str] = {
    "storybook-ink": (
        "Storybook illustration, pen and ink with soft watercolor washes, fine hand-drawn lines, "
        "muted earthy colors, gentle light."
    ),
    "watercolor-dream": (
        "Loose watercolor painting on rough paper, wet washes bleeding into each other, blooms of pigment, "
        "soft edges, luminous transparent colors, very little outline."
    ),
    "gouache": (
        "Gouache painting, opaque matte paint, broad flat brush strokes, simplified shapes defined by color "
        "instead of outlines, warm against cool colors."
    ),
    "oil-painting": (
        "Classical oil painting, thick visible brush strokes, rich layered paint, strong light against deep "
        "shadow, warm amber tones."
    ),
    "art-nouveau": (
        "Art Nouveau illustration, flowing curved outlines, flat ochre, sage and terracotta, gold accents, "
        "swirling ornamental plants."
    ),
    "linocut": (
        "Linocut print in three flat ink colors, bold simplified shapes, white gouge marks, thick uneven "
        "outlines, large areas of solid black."
    ),
    "comic-book": (
        "Graphic novel panel, heavy black ink outlines, flat saturated colors, halftone dot shading."
    ),
    "noir-sketch": (
        "Monochrome charcoal drawing in black, white and grey, rough strokes, smudged shadows, heavy "
        "cross-hatching, one harsh light."
    ),
    "anime": (
        "Hand-painted anime film scene, clean cel-shaded characters, lush detailed scenery, bright natural light."
    ),
    "cinematic": (
        "Cinematic film still, natural skin, shallow depth of field, moody practical lights, fine film grain."
    ),
    "pixel-rpg": (
        "Retro pixel art, every shape built from big square pixels with jagged stair-step edges, 16-bit console "
        "game, 32 colors, dithering."
    ),
    "lowpoly-iso": "Low-poly 3D render made of flat shaded triangles, clean colors, soft shadows.",
}

# The camera for scenes in these styles. Portraits always look straight at the person.
SCENE_FRAMING: Dict[str, str] = {
    "comic-book": "Dramatic low angle.",
    "cinematic": "Wide shot.",
    "lowpoly-iso": "Isometric view from above at 45 degrees, a small floating diorama.",
}
