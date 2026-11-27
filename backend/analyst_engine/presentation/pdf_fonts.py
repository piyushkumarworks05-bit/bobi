"""Local font coverage and shaping for PDF. No fonts are loaded from URLs."""

from ctypes import (
    CDLL, POINTER, Structure, byref, c_char_p, c_int, c_int32, c_uint, c_uint32, c_void_p,
)
from ctypes.util import find_library
from functools import lru_cache
from pathlib import Path
import re

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont as OutlineFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from ..errors import EngineError

FONT_ROOT = Path(__file__).with_name("fonts")
FONTS = (
    ("EngineDeva", "NotoSansDevanagari-Regular.ttf"),
    ("EngineSans", "NotoSans-Regular.ttf"),
    ("EngineSymbols", "NotoSansSymbols2-Regular.ttf"),
    ("EngineMath", "DejaVuSans.ttf"),
    ("EngineEmoji", "EngineEmojiMono.ttf"),
)


@lru_cache(maxsize=1)
def fonts():
    result = {}
    for name, filename in FONTS:
        f = TTFont(name, str(FONT_ROOT / filename))
        pdfmetrics.registerFont(f)
        result[name] = f.face.charWidths
    return result


@lru_cache(maxsize=32768)
def font_for(char):
    if ("\u0900" <= char <= "\u097f") or char in "\u200c\u200d":
        if ord(char) in fonts()["EngineDeva"] or char in "\u200c\u200d":
            return "EngineDeva"
    for name in ("EngineMath", "EngineSans", "EngineSymbols", "EngineEmoji"):
        if ord(char) in fonts()[name]:
            return name
    if ord(char) in (0xfe0e, 0xfe0f):
        return None  # Presentation selector, without a separate visible glyph.
    raise EngineError(f"PDF font coverage is missing for Unicode U+{ord(char):04X}.")


@lru_cache(maxsize=4096)
def runs(text):
    result = []
    for char in text:
        name = font_for(char)
        if name is None:
            continue
        if result and result[-1][0] == name:
            result[-1][1].append(char)
        else:
            result.append((name, [char]))
    return tuple((name, "".join(chars)) for name, chars in result)


class Glyph(Structure):
    _fields_ = [(name, c_uint32) for name in ("gid", "mask", "cluster", "var1", "var2")]


class Position(Structure):
    _fields_ = [(name, c_int32) for name in ("advance", "advance_y", "dx", "dy", "var")]


@lru_cache(maxsize=1)
def shaping():
    name = find_library("harfbuzz")
    if not name:
        raise EngineError("PDF rendering of Devanagari requires the local HarfBuzz library.")
    try:
        hb = CDLL(name)
    except OSError as exc:
        raise EngineError("The local HarfBuzz library could not be loaded for PDF rendering.") from exc
    functions = {
        "hb_blob_create": (c_void_p, (c_char_p, c_uint, c_int, c_void_p, c_void_p)),
        "hb_blob_destroy": (None, (c_void_p,)),
        "hb_face_create": (c_void_p, (c_void_p, c_uint)),
        "hb_face_destroy": (None, (c_void_p,)),
        "hb_font_create": (c_void_p, (c_void_p,)),
        "hb_ot_font_set_funcs": (None, (c_void_p,)),
        "hb_buffer_create": (c_void_p, ()),
        "hb_buffer_destroy": (None, (c_void_p,)),
        "hb_buffer_add_utf8": (None, (c_void_p, c_char_p, c_int, c_uint, c_int)),
        "hb_buffer_guess_segment_properties": (None, (c_void_p,)),
        "hb_shape": (None, (c_void_p, c_void_p, c_void_p, c_uint)),
        "hb_buffer_get_glyph_infos": (POINTER(Glyph), (c_void_p, POINTER(c_uint))),
        "hb_buffer_get_glyph_positions": (POINTER(Position), (c_void_p, POINTER(c_uint))),
    }
    for function, (output, inputs) in functions.items():
        handle = getattr(hb, function)
        handle.restype, handle.argtypes = output, inputs
    path = FONT_ROOT / "NotoSansDevanagari-Regular.ttf"
    font_data = path.read_bytes()
    blob = hb.hb_blob_create(font_data, len(font_data), 0, None, None)  # Duplicate the bytes.
    face = hb.hb_face_create(blob, 0)
    font = hb.hb_font_create(face)
    hb.hb_ot_font_set_funcs(font)
    hb.hb_face_destroy(face)
    hb.hb_blob_destroy(blob)
    outline = OutlineFont(path)
    return hb, font, outline.getGlyphOrder(), outline.getGlyphSet(), outline["head"].unitsPerEm


