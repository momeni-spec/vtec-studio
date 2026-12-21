"""v0.22.12: Results figures one per row, large, numbered, with ID and caption."""
from pathlib import Path

from vtecstudio.gui import app as gapp


def test_results_figures_one_column():
    css = gapp.CSS
    assert ".vs-figgrid { display: flex; flex-direction: column" in css
    assert "grid-template-columns: repeat(auto-fill" not in css.split(".vs-figgrid")[1].split("}")[0]
    src = Path(gapp.__file__).read_text(encoding="utf-8")
    assert "w-72 rounded-lg border" not in src                 # the old row of small previews is gone
    assert src.count('ui.label(f"Figure {') == 2                # numbered in both places
    assert "_thumb(f, BIG)" in src


def test_thumb_size(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    f = tmp_path / "FT1_x.jpg"
    Image.new("RGB", (3000, 1500), "white").save(f)
    small, big = gapp._thumb(f), gapp._thumb(f, gapp.BIG)
    assert small != big
    assert Image.open(small).size[0] == 640 and Image.open(big).size[0] == 1800
