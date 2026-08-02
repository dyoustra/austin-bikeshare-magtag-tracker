import os

from tools import preview


def test_render_png_writes_a_correctly_sized_image(tmp_path):
    from PIL import Image
    cmds = [
        ("rect", 10, 10, 20, 20, 3),
        ("frame", 40, 10, 20, 20, 1),
        ("line", 0, 0, 100, 50, 2),
        ("text", 5, 60, "hello", 2, 3),
    ]
    out = tmp_path / "t.png"
    preview.render_png(cmds, str(out))
    assert out.exists()
    img = Image.open(out)
    assert img.size == (296, 128)


def test_all_screens_render_for_every_fixture(tmp_path):
    written = preview.render_all(outdir=str(tmp_path))
    assert len(written) >= 20
    for p in written:
        assert os.path.getsize(p) > 0
