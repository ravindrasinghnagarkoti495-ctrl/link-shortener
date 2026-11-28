import io
import re
from typing import Tuple

import segno

HEX_COLOR = re.compile(r"^#?([0-9a-fA-F]{6})$")


def parse_color(value: str) -> str:
    match = HEX_COLOR.match(value)
    if not match:
        raise ValueError(f"not a hex colour: {value!r}")
    return f"#{match.group(1).lower()}"


def make_qr(data: str, fmt: str = "png", size: int = 10, fg: str = "#2b3e31", bg: str = "#faf7ef") -> Tuple[bytes, str]:
    """Render ``data`` as a QR code. Returns (bytes, media type).

    Error correction "M" survives ~15% damage, enough for printing on a flyer, while
    keeping the code small. ``size`` is the pixel size of one module (PNG only).
    """
    qr = segno.make(data, error="m", micro=False)
    out = io.BytesIO()
    if fmt == "svg":
        qr.save(out, kind="svg", scale=size, dark=fg, light=bg, border=2, xmldecl=False)
        return out.getvalue(), "image/svg+xml"
    qr.save(out, kind="png", scale=size, dark=fg, light=bg, border=2)
    return out.getvalue(), "image/png"
