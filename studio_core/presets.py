"""Curated cinematography, photography, and LTX-2/Wan 2.2 prompt rewrite presets."""

from __future__ import annotations

from typing import Any

IMAGE_PRESETS: list[dict[str, str]] = [
    {
        "id": "img_auto",
        "name": "Auto Director (Smart Default)",
        "media_type": "image",
        "short_desc": "Adapts lens, framing, lighting, and tactile materials naturally.",
        "directive": (
            "Select the most flattering real-world focal length, natural lighting direction, depth of field, "
            "and surface micro-textures suited to the subject."
        ),
        "fallback_template": "{prompt}, photographed on a 50mm f/1.8 lens with directional natural lighting, crisp surface texture, and shallow depth of field.",
    },
    {
        "id": "img_true_camera",
        "name": "True Camera (Anti-AI)",
        "media_type": "image",
        "short_desc": "Unedited 35mm candid documentary photo — zero glossy AI artifacts.",
        "directive": (
            "Unedited candid 35mm documentary photograph shot on a Leica M11 or Kodak Portra 400. "
            "Natural available ambient light, authentic skin pores, stray hairs, natural fabric creases, "
            "slight lived-in background clutter, realistic shadow falloff, subtle optical grain, true-to-life "
            "neutral colors. Strictly avoid AI buzzwords (no '8k', 'masterpiece', 'hyperrealistic', 'cinematic', "
            "'dramatic', 'ethereal', 'studio gloss', 'perfect symmetry', or airbrushed skin)."
        ),
        "fallback_template": "Unedited candid 35mm photograph, Kodak Portra 400, natural available ambient light: {prompt}. Authentic skin and fabric micro-texture, natural imperfections, slight lived-in background, realistic shadow falloff, subtle optical grain, neutral true-to-life color.",
    },
    {
        "id": "img_editorial_portrait",
        "name": "Editorial Portrait (85mm f/1.4)",
        "media_type": "image",
        "short_desc": "Creamy bokeh, eye catchlights, Rembrandt softbox + rim light, Portra 400.",
        "directive": (
            "Lead with 'Medium close-up portrait shot on an 85mm f/1.4 lens'. Specify crisp focus on the eyes "
            "with natural catchlights, creamy background bokeh, Rembrandt key softbox lighting paired with a subtle "
            "separation rim light, authentic skin/fabric texture, and warm Kodak Portra 400 color rendition."
        ),
        "fallback_template": "Medium close-up portrait shot on an 85mm f/1.4 lens, crisp focus on the eyes with shallow depth of field and creamy bokeh: {prompt}. Rembrandt softbox key light with subtle rim separation, authentic textures, Kodak Portra 400 color grade.",
    },
    {
        "id": "img_cinematic_35mm",
        "name": "Cinematic Film Still (35mm Anamorphic)",
        "media_type": "image",
        "short_desc": "Widescreen anamorphic framing, motivated practicals, Fujifilm ETERNA.",
        "directive": (
            "Lead with 'Cinematic 35mm anamorphic film still'. Include subtle anamorphic edge falloff, motivated "
            "practical light sources in the scene, layered foreground/background depth with light atmospheric haze, "
            "and Fujifilm ETERNA cinema color grading with fine organic grain."
        ),
        "fallback_template": "Cinematic 35mm anamorphic film still, wide storytelling framing with subtle barrel depth: {prompt}. Motivated practical lighting cutting through light atmospheric haze, Fujifilm ETERNA cinema grade with organic film grain.",
    },
    {
        "id": "img_macro_product",
        "name": "Macro Studio Product (100mm Macro)",
        "media_type": "image",
        "short_desc": "Razor-sharp tactile micro-textures, overhead diffused strip lighting.",
        "directive": (
            "Lead with 'Extreme macro studio photograph shot on a 100mm macro lens'. Emphasize tactile micro-details "
            "(brushed metal, ceramic glaze, water beads, grain), overhead diffused strip softboxes producing clean "
            "gradient specular highlights, resting on stone, slate, or warm timber."
        ),
        "fallback_template": "Extreme macro studio photograph shot on a 100mm macro lens, razor-sharp material micro-textures: {prompt}. Overhead diffused strip softboxes creating clean gradient reflections, crisp commercial studio depth.",
    },
    {
        "id": "img_arch_daylight",
        "name": "Architectural Daylight (24mm Tilt-Shift)",
        "media_type": "image",
        "short_desc": "Corrected verticals, raking north-window daylight, crisp geometry.",
        "directive": (
            "Lead with 'Architectural photograph shot on a 24mm tilt-shift lens with straightened verticals'. "
            "Describe raking natural daylight pouring through tall apertures, sharp sculptural shadow geometry, "
            "and honest materials like honed limestone, warm oak, and matte plaster."
        ),
        "fallback_template": "Architectural photograph shot on a 24mm tilt-shift lens with crisp corrected verticals: {prompt}. Raking natural daylight casting clean geometric shadows across tactile stone, plaster, and timber surfaces.",
    },
    {
        "id": "img_neo_noir",
        "name": "Moody Neo-Noir / Rainy Night",
        "media_type": "image",
        "short_desc": "Wet reflections, amber/neon practicals vs. cold cyan shadows, mist.",
        "directive": (
            "Lead with a low-angle 35mm night composition. Contrast warm amber or neon practical window lights "
            "reflecting across rain-slicked pavement against deep cool cyan-blue shadows, fine mist or drizzle, "
            "and high-speed 35mm film halation."
        ),
        "fallback_template": "Low-angle 35mm night photograph in steady rain with mirror-like wet reflections: {prompt}. Warm amber and neon practical lights contrasting with cold cyan shadows, drifting mist, subtle 35mm film halation.",
    },
    {
        "id": "img_golden_doc",
        "name": "Golden Hour Documentary (50mm f/1.8)",
        "media_type": "image",
        "short_desc": "Candid 50mm framing, low warm sun backlighting, unposed realism.",
        "directive": (
            "Lead with 'Candid 50mm f/1.8 documentary photograph'. Capture authentic unposed human/environmental "
            "moment backlit by low golden-hour sunlight with warm rim glow, suspended dust or sea spray, and "
            "natural unretouched tones."
        ),
        "fallback_template": "Candid 50mm f/1.8 documentary photograph at golden hour: {prompt}. Low warm sunlight rim-lighting the subject with gentle atmospheric haze, authentic unposed textures and natural color.",
    },
    {
        "id": "img_fashion_studio",
        "name": "Fashion / Glamour Studio (Soft Key)",
        "media_type": "image",
        "short_desc": "Medium-format clarity, sculpting beauty key light, editorial poise.",
        "directive": (
            "Lead with 'Medium-format studio fashion photograph on a 110mm f/2 lens'. Emphasize sculpted soft "
            "octabox key light, clean edge rim separation, rich garment drape and fabric weave, confident posture, "
            "and refined editorial color balance."
        ),
        "fallback_template": "Medium-format studio fashion photograph on a 110mm f/2 lens: {prompt}. Large soft octabox key light with crisp separation rim light, detailed fabric weave, and clean editorial tone.",
    },
    {
        "id": "img_fine_art",
        "name": "Fine Art Painterly / Oil & Ink",
        "media_type": "image",
        "short_desc": "Tactile impasto brushwork, curated palette, gallery chiaroscuro.",
        "directive": (
            "Frame as an expressive fine-art oil and ink painting on textured linen canvas. Specify visible impasto "
            "brushstrokes, glazing layers, dramatic chiaroscuro gallery lighting, and a disciplined museum color palette."
        ),
        "fallback_template": "Expressive fine-art oil painting on textured linen canvas with visible impasto brushwork: {prompt}. Dramatic chiaroscuro gallery lighting and a curated, atmospheric pigment palette.",
    },
    {
        "id": "img_modern_anime",
        "name": "Modern Anime / Cel Keyframe",
        "media_type": "image",
        "short_desc": "Crisp cel linework, luminous rim light, painted theatrical backdrop.",
        "directive": (
            "Describe a theatrical modern Japanese anime film keyframe: crisp clean ink linework, expressive cel "
            "shading, luminous atmospheric rim lighting, and richly painted background perspective with subtle lens bloom."
        ),
        "fallback_template": "Theatrical modern anime film keyframe with crisp ink linework and luminous rim lighting: {prompt}. Richly painted architectural/natural background depth and delicate atmospheric bloom.",
    },
    {
        "id": "img_editorial_poster",
        "name": "Clean Typography & Editorial Poster",
        "media_type": "image",
        "short_desc": "Balanced negative space, crisp integrated lettering, bold layout.",
        "directive": (
            "Design a striking Swiss/editorial graphic poster or magazine cover with generous clean negative space, "
            "crisp high-contrast subject placement, and if any text or title is implied, keep lettering short, "
            "bold, legible, and physically integrated into the composition."
        ),
        "fallback_template": "Clean editorial poster composition with generous negative space and bold focal hierarchy: {prompt}. Crisp high-contrast lighting, balanced layout, and refined print-ready color palette.",
    },
]

