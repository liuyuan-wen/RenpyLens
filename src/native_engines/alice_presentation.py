"""Rasterize complete plain pages for the verified Alice message surfaces."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from fonts.presentation import faces
from renpylens_semantics.font_coverage import requires_glyph
from .legacy_text_fit import legal_line_break


def page_mask(text, width, height, size, fonts):
    """Return bounded coverage using one face that can render all text."""
    if not isinstance(text, str) or not text.strip() or len(text) > 1024:
        return None
    if not (isinstance(width, int) and isinstance(height, int) and isinstance(size, int)
            and 1 <= width <= 1280 and 1 <= height <= 480 and 8 <= size <= 100):
        return None

    from unicodedata import bidirectional, category
    # Until wrapping preserves grapheme and bidirectional runs, keep complex
    # text on the overlay rather than displaying a partial or reordered page.
    if any((category(char)[0] in 'CM' and char != '\n') or bidirectional(char) in ('R', 'AL') for char in text):
        return None
    points = {ord(char) for char in text if requires_glyph(char)}
    selected = None
    for candidate in fonts:
        path = Path(candidate['path'])
        if not path.is_absolute() or not path.is_file():
            continue
        index = candidate.get('face', 0)
        if any(face == index and points <= glyphs for face, _, glyphs in faces(path)):
            selected = (path, index)
            break
    if selected is None:
        return None

    path, index = selected
    for pixels in range(size, max(7, size * 2 // 3) - 1, -1):
        font = ImageFont.truetype(path, size=pixels, index=index)
        lines = []
        failed = False
        for paragraph in text.split('\n'):
            line = ''
            for char in paragraph:
                candidate = line + char
                if font.getlength(candidate) <= width:
                    line = candidate
                    continue
                space = line.rfind(' ')
                cut = space if space > 0 else len(line)
                while cut > 0 and not legal_line_break(candidate[:cut].rstrip(), candidate[cut:].lstrip()):
                    cut -= 1
                if cut == 0:
                    failed = True
                    break
                lines.append(candidate[:cut].rstrip(' '))
                line = candidate[cut:].lstrip(' ')
                if font.getlength(line) > width:
                    failed = True
                    break
            lines.append(line)
            if failed:
                break
        if failed:
            continue
        result = Image.new('L', (width, height))
        draw = ImageDraw.Draw(result)
        pitch = pixels + max(2, pixels // 5)
        coordinates = []
        for row, line in enumerate(lines):
            left, top, right, bottom = font.getbbox(line)
            x, y = -min(left, 0), row * pitch - min(top, 0)
            if x + right > width or y + bottom > height:
                break
            coordinates.append((x, y))
        if len(coordinates) != len(lines):
            continue
        for position, line in zip(coordinates, lines):
            draw.text(position, line, fill=255, font=font)
        if result.getbbox():
            return list(result.tobytes())
    return None
