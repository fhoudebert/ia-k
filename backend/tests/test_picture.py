"""Illustrations: a chart as a palette PNG, a photograph as a JPEG."""
import numpy as np
import pytest

from iak import bookformats, picture

pymupdf = pytest.importorskip("pymupdf")


def pixmap(rgb):
    h, w = rgb.shape[:2]
    return pymupdf.Pixmap(pymupdf.csRGB, w, h, rgb.astype(np.uint8).tobytes(), False)


def chart(colours=3, size=(150, 201)):
    rgb = np.full((*size, 3), 255, np.uint8)
    for k in range(colours):
        rgb[10 + k:12 + k, 5 + 3 * k:150] = (k * 40 % 256, 90 + k, 200 - k)
    return rgb


@pytest.mark.parametrize("colours", [1, 3, 12, 60])           # 1, 2, 4 and 8 bits a pixel
def test_few_colours_are_exact(colours):
    rgb = chart(colours)
    data, mime = picture.encode(pixmap(rgb), 150, 82)
    assert mime == "image/png"
    back = pymupdf.Pixmap(data)
    got = np.frombuffer(pymupdf.Pixmap(pymupdf.csRGB, back).samples, np.uint8).reshape(rgb.shape)
    assert (got == rgb).all()


def test_shades_stay_a_jpeg():
    y, x = np.mgrid[0:200, 0:300]
    photo = np.stack([x * 255 // 300, y * 255 // 200, (x * y) % 256], 2)
    assert picture.encode(pixmap(photo), 150, 82)[1] == "image/jpeg"


def test_every_format_takes_a_png(tmp_path):
    data, mime = picture.encode(pixmap(chart()), 150, 82)
    blocks = [("h1", "Un"), ("p", "Texte."), ("img", bookformats.Picture(data, mime, 201, 150, 150)),
              ("caption", "Fig. 1")]
    for fmt in (*bookformats.FORMATS, "gutenberg"):
        out = tmp_path / f"t.{'zip' if fmt == 'gutenberg' else fmt}"
        bookformats.write(blocks, fmt, "T", "fr", out)
        assert out.stat().st_size > 10
    with pymupdf.open(tmp_path / "t.pdf") as pdf:
        assert pdf[0].get_images()
