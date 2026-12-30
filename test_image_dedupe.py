"""像素级题目图像去重测试（离线，不启动浏览器/不联网）。"""

from PIL import Image, ImageDraw

from image_dedupe import ImageDeduper


def make_image(changed_pixels: int = 0) -> Image.Image:
    image = Image.new("RGB", (100, 100), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 10, 90, 40), fill=(20, 20, 20))
    draw.text((12, 50), "question body", fill=(0, 0, 0))
    # change an exact number of pixels to control the exact-match ratio
    for index in range(changed_pixels):
        x = index % 100
        y = index // 100
        image.putpixel((x, y), (255, 0, 0))
    return image


def test_identical_image_matches() -> bool:
    deduper = ImageDeduper(threshold=0.95, pixel_tolerance=0)
    image = make_image()
    deduper.remember(image, {"answer": "A"})
    match = deduper.match(image.copy())
    return (
        match is not None
        and match.score == 1.0
        and match.answer == {"answer": "A"}
    )


def test_95_percent_is_a_match_and_94_is_not() -> bool:
    deduper = ImageDeduper(threshold=0.95, pixel_tolerance=0)
    deduper.remember(make_image(0), {"answer": "A"})
    # 100x100 = 10000 pixels; 500 changed -> exactly 95% same.
    exactly_95 = deduper.match(make_image(500))
    # 600 changed -> 94% same.
    below_95 = deduper.match(make_image(600))
    return exactly_95 is not None and below_95 is None


def test_different_question_does_not_match() -> bool:
    first = Image.new("RGB", (200, 200), (255, 255, 255))
    draw = ImageDraw.Draw(first)
    draw.rectangle((10, 10, 190, 90), fill=(10, 10, 10))
    second = first.copy()
    draw2 = ImageDraw.Draw(second)
    draw2.rectangle((10, 110, 190, 190), fill=(10, 10, 10))
    deduper = ImageDeduper(threshold=0.95, pixel_tolerance=0)
    deduper.remember(first, {"answer": "A"})
    match = deduper.match(second)
    return match is None


def test_remember_avoids_duplicate_and_limits_entries() -> bool:
    deduper = ImageDeduper(threshold=0.95, pixel_tolerance=0, max_images=2)
    first = Image.new("RGB", (100, 100), (255, 255, 255))
    second = Image.new("RGB", (100, 100), (0, 0, 0))
    third = Image.new("RGB", (100, 100), (0, 0, 255))
    added1 = deduper.remember(first, {"answer": "A"})
    duplicate = deduper.remember(first.copy(), {"answer": "A"})
    added2 = deduper.remember(second, {"answer": "B"})
    added3 = deduper.remember(third, {"answer": "C"})
    return added1 and not duplicate and added2 and added3 and len(deduper) == 2


def test_tolerance_mode() -> bool:
    deduper = ImageDeduper(threshold=0.99, pixel_tolerance=10)
    image = Image.new("RGB", (100, 100), (255, 255, 255))
    changed = Image.new("RGB", (100, 100), (255, 255, 255))
    for index in range(100):
        changed.putpixel((index, 0), (250, 250, 250))
    deduper.remember(image, {"answer": "A"})
    return deduper.match(changed) is not None


if __name__ == "__main__":
    checks = [
        ("identical image matches", test_identical_image_matches),
        ("95 percent is a match and 94 is not",
         test_95_percent_is_a_match_and_94_is_not),
        ("different question does not match",
         test_different_question_does_not_match),
        ("remember avoids duplicates and limits entries",
         test_remember_avoids_duplicate_and_limits_entries),
        ("tolerance mode", test_tolerance_mode),
    ]
    ok = True
    for name, check in checks:
        try:
            passed = check()
        except Exception as exc:  # pylint: disable=broad-except
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
            passed = False
        print(("PASS " if passed else "FAIL ") + name)
        ok = ok and passed
    print("ALL PASS" if ok else "SOME CHECKS FAILED")
    raise SystemExit(0 if ok else 1)
