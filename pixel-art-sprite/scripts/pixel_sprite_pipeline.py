#!/usr/bin/env python3
from argparse import ArgumentParser
from collections import Counter, deque
from pathlib import Path

from PIL import Image


TRANSPARENT = 0
OUTLINE = 1
WHITE = 2
SHADOW_LIGHT = 3
SHADOW = 4
SHADOW_DARK = 5
BLUE = 6
CYAN = 7
PANEL = 8

PALETTE = {
    TRANSPARENT: (0, 0, 0, 0),
    OUTLINE: (31, 33, 53, 255),
    WHITE: (245, 242, 239, 255),
    SHADOW_LIGHT: (211, 208, 211, 255),
    SHADOW: (169, 166, 172, 255),
    SHADOW_DARK: (128, 126, 136, 255),
    BLUE: (14, 161, 219, 255),
    CYAN: (111, 211, 231, 255),
    PANEL: (183, 239, 247, 255),
}


def parse_size(value):
    try:
        left, right = value.lower().split("x", 1)
        return int(left), int(right)
    except ValueError as exc:
        raise SystemExit(f"invalid size {value!r}; expected WIDTHxHEIGHT") from exc


def is_outline_barrier(rgb):
    r, g, b = rgb
    return r < 105 and g < 108 and b < 130 and (r + g + b) < 315


def flood_fill_background(img):
    w, h = img.size
    pix = img.load()
    outside = bytearray(w * h)
    q = deque()

    def add(x, y):
        i = y * w + x
        if outside[i] or is_outline_barrier(pix[x, y][:3]):
            return
        outside[i] = 1
        q.append((x, y))

    for x in range(w):
        add(x, 0)
        add(x, h - 1)
    for y in range(h):
        add(0, y)
        add(w - 1, y)

    while q:
        x, y = q.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                add(nx, ny)

    return outside


def mask_bbox(outside, size):
    w, h = size
    xs = []
    ys = []
    for y in range(h):
        row = y * w
        for x in range(w):
            if not outside[row + x]:
                xs.append(x)
                ys.append(y)
    if not xs:
        raise SystemExit("no foreground found after flood-fill")
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def expand_to_aspect(bbox, size, aspect):
    w, h = size
    left, top, right, bottom = bbox
    bw = right - left
    bh = bottom - top

    if bw / bh < aspect:
        new_w = round(bh * aspect)
        pad = new_w - bw
        left -= pad // 2
        right += pad - pad // 2
    else:
        new_h = round(bw / aspect)
        pad = new_h - bh
        top -= pad // 2
        bottom += pad - pad // 2

    if left < 0:
        right -= left
        left = 0
    if right > w:
        left -= right - w
        right = w
    if top < 0:
        bottom -= top
        top = 0
    if bottom > h:
        top -= bottom - h
        bottom = h

    return max(0, left), max(0, top), min(w, right), min(h, bottom)


def quantize(rgb):
    r, g, b = rgb
    brightness = (r + g + b) / 3

    if is_outline_barrier(rgb):
        return OUTLINE
    if b > 125 and g > 95 and r < 85:
        return BLUE
    if b > 180 and g > 170 and r < 155 and b - r > 45:
        return CYAN
    if b > 178 and g > 178 and r < 210 and b - r > 18:
        return PANEL
    if abs(r - g) < 18 and abs(g - b) < 22:
        if brightness < 150:
            return SHADOW_DARK
        if brightness < 195:
            return SHADOW
        if brightness < 225:
            return SHADOW_LIGHT
    if brightness < 170:
        return SHADOW_DARK
    if brightness < 212:
        return SHADOW
    if brightness < 235:
        return SHADOW_LIGHT
    return WHITE


def choose_block(counts, area):
    nontransparent = sum(counts.values())
    if nontransparent == 0 or nontransparent / area < 0.08:
        return TRANSPARENT

    if counts[OUTLINE] / area > 0.10 or counts[OUTLINE] / nontransparent > 0.20:
        return OUTLINE
    if counts[BLUE] / area > 0.018 or counts[BLUE] / nontransparent > 0.08:
        return BLUE
    if counts[CYAN] / area > 0.030 or counts[CYAN] / nontransparent > 0.10:
        return CYAN
    if counts[PANEL] / area > 0.040 or counts[PANEL] / nontransparent > 0.12:
        return PANEL
    if counts[SHADOW_DARK] / area > 0.070:
        return SHADOW_DARK
    if counts[SHADOW] / area > 0.090:
        return SHADOW
    if counts[SHADOW_LIGHT] / area > 0.110:
        return SHADOW_LIGHT
    return counts.most_common(1)[0][0]


