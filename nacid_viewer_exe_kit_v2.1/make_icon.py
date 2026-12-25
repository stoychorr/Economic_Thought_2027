"""Draws nacid_viewer.ico: a record card with a magnifying glass, in the 16 colours of Windows 95.
Run it again only if you want to change the picture.   python make_icon.py   (needs Pillow)"""
import io
import struct

from PIL import Image, ImageDraw

BLACK, GRAY, SHADOW, WHITE = "#000000", "#c0c0c0", "#808080", "#ffffff"
NAVY, GREEN, CYAN, YELLOW, OLIVE = "#000080", "#008000", "#b8ecff", "#ffd75a", "#806000"


def card32():
    im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((1, 2, 26, 25), fill=GRAY, outline=BLACK)             # the window
    d.line((2, 3, 25, 3), fill=WHITE); d.line((2, 3, 2, 24), fill=WHITE)
    d.line((25, 4, 25, 24), fill=SHADOW); d.line((3, 24, 25, 24), fill=SHADOW)
    d.rectangle((4, 5, 23, 8), fill=NAVY)                             # title bar
    d.rectangle((21, 6, 22, 7), fill=GRAY)
    d.rectangle((4, 10, 23, 22), fill=WHITE, outline=SHADOW)          # the page
    d.ellipse((7, 12, 11, 16), fill=NAVY)                             # the person
    d.rectangle((6, 18, 12, 20), fill=NAVY); d.line((7, 17, 11, 17), fill=NAVY)
    d.line((15, 12, 21, 12), fill=GREEN); d.line((15, 13, 21, 13), fill=GREEN)   # the record, first line is a link
    d.line((15, 15, 20, 15), fill=BLACK)
    d.line((6, 21, 12, 21), fill=SHADOW)
    for k in range(5):                                                # handle
        x = 25 + k
        d.rectangle((x - 1, x, x + 1, x + 1), fill=BLACK)
    d.line((26, 27, 29, 30), fill=YELLOW)
    d.ellipse((14, 15, 26, 27), fill=BLACK)                           # lens
    d.ellipse((16, 17, 24, 25), fill=CYAN)
    d.line((18, 19, 19, 19), fill=WHITE); d.point((18, 20), fill=WHITE)
    return im


def card16():
    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 1, 13, 12), fill=GRAY, outline=BLACK)
    d.rectangle((1, 2, 12, 3), fill=NAVY)
    d.rectangle((2, 5, 11, 10), fill=WHITE)
    d.rectangle((3, 6, 4, 7), fill=NAVY); d.rectangle((3, 9, 4, 9), fill=NAVY)
    d.line((6, 6, 10, 6), fill=BLACK)
    for k in range(4):
        x = 12 + k
        d.rectangle((x - 1, x - 1, x, x), fill=BLACK)
    d.ellipse((6, 6, 12, 12), fill=BLACK)
    d.ellipse((7, 7, 11, 11), fill=CYAN)
    d.point((8, 8), fill=WHITE)
    return im


def write_ico(path, images):
    """The classic layout: plain 32-bit bitmaps with a transparency mask, and PNG only for the 256 pixel picture."""
    blobs = []
    for im in images:
        w, h = im.size
        if w >= 256:
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            blobs.append(buf.getvalue())
            continue
        px = im.load()
        xor, mask = bytearray(), bytearray()
        for y in range(h - 1, -1, -1):                              # bitmaps are stored bottom row first
            row = bytearray((w + 31) // 32 * 4)
            for x in range(w):
                r, g, b, a = px[x, y]
                xor += bytes((b, g, r, a))
                if a == 0:
                    row[x // 8] |= 0x80 >> (x % 8)
            mask += row
        head = struct.pack("<IiiHHIIiiII", 40, w, 2 * h, 1, 32, 0, len(xor) + len(mask), 0, 0, 0, 0)
        blobs.append(head + bytes(xor) + bytes(mask))
    with open(path, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, len(images)))
        offset = 6 + 16 * len(images)
        for im, blob in zip(images, blobs):
            w, h = im.size
            f.write(struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(blob), offset))
            offset += len(blob)
        for blob in blobs:
            f.write(blob)


def build(out="nacid_viewer.ico"):
    big, small = card32(), card16()
    up = lambda im, n: im.resize((n, n), Image.NEAREST)               # keep the pixels square
    soft = lambda n: up(big, 256).resize((n, n), Image.LANCZOS)
    sizes = {16: small, 20: soft(20), 24: soft(24), 32: big, 40: soft(40), 48: soft(48),
             64: up(big, 64), 128: up(big, 128), 256: up(big, 256)}
    write_ico(out, [sizes[n] for n in sorted(sizes)])
    sizes[256].save("nacid_viewer.png")
    return sizes


if __name__ == "__main__":
    build()
    print("written nacid_viewer.ico")
