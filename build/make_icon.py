"""Draws icone.ico: three bars of a meter, the app's own mark."""
from pathlib import Path
import sys
from PIL import Image, ImageDraw


def draw(size: int) -> Image.Image:
    k = size * 4 / 64
    image = Image.new('RGBA', (size * 4, size * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((0, 0, 64 * k - 1, 64 * k - 1), 14 * k, fill='#1E242B')
    for top, width, color in ((14, 42, '#8CC2EE'), (28, 30, '#F6B263'), (42, 18, '#66768A')):
        d.rounded_rectangle((11 * k, top * k, (11 + width) * k, (top + 9) * k), 3 * k, fill=color)
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == '__main__':
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [draw(s) for s in sizes]
    images[-1].save(Path(sys.argv[1]), sizes=[(s, s) for s in sizes], append_images=images[:-1])
