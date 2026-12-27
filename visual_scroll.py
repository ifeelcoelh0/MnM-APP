"""Conservative *visual* scrolling detector (Pillow only, no game memory access).

A delta ROI is only eligible if a translated previous text bitmap explains the
new frame far better than an unshifted bitmap. The default OCR path remains a
full scan. Non-scrolling updates always require the full scan.
"""
from __future__ import annotations
from PIL import Image, ImageChops, ImageStat


def text_mask(frame: Image.Image) -> Image.Image:
    image = frame.convert('RGB')
    red, green, blue = image.split()
    maximum = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    # Bright text in the game's dark combat window; dark UI/background ignored.
    binary = maximum.point(lambda value: 255 if value >= 115 else 0)
    return binary.resize((max(100, image.width // 2), max(40, image.height // 2)),
                         Image.Resampling.NEAREST)


def estimate_scroll(old: Image.Image, new: Image.Image) -> tuple[int, float] | None:
    """Return (pixel scroll, mismatch) if high confidence, else None.

    CPU cost is only from thumbnail differences. For very short windows or
    overlays/animations this returns None; full OCR must be used.
    """
    if old.size != new.size or old.height < 80:
        return None
    prev, current = text_mask(old), text_mask(new)
    w, h = current.size
    def mismatch(delta: int) -> float:
        a = prev.crop((4, 4 + delta, w-4, h-4))
        b = current.crop((4, 4, w-4, h-4-delta))
        if a.height < 15:
            return 1
        return ImageStat.Stat(ImageChops.difference(a,b)).mean[0] / 255.0
    stationary = mismatch(0)
    if stationary < 0.030:
        return None
    max_shift = min(45, h // 3)
    candidates = [(mismatch(k),k) for k in range(5,max_shift + 1)]
    best_error, delta = min(candidates)
    if (best_error < 0.047 and stationary - best_error >= 0.020
            and best_error <= stationary * 0.60):
        return round(delta * old.height / h), best_error
    return None
