"""The illustrations cut out of a page, in the lighter of two formats.

A chart is a few flat colours: as a PNG with a palette it is smaller than a
JPEG, and its lines and small letters stay sharp. A photograph, a map with
shades of colour stays a JPEG: a palette would show steps in it.
"""
from __future__ import annotations

import struct
import zlib

import numpy as np

FAR = 12                  # a colour this far (0-255) from its own is seen
FAR_SHARE = 0.002         # at most this share of such pixels in a palette picture
NEAR_SHARE = 0.10         # and this share a little off (more than 3): shades


def _palette(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """(palette, index of each pixel), or None when 256 colours are too few."""
    flat = rgb.reshape(-1, 3)
    code = (flat[:, 0].astype(np.uint32) << 16) | (flat[:, 1].astype(np.uint32) << 8) | flat[:, 2]
    colours, index, counts = np.unique(code, return_inverse=True, return_counts=True)
    values = np.stack([colours >> 16, (colours >> 8) & 255, colours & 255], 1).astype(np.int32)
    if len(colours) <= 256:
        return values.astype(np.uint8), index.reshape(rgb.shape[:2]).astype(np.uint8)
    # the commonest colours as they are, then the commonest groups of close ones
    exact = np.argsort(-counts)[:64]
    group = (values[:, 0] >> 4 << 8) | (values[:, 1] >> 4 << 4) | (values[:, 2] >> 4)
    weight = counts.astype(np.float64)
    weight[exact] = 0
    total = np.bincount(group, weight, 4096)
    means = np.stack([np.bincount(group, weight * values[:, c], 4096) for c in range(3)], 1)
    best = np.argsort(-total)[:192]
    best = best[total[best] > 0]
    palette = np.concatenate([values[exact], np.rint(means[best] / total[best, None])]) \
        .astype(np.int32)
    nearest = np.empty(len(values), np.int64)
    off = np.empty(len(values), np.int32)
    for a in range(0, len(values), 4096):
        gap = np.abs(values[a:a + 4096, None, :] - palette[None]).max(2)
        nearest[a:a + 4096] = gap.argmin(1)
        off[a:a + 4096] = gap.min(1)
    if counts[off > FAR].sum() > FAR_SHARE * len(flat) \
            or counts[off > 3].sum() > NEAR_SHARE * len(flat):
        return None
    return palette.astype(np.uint8), nearest[index].reshape(rgb.shape[:2]).astype(np.uint8)


def palette_png(rgb: np.ndarray, dpi: int) -> bytes | None:
    """A PNG of at most 256 colours, or None when they would show."""
    got = _palette(rgb)
    if got is None:
        return None
    palette, index = got
    height, width = index.shape
    depth = next(d for d in (1, 2, 4, 8) if len(palette) <= 1 << d)
    if depth < 8:                                  # several pixels in a byte
        per = 8 // depth
        index = np.pad(index, ((0, 0), (0, -width % per))).reshape(height, -1, per)
        shifts = np.arange(per - 1, -1, -1, dtype=np.uint8) * depth
        index = (index << shifts).sum(2).astype(np.uint8)
    rows = np.zeros((height, index.shape[1] + 1), np.uint8)       # filter 0 on each row
    rows[:, 1:] = index

    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + \
            struct.pack(">I", zlib.crc32(name + data))
    metre = round(dpi / 0.0254)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, 3, 0, 0, 0))
            + chunk(b"pHYs", struct.pack(">IIB", metre, metre, 1))
            + chunk(b"PLTE", palette.tobytes())
            + chunk(b"IDAT", zlib.compress(rows.tobytes(), 9)) + chunk(b"IEND", b""))


def encode(pix, dpi: int, quality: int) -> tuple[bytes, str]:
    """(bytes, MIME type) of a PyMuPDF pixmap without transparency."""
    jpeg = pix.tobytes("jpg", jpg_quality=quality)
    data = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)
    data = data[:, :pix.width * pix.n].reshape(pix.height, pix.width, pix.n)
    if pix.n == 1:
        data = np.repeat(data, 3, 2)
    if data.shape[2] != 3:
        return jpeg, "image/jpeg"
    png = palette_png(data, dpi)
    return (png, "image/png") if png and len(png) < len(jpeg) else (jpeg, "image/jpeg")