def sample_logical(img, outside, bbox, logical_size):
    logical_w, logical_h = logical_size
    left, top, right, bottom = bbox
    source_w = right - left
    source_h = bottom - top
    pix = img.load()
    w, _ = img.size
    logical = [[TRANSPARENT for _ in range(logical_w)] for _ in range(logical_h)]

    for gy in range(logical_h):
        y0 = top + round(gy * source_h / logical_h)
        y1 = top + round((gy + 1) * source_h / logical_h)
        y1 = max(y1, y0 + 1)
        for gx in range(logical_w):
            x0 = left + round(gx * source_w / logical_w)
            x1 = left + round((gx + 1) * source_w / logical_w)
            x1 = max(x1, x0 + 1)
            counts = Counter()
            area = (x1 - x0) * (y1 - y0)
            for y in range(y0, y1):
                row = y * w
                for x in range(x0, x1):
                    if not outside[row + x]:
                        counts[quantize(pix[x, y][:3])] += 1
            logical[gy][gx] = choose_block(counts, area)

    return logical


def render(logical, canvas_size, block):
    canvas_w, canvas_h = canvas_size
    logical_h = len(logical)
    logical_w = len(logical[0])
    if logical_w > canvas_w or logical_h > canvas_h:
        raise SystemExit("content logical size cannot exceed canvas logical size")

    logical_canvas = Image.new("RGBA", canvas_size, PALETTE[TRANSPARENT])
    pix = logical_canvas.load()
    top_pad = canvas_h - logical_h
    left_pad = (canvas_w - logical_w) // 2
    for y, row in enumerate(logical):
        for x, idx in enumerate(row):
            pix[x + left_pad, y + top_pad] = PALETTE[idx]

    output = logical_canvas.resize((canvas_w * block, canvas_h * block), Image.Resampling.NEAREST)
    return logical_canvas, output


def validate_blocks(img, block):
    if img.width % block or img.height % block:
        return None
    pix = img.load()
    bad = 0
    total = 0
    for y in range(0, img.height, block):
        for x in range(0, img.width, block):
            total += 1
            c = pix[x, y]
            if any(pix[x + dx, y + dy] != c for dy in range(block) for dx in range(block)):
                bad += 1
    return total, bad


def write_sheet(frame, destination, frames, backup_existing):
    destination = Path(destination)
    if destination.exists() and backup_existing:
        backup = destination.with_name(f"{destination.stem}.before_pixel_art_sprite{destination.suffix}")
        if not backup.exists():
            Image.open(destination).save(backup)
            print(f"backup: {backup}")
    sheet = Image.new("RGBA", (frame.width * frames, frame.height), (0, 0, 0, 0))
    for index in range(frames):
        sheet.alpha_composite(frame, (frame.width * index, 0))
    sheet.save(destination)
    print(f"sheet: {destination} {sheet.size}")


def main():
    parser = ArgumentParser(description="Convert high-resolution character art into a block-aligned pixel sprite.")
    parser.add_argument("--source", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--logical-out")
    parser.add_argument("--preview-out")
    parser.add_argument("--sheet-out")
    parser.add_argument("--frames", type=int, default=6)
    parser.add_argument("--content-logical", default="16x24")
    parser.add_argument("--canvas-logical", default="16x32")
    parser.add_argument("--block", type=int, default=3)
    parser.add_argument("--backup-existing", action="store_true")
    args = parser.parse_args()

    content_size = parse_size(args.content_logical)
    canvas_size = parse_size(args.canvas_logical)
    img = Image.open(args.source).convert("RGBA")
    outside = flood_fill_background(img)
    bbox = expand_to_aspect(mask_bbox(outside, img.size), img.size, content_size[0] / content_size[1])
    logical = sample_logical(img, outside, bbox, content_size)
    logical_canvas, output = render(logical, canvas_size, args.block)

    if args.logical_out:
        logical_canvas.save(args.logical_out)
        print(f"logical: {args.logical_out} {logical_canvas.size}")
    output.save(args.out)
    print(f"frame: {args.out} {output.size}")
    print(f"crop: {bbox}")
    print(f"bbox: {output.getbbox()}")
    print(f"colors: {len(Counter(output.getdata()))}")
    print(f"blocks: {validate_blocks(output, args.block)}")

    if args.preview_out:
        output.resize((output.width * 4, output.height * 4), Image.Resampling.NEAREST).save(args.preview_out)
        print(f"preview: {args.preview_out}")
    if args.sheet_out:
        write_sheet(output, args.sheet_out, args.frames, args.backup_existing)


if __name__ == "__main__":
    main()
