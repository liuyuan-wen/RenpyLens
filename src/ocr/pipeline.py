"""Shared image preparation and recognition postprocessing, without UI state."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps
from ocr import ordered_blocks
from ocr.settings import normalize_ocr


def read_image(data):
    with Image.open(BytesIO(data)) as source:
        if source.width * source.height > 32_000_000:
            raise ValueError('OCR image exceeds 32 megapixels')
        return ImageOps.exif_transpose(source).convert('RGB')


def prepare_image(image, options):
    """Return prepared pixels and the inverse map from pixel edges to source edges.

    Rotation is clockwise. Actual rounded resize dimensions determine scaling.
    """
    w, h = image.size
    scaled = (round(w*options['scale']), round(h*options['scale']))
    if scaled[0]*scaled[1] > 64_000_000:
        raise ValueError('Processed OCR image exceeds 64 megapixels')
    result = image.copy() if scaled == image.size else image.resize(scaled, Image.Resampling.LANCZOS)
    rotation = options['rotation']
    if rotation:
        result = result.transpose({90:Image.Transpose.ROTATE_270,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_90}[rotation])
    if options['grayscale']: result = ImageOps.grayscale(result)
    if options['contrast'] != 1: result = ImageEnhance.Contrast(result).enhance(options['contrast'])
    if options['denoise']: result = result.filter(ImageFilter.MedianFilter(3))
    if options['invert']: result = ImageOps.invert(result)
    if options['binary'] != 'none':
        result = ImageOps.grayscale(result)
        if options['binary'] == 'auto':
            import cv2
            import numpy as np
            _, pixels = cv2.threshold(np.array(result),0,255,cv2.THRESH_BINARY+cv2.THRESH_OTSU)
            result = Image.fromarray(pixels)
        else:
            result = result.point(lambda p: 255 if p >= options['threshold'] else 0)
    sw, sh = scaled
    def inverse(x, y):
        if rotation == 90: x,y = y,sh-x
        elif rotation == 180: x,y = sw-x,sh-y
        elif rotation == 270: x,y = sw-y,x
        return [max(0,min(w,x*w/sw)),max(0,min(h,y*h/sh))]
    return result.convert('RGB'), inverse


def process_blocks(blocks, settings):
    options = normalize_ocr(settings)
    r, rules = options['recognition'], options['text']
    blocks = [deepcopy(b) for b in blocks if b.confidence is None or b.confidence >= r['confidence']]
    blocks = ordered_blocks(blocks, merge=r['merge_lines'], direction=r['direction'], distance=r['merge_distance'])
    kept = []
    for block in blocks:
        for rule in rules['rules']:
            if rule['enabled'] and rule['source']:
                block.source = block.source.replace(rule['source'], rule['replacement'])
        block.source = block.source.strip()
        if len(block.source) >= rules['min_length'] and block.source not in rules['ignore']:
            block.id, block.order = str(len(kept)), len(kept)
            kept.append(block)
    return kept


def image_difference(a, b):
    """Mean absolute grayscale difference, expressed as percent (0 is identical)."""
    if a is None or b is None or len(a) != len(b): return 100.0
    if a == b:
        return 0.0
    size = (len(a), 1)
    differences = ImageChops.difference(Image.frombytes('L', size, a), Image.frombytes('L', size, b))
    return sum(value * count for value, count in enumerate(differences.histogram())) * 100 / (255 * len(a))


@dataclass(frozen=True)
class CapturePixels:
    size: tuple[int, int]
    digest: bytes
    image: Image.Image | None


def pixels_changed(a, b, tolerance):
    if a is None or b is None:
        return 100 > tolerance
    if isinstance(a, bytes):
        return a != b if tolerance <= 0 else image_difference(a, b) > tolerance
    if a.size != b.size:
        return 100 > tolerance
    if a.digest == b.digest:
        return False
    if tolerance <= 0:
        return True
    if a.image is None or b.image is None:
        return 100 > tolerance
    red, green, blue = ImageChops.difference(a.image, b.image).split()[:3]
    difference = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    # Compare the strongest local mean at text-stroke scale. Reducing the
    # difference avoids averaging away opposite changes in the input images.
    _, peak = difference.reduce(4).getextrema()
    return peak * 100 / 255 > tolerance


def capture_pixels(size, rgbx, *, local=False):
    image = Image.frombuffer('RGBX', size, bytes(rgbx), 'raw', 'RGBX', 0, 1) if local else None
    return CapturePixels(size, sha256(rgbx).digest(), image)


def comparison_pixels(image):
    """Downsample the preview's whole-image difference statistic."""
    image = image.convert('L')
    image.thumbnail((256, 256), Image.Resampling.BILINEAR)
    return image.tobytes()
