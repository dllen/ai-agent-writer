from src.content.selector import select_images
from PIL import Image


def test_select_images_dedup(tmp_path):
    # create two identical small images
    p1 = tmp_path / "a.jpg"
    p2 = tmp_path / "b.jpg"
    img = Image.new("RGB", (32, 32), color=(128, 128, 128))
    img.save(str(p1))
    img.save(str(p2))

    items = [
        {"path": str(p1), "tweet_text": "作者相关文本"},
        {"path": str(p2), "tweet_text": "无关文本"},
    ]
    selected = select_images(items, desired_min=1, desired_max=2, keywords=["作者"])
    assert len(selected) == 1