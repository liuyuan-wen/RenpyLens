"""Generate both game-tool adapters from the existing RPGM visual standard."""
import base64
import json
from pathlib import Path
from pprint import pformat
import struct
import zlib

ROOT = Path(__file__).resolve().parents[1]
BEGIN = '    // BEGIN GENERATED GAME TOOLS THEME'
END = '    // END GENERATED GAME TOOLS THEME'


def rgba(value):
    return tuple(int(value[index:index+2], 16) for index in (1, 3, 5, 7))


def css_color(value):
    red, green, blue, alpha = rgba(value)
    return f'rgba({red},{green},{blue},{alpha / 255:.3f})' if alpha < 255 else value[:7]


def png_image(width, height, pixels):
    def chunk(name, data):
        return struct.pack('!I', len(data)) + name + data + struct.pack('!I', zlib.crc32(name + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', width, height, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(pixels))) + chunk(b'IEND', b''))


def cursor_png(points):
    """Portable hand cursor, rasterized once for Ren'Py's hardware cursors."""
    edges = list(zip(points, points[1:] + points[:1]))
    pixels = bytearray()
    for y in range(32):
        pixels.append(0)
        for x in range(32):
            total, covered = 0, 0
            for sy in range(4):
                for sx in range(4):
                    px, py = x + (sx + .5) / 4, y + (sy + .5) / 4
                    inside, distance = False, 100
                    for (ax, ay), (bx, by) in edges:
                        if (ay > py) != (by > py) and px < ax + (py - ay) * (bx - ax) / (by - ay):
                            inside = not inside
                        dx, dy = bx - ax, by - ay
                        t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
                        distance = min(distance, (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2)
                    if inside:
                        total += 255 if distance > 1 else 25
                        covered += 1
            shade = round(total / covered) if covered else 0
            pixels.extend((shade, shade, shade, round(255 * covered / 16)))
    return png_image(32, 32, pixels)


def rounded_png(fill, border, radius, size=None):
    """Small antialiased nine-slice skin; no image library at build or runtime."""
    size, samples = size or radius * 2 + 4, 4
    fill = rgba(fill)
    border = rgba(border) if border else fill
    stroke = 1 if border != fill else 0
    if stroke:
        # CSS paints the background below a translucent border.
        alpha = border[3] + fill[3] * (1 - border[3] / 255)
        border = tuple(round((border[c] * border[3] + fill[c] * fill[3] *
                              (1 - border[3] / 255)) / alpha) for c in range(3)) + (round(alpha),)

    def inside(x, y, inset):
        corner = radius - inset
        left, right = inset, size - inset
        if not left <= x < right or not left <= y < right:
            return False
        center_x = min(max(x, left + corner), right - corner)
        center_y = min(max(y, left + corner), right - corner)
        return (x-center_x)**2 + (y-center_y)**2 <= corner**2

    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for x in range(size):
            total = [0, 0, 0, 0]
            for sy in range(samples):
                for sx in range(samples):
                    px, py = x + (sx+.5)/samples, y + (sy+.5)/samples
                    if inside(px, py, 0):
                        color = fill if inside(px, py, stroke) else border
                        for channel in range(3):
                            total[channel] += color[channel] * color[3]
                        total[3] += color[3]
            pixels.extend(round(total[c] / total[3]) if total[3] else 0 for c in range(3))
            pixels.append(round(total[3] / samples**2))

    return png_image(size, size, pixels)


def generate(check=False):
    theme = json.loads((ROOT / 'assets/ui/game-tools.json').read_text(encoding='utf-8'))
    m, c = theme['metrics'], theme['colors']
    color = {key:css_color(value) for key, value in c.items()}
    button = (f"height:{m['button_height']}px;padding:0 {m['button_padding']}px;"
              f"border:1px solid {color['border']};border-radius:{m['button_radius']}px;"
              f"background:{color['button']};color:{color['foreground']};"
              f"font:bold {m['font_size']}px sans-serif;text-shadow:0 1px 1px #000;"
              'cursor:pointer;appearance:none;-webkit-appearance:none;box-sizing:border-box;white-space:nowrap;flex:0 0 auto')
    styles = {
        'button':button + ';min-width:0;width:auto;box-shadow:0 1px 4px rgba(0,0,0,.4)',
        'menu':button + f";background:{color['menu']};border-color:{color['menu_border']}",
        'panel':('position:absolute;left:0;display:none;flex-direction:column;align-items:stretch;'
                 f"top:{m['button_height']+m['row_gap']}px;gap:{m['row_gap']}px;padding:{m['panel_padding']}px;"
                 f"border-radius:{m['panel_radius']}px;background:{color['panel']};"
                 'box-sizing:border-box;max-width:100vw;overflow:auto'),
        'sliderPanel':('position:relative;margin-top:4px;display:none;width:100%;'
                       f"height:{m['slider_panel_height']}px;padding:6px {m['button_padding']}px;"
                       f"border:1px solid {color['slider_border']};border-radius:{m['button_radius']}px;"
                       f"background:{color['slider_panel']};box-shadow:0 2px 7px rgba(0,0,0,.45);"
                       'box-sizing:border-box;z-index:2147483647'),
        'range':('display:block;width:100%;height:20px;margin:0;padding:0;cursor:pointer;'
                 f"accent-color:{color['accent']}"),
        'toast':('position:absolute;top:0;'
                 f"right:calc(100% + {m['toast_gap']}px);z-index:2147483647;white-space:nowrap;"
                 f"padding:{m['toast_padding_y']}px {m['toast_padding_x']}px;"
                 f"border-radius:{m['button_radius']}px;background:{color['toast']};"
                 f"color:{color['foreground']};font:{m['toast_font_size']}px sans-serif;"
                 f"pointer-events:none;opacity:0;transition:opacity {theme['behavior']['fade_duration']}s ease"),
    }
    web = {'styles':styles, 'colors':color, 'metrics':m, 'behavior':theme['behavior'], 'disclosure':theme['disclosure']}
    block = BEGIN + '\n    var gameToolsUI = ' + json.dumps(web, ensure_ascii=True, separators=(',', ':')) + ';\n' + END
    bridge_path = ROOT / 'assets/game_extensions.js'
    bridge = bridge_path.read_text(encoding='utf-8')
    if BEGIN in bridge:
        before, rest = bridge.split(BEGIN, 1)
        _, after = rest.split(END, 1)
        bridge = before + block + after
    else:
        bridge = bridge.replace('    var root =', block + '\n\n    var root =', 1)
    loader_path = ROOT / 'assets/RenpyLensBridge.js'
    loader = loader_path.read_text(encoding='utf-8')
    begin, end = '    // BEGIN GAME EXTENSION LOADER', '    // END GAME EXTENSION LOADER'
    before, rest = loader.split(begin, 1)
    _, after = rest.split(end, 1)
    loader = before + begin + '\n' + bridge + end + after
    if check:
        if loader_path.read_text(encoding='utf-8') != loader: raise SystemExit('Outdated game extension loader')
    else: loader_path.write_text(loader, encoding='utf-8')
    frames = {}
    for name, fill, border, radius in (
        ('menu', 'menu', 'menu_border', 'button_radius'),
        ('menu_hover', 'menu_hover', 'menu_border', 'button_radius'),
        ('menu_pressed', 'menu_pressed', 'menu_border', 'button_radius'),
        ('button', 'button', 'border', 'button_radius'),
        ('hover', 'hover', 'hover_border', 'button_radius'),
        ('pressed', 'pressed', 'hover_border', 'button_radius'),
        ('active', 'active', 'border', 'button_radius'),
        ('active_hover', 'active_hover', 'hover_border', 'button_radius'),
        ('active_pressed', 'active_pressed', 'hover_border', 'button_radius'),
        ('panel', 'panel', None, 'panel_radius'),
        ('slider_panel', 'slider_panel', 'slider_border', 'button_radius'),
        ('track', 'track', None, 'slider_track_height'),
        ('track_active', 'accent', None, 'slider_track_height'),
        ('thumb', 'thumb', None, 'slider_thumb_size'),
        ('toast', 'toast', None, 'button_radius'),
    ):
        radius_value = m[radius] if name not in ('track', 'track_active', 'thumb') else m[radius] // 2
        frames[name] = base64.b64encode(rounded_png(c[fill], c[border] if border else None,
            radius_value, m['slider_thumb_size'] if name == 'thumb' else None)).decode('ascii')
    for name, points in {
        'pointer':[(8,13),(8,4),(9,2),(11,2),(12,4),(12,11),(14,10),(16,11),(18,11),
                   (20,12),(22,12),(24,14),(24,21),(22,27),(13,27),(10,23),(5,18),(5,16),(7,15),(10,18)],
        'grabbing':[(7,10),(9,8),(12,8),(13,10),(15,9),(17,10),(19,10),(21,12),
                    (23,13),(23,21),(21,27),(12,27),(10,23),(6,20),(5,17),(6,15),(8,15),(10,17),(9,14),(7,13)],
    }.items():
        frames['cursor_' + name] = base64.b64encode(cursor_png(points)).decode('ascii')
    native = ('# -*- coding: utf-8 -*-\n# Generated by scripts/generate_game_tools.py.\n'
              + 'from __future__ import unicode_literals\n\n'
              + 'THEME = ' + pformat(theme, width=100) + '\nSKINS = ' + pformat(frames, width=100) + '\n')
    for path, value in ((bridge_path, bridge), (ROOT / 'src/renpylens_semantics/game_tools_theme.py', native)):
        if check:
            if not path.exists() or path.read_text(encoding='utf-8') != value:
                raise SystemExit('Outdated game tools theme: ' + str(path))
        else:
            path.write_text(value, encoding='utf-8')


if __name__ == '__main__':
    import sys
    generate('--check' in sys.argv)