VIDEO_PRESETS: list[dict[str, str]] = [
    {
        "id": "vid_auto",
        "name": "Auto Video Director (Smart Default)",
        "media_type": "video",
        "short_desc": "Natural camera trajectory, sequential action beats, matching 48kHz audio.",
        "directive": (
            "Choose the most effective camera movement, physical action progression, clear ending-state framing, "
            "and realistic lighting/atmospheric evolution for this scene."
        ),
        "fallback_template": "A cinematic 24fps shot of {prompt}. The camera moves smoothly forward with natural parallax depth while atmospheric light shifts across surfaces, settling cleanly on the focal subject.",
    },
    {
        "id": "vid_slow_push_in",
        "name": "Slow Cinematic Push-In (Dolly In)",
        "media_type": "video",
        "short_desc": "Forward parallax approach settling into a tight detail or portrait close-up.",
        "directive": (
            "Choreograph a smooth, steady dolly-in push-in starting from a medium establishing frame and pushing "
            "forward with natural parallax depth until it settles on a tight close-up of the subject's primary detail "
            "or expression. Describe both the motion and the exact ending frame."
        ),
        "fallback_template": "A cinematic medium shot of {prompt}. The camera pushes in slowly and steadily with smooth foreground parallax, gliding closer until it settles into a tight close-up on the main subject.",
    },
    {
        "id": "vid_product_orbit",
        "name": "360° Commercial Product Orbit",
        "media_type": "video",
        "short_desc": "Smooth orbital arc circling the subject with shifting studio reflections.",
        "directive": (
            "Choreograph a frictionless orbital arc shot where the camera circles smoothly around the centered subject, "
            "revealing changing studio rim highlights, specular reflections, and three-dimensional surface contours."
        ),
        "fallback_template": "A sleek commercial showcase shot of {prompt}. The camera circles around the subject in a smooth, continuous orbital arc as crisp studio rim highlights glide across its surfaces.",
    },
    {
        "id": "vid_pull_back",
        "name": "Epic Pull-Back Reveal (Dolly Out)",
        "media_type": "video",
        "short_desc": "Starts tight on a detail, pulls smoothly back to reveal wide environmental scale.",
        "directive": (
            "Start tight on an intimate foreground texture or subject action, then pull the camera smoothly backward "
            "(dolly out) to reveal the sweeping surrounding environment, architectural scale, and atmospheric horizon."
        ),
        "fallback_template": "Opening tight on {prompt}, the camera pulls back smoothly in a steady dolly-out, gradually widening to reveal the full surrounding environment, sky, and expansive atmospheric scale.",
    },
    {
        "id": "vid_handheld_doc",
        "name": "Handheld Documentary Tracking",
        "media_type": "video",
        "short_desc": "Organic 24fps handheld tracking alongside subject in natural light.",
        "directive": (
            "Use subtle, organic 24fps handheld documentary camera movement tracking alongside the subject's action. "
            "Include realistic micro-motion, natural ambient daylight, and sequential physical beats connected cleanly."
        ),
        "fallback_template": "A 24fps handheld documentary shot tracking smoothly alongside {prompt}. Subtle natural camera breathing and realistic physical motion unfold in authentic directional daylight.",
    },
    {
        "id": "vid_slow_mo_hero",
        "name": "Slow-Motion Hero Action",
        "media_type": "video",
        "short_desc": "High-speed physical dynamics (droplets, steam, fabric, sparks) + rim light.",
        "directive": (
            "Direct crisp slow-motion physical dynamics—suspended water droplets, curling steam, billowing fabric, "
            "or drifting embers—illuminated by strong warm-vs-cool rim lighting as the camera tracks gently past."
        ),
        "fallback_template": "A dramatic slow-motion cinematic shot of {prompt}, capturing suspended particles, droplets, and flowing texture illuminated by strong rim light as the camera glides smoothly past.",
    },
    {
        "id": "vid_living_still",
        "name": "Locked-Off Static Living Still (Best for I2V)",
        "media_type": "video",
        "short_desc": "Tripod-locked frame with subtle steam, rain, foliage, and light flicker.",
        "directive": (
            "Keep a locked-off static tripod frame so composition and identity remain rock-solid (ideal for I2V), "
            "while animating subtle secondary elements: curling steam, gentle breeze in fabric/foliage, drifting rain, "
            "and shimmering reflections."
        ),
        "fallback_template": "A locked-off static tripod frame of {prompt}. While the main composition stays completely steady, subtle steam, gentle air movement, and shifting natural light bring the scene to life.",
    },
    {
        "id": "vid_fpv_glide",
        "name": "FPV / Low-Angle Forward Glide",
        "media_type": "video",
        "short_desc": "Sweeping low-angle forward glide with strong spatial parallax.",
        "directive": (
            "Choreograph a fluid, low-angle forward glide skimming above the ground or weaving cleanly through "
            "architectural elements toward the focal subject, emphasizing rich spatial parallax and momentum."
        ),
        "fallback_template": "A sweeping low-angle forward glide skimming smoothly toward {prompt}, weaving through foreground depth with strong spatial parallax before settling on the hero focal point.",
    },
    {
        "id": "vid_dialogue_beat",
        "name": "Dialogue & Character Beat (LTX Audio)",
        "media_type": "video",
        "short_desc": "Medium close-up with physical gesture and short quoted spoken line.",
        "directive": (
            "Frame a cinematic medium close-up of the character showing emotion physically (posture shift, glance, "
            "breathing) before delivering one short, natural quoted spoken line (under 8 words) in quotation marks "
            "with matching voice tone, plus realistic ambient room tone."
        ),
        "fallback_template": "A medium close-up of {prompt}, shoulders relaxing as they turn toward the camera and speak softly, \"Ready when you are.\" Natural room tone and subtle clothing rustle fill the quiet space.",
    },
    {
        "id": "vid_intimate_motion",
        "name": "Intimate Close-Up / Sensual Soft Motion",
        "media_type": "video",
        "short_desc": "Slow deliberate drift, warm directional key light, subtle breathing/hair motion.",
        "directive": (
            "Keep framing intimate and respectful of the subject with a slow, deliberate camera drift, warm soft "
            "directional key lighting, shallow depth of field, subtle breathing, gentle hair/fabric sway, and "
            "natural skin/surface highlights."
        ),
        "fallback_template": "An intimate close-up bathed in warm soft directional light: {prompt}. The camera drifts slowly across shallow depth of field as subtle breathing and soft fabric movement unfold naturally.",
    },
    {
        "id": "vid_timelapse",
        "name": "Atmospheric Timelapse / Light Shift",
        "media_type": "video",
        "short_desc": "Continuous shift of sun, clouds, mist, or city dusk lights across the scene.",
        "directive": (
            "Direct a steady wide frame showing smooth continuous passage of light—golden sunlight sweeping across "
            "surfaces, fast-drifting clouds or mist, or city lights flickering on at blue hour."
        ),
        "fallback_template": "A steady wide frame capturing a smooth atmospheric light transition over {prompt}, as drifting clouds and warm-to-cool twilight reflections sweep across the scene.",
    },
]

_PRESET_MAP: dict[str, dict[str, str]] = {p["id"]: p for p in (IMAGE_PRESETS + VIDEO_PRESETS)}


def get_presets_grouped() -> dict[str, list[dict[str, str]]]:
    """Return both Image and Video preset lists for API/UI consumption."""
    return {
        "image": [
            {"id": p["id"], "name": p["name"], "short_desc": p["short_desc"], "media_type": "image"}
            for p in IMAGE_PRESETS
        ],
        "video": [
            {"id": p["id"], "name": p["name"], "short_desc": p["short_desc"], "media_type": "video"}
            for p in VIDEO_PRESETS
        ],
    }


def get_preset(preset_id: str | None, media_type: str = "image") -> dict[str, str]:
    """Resolve preset by ID, falling back to the appropriate media-type default."""
    pid = (preset_id or "").strip()
    if pid in _PRESET_MAP:
        return _PRESET_MAP[pid]
    mt = (media_type or "image").lower().strip()
    if mt in ("video", "t2v", "i2v"):
        return VIDEO_PRESETS[0]
    return IMAGE_PRESETS[0]