@lru_cache(maxsize=4096)
def glyphs(text):
    hb, font, _, _, _ = shaping()
    buffer = hb.hb_buffer_create()
    try:
        encoded = text.encode()
        hb.hb_buffer_add_utf8(buffer, encoded, len(encoded), 0, len(encoded))
        hb.hb_buffer_guess_segment_properties(buffer)
        hb.hb_shape(font, buffer, None, 0)
        length = c_uint()
        info = hb.hb_buffer_get_glyph_infos(buffer, byref(length))
        positions = hb.hb_buffer_get_glyph_positions(buffer, byref(length))
        result = tuple((info[i].gid, p.advance, p.dx, p.dy)
                       for i, p in enumerate(positions[:length.value]))
        if any(gid == 0 for gid, *_ in result):
            raise EngineError("PDF font shaping encountered a missing Devanagari glyph.")
        return result
    finally:
        hb.hb_buffer_destroy(buffer)


class PathPen(BasePen):
    def __init__(self, glyphset, path):
        super().__init__(glyphset)
        self.path = path

    def _moveTo(self, point):
        self.path.moveTo(*point)

    def _lineTo(self, point):
        self.path.lineTo(*point)

    def _curveToOne(self, p1, p2, p3):
        self.path.curveTo(*p1, *p2, *p3)

    def _closePath(self):
        self.path.close()

    def _endPath(self):
        pass


def width(text, size):
    return sum(
        sum(x[1] for x in glyphs(part)) * size / shaping()[4]
        if name == "EngineDeva" else pdfmetrics.stringWidth(part, name, size)
        for name, part in runs(text)
    )


def wrap(text, size, maximum):
    lines = []
    for paragraph in text.split("\n"):
        remaining = ""
        for word in re.findall(r"\S+", paragraph):
            combined = (remaining + " " + word).lstrip()
            if width(combined, size) <= maximum:
                remaining = combined
                continue
            if remaining:
                lines.append(remaining)
                remaining = ""
            if width(word, size) <= maximum:
                remaining = word
                continue
            # Long, unbroken source labels need a safe line break too.
            for char in word:
                if remaining and width(remaining + char, size) > maximum:
                    lines.append(remaining)
                    remaining = ""
                remaining += char
        lines.append(remaining)
    return lines


def draw(canvas, text, x, y, size):
    for name, part in runs(text):
        canvas.setFont(name, size)
        if name != "EngineDeva":
            canvas.drawString(x, y, part)
            x += pdfmetrics.stringWidth(part, name, size)
            continue
        # Keep logical Unicode for selection/text extraction and paint the shaped
        # glyph outlines in visual order. This also handles pre-base vowels.
        visible = part.replace("\u200c", "").replace("\u200d", "")
        canvas.saveState()
        hidden = canvas.beginText(x, y)
        hidden.setTextRenderMode(3)
        hidden.textOut(visible)
        canvas.drawText(hidden)
        canvas.restoreState()
        _, _, names, glyphset, units = shaping()
        ratio = size / units
        for gid, advance, dx, dy in glyphs(part):
            canvas.saveState()
            canvas.translate(x + dx * ratio, y + dy * ratio)
            canvas.scale(ratio, ratio)
            path = canvas.beginPath()
            glyphset[names[gid]].draw(PathPen(glyphset, path))
            canvas.drawPath(path, fill=1, stroke=0)
            canvas.restoreState()
            x += advance * ratio
