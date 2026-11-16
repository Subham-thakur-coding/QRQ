
from pathlib import Path
from PIL import Image, ImageDraw

BASE_DIR = Path(__file__).resolve().parent
ICON_DIR = BASE_DIR / "static" / "icons"
ICON_DIR.mkdir(parents=True, exist_ok=True)


def interpolate_color(start, end, factor):
    return tuple(
        round(start[i] + (end[i] - start[i]) * factor)
        for i in range(3)
    )


def draw_gradient_polygon(image, points, start_color, end_color):
    min_x = min(point[0] for point in points)
    max_x = max(point[0] for point in points)
    min_y = min(point[1] for point in points)
    max_y = max(point[1] for point in points)

    mask = Image.new("L", (64, 64), 0)
    ImageDraw.Draw(mask).polygon(points, fill=255)

    gradient = Image.new("RGB", (64, 64))
    pixels = gradient.load()

    for y in range(64):
        for x in range(64):
            factor = (y - min_y) / max(1, max_y - min_y)
            factor = max(0, min(1, factor))
            pixels[x, y] = interpolate_color(
                start_color, end_color, factor
            )

    image.paste(gradient, (0, 0), mask)


def create_mark():
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))

    # Top face
    draw_gradient_polygon(
        image,
        [(32, 5), (56, 18), (32, 32), (8, 18)],
        (103, 232, 249),
        (59, 130, 246),
    )

    # Left face
    draw_gradient_polygon(
        image,
        [(8, 18), (32, 32), (32, 59), (8, 45)],
        (34, 211, 238),
        (37, 99, 235),
    )

    # Right face
    draw_gradient_polygon(
        image,
        [(56, 18), (32, 32), (32, 59), (56, 45)],
        (129, 140, 248),
        (124, 58, 237),
    )

    draw = ImageDraw.Draw(image)

    # Cube edges
    draw.line(
        [(8, 18), (32, 32), (56, 18)],
        fill=(255, 255, 255, 190),
        width=2,
    )
    draw.line(
        [(32, 32), (32, 59)],
        fill=(255, 255, 255, 190),
        width=2,
    )

    # QR-inspired details
    draw.rectangle((17, 22, 21, 26), fill="white")
    draw.rectangle((25, 27, 27, 29), fill="white")
    draw.rectangle((17, 35, 21, 39), fill="#CFFAFE")
    draw.rectangle((25, 39, 27, 41), fill="#CFFAFE")
    draw.rectangle((39, 31, 43, 35), fill="white")
    draw.rectangle((47, 36, 49, 38), fill="white")
    draw.rectangle((39, 42, 43, 46), fill="#DDD6FE")

    return image


def main():
    source = create_mark()
    master = source.resize((512, 512), Image.Resampling.LANCZOS)

    # Browser PNG icons
    for size in (16, 32):
        icon = master.resize(
            (size, size),
            Image.Resampling.LANCZOS,
        )
        icon.save(ICON_DIR / f"favicon-{size}x{size}.png")

    # Apple touch icon
    apple = Image.new("RGBA", (180, 180), "#0B1020")
    mark = master.resize((140, 140), Image.Resampling.LANCZOS)
    apple.alpha_composite(mark, (20, 20))
    apple.convert("RGB").save(
        ICON_DIR / "apple-touch-icon.png"
    )

    # Multi-size ICO
    master.save(
        ICON_DIR / "favicon.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64)],
    )

    print("\nQRQ icons generated successfully!")

    for file in sorted(ICON_DIR.iterdir()):
        if file.is_file():
            print(f"{file.name}: {file.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
