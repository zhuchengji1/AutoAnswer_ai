"""题目截图的像素级去重缓存。

这里只做纯图像比较：把当前截图的 RGB 像素与已见过的题目截图逐一比较，
每个像素的 R/G/B 通道差值都不超过 pixel_tolerance 时才算“相同”，
相同像素的比例达到阈值时，认为它们是同一道题，并复用上一次的答案。

注意：这是整张目标窗口截图的比较，截图里通常包含浏览器栏、页面模板、
水印和固定排版；不同题目之间的像素相似度也可能很高。阈值需要按实际页面
调高，不能仅凭“看起来像同一模板”就认为是同一题。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
from PIL import Image


@dataclass
class ImageMatch:
    """一次图像命中。"""

    score: float
    answer: Dict[str, Any]
    index: int


class ImageDeduper:
    """保存已处理题目的截图，并按像素相似度查重。"""

    def __init__(
        self,
        threshold: float = 0.95,
        pixel_tolerance: int = 0,
        max_images: int = 30,
        min_size: int = 32,
    ):
        self.threshold = max(0.0, min(1.0, float(threshold)))
        self.pixel_tolerance = max(0, int(pixel_tolerance))
        self.max_images = max(1, int(max_images))
        self.min_size = max(1, int(min_size))
        self.entries: List[Dict[str, Any]] = []

    def clear(self) -> None:
        self.entries.clear()

    def _same_pixel_ratio(self, current: Image.Image, previous: Image.Image) -> float:
        if current.width < self.min_size or current.height < self.min_size:
            return 0.0
        if previous.width < self.min_size or previous.height < self.min_size:
            return 0.0
        if current.size != previous.size:
            previous = previous.resize(
                current.size, Image.Resampling.BILINEAR
            )
        left = np.asarray(current.convert("RGB"), dtype=np.uint8)
        right = np.asarray(previous.convert("RGB"), dtype=np.uint8)
        if self.pixel_tolerance <= 0:
            same = np.all(left == right, axis=2)
        else:
            diff = np.abs(
                left.astype(np.int16) - right.astype(np.int16)
            )
            same = np.all(diff <= self.pixel_tolerance, axis=2)
        return float(np.mean(same))

    def match(self, image: Image.Image) -> Optional[ImageMatch]:
        """返回相似度最高的已存题目；低于阈值返回 None。"""
        if not self.entries or not image:
            return None
        best_score = -1.0
        best_index = -1
        for index, entry in enumerate(self.entries):
            score = self._same_pixel_ratio(image, entry["image"])
            if score > best_score:
                best_score = score
                best_index = index
                if score >= 1.0:
                    break
        if best_index < 0 or best_score < self.threshold:
            return None
        entry = self.entries[best_index]
        return ImageMatch(
            score=best_score,
            answer=dict(entry["answer"]),
            index=best_index,
        )

    def remember(self, image: Image.Image, answer: Dict[str, Any]) -> bool:
        """保存一张题目截图；如果它已经命中已有截图则不重复保存。"""
        if not image or not answer:
            return False
        if self.match(image) is not None:
            return False
        self.entries.append({
            "image": image.copy(),
            "answer": dict(answer),
        })
        if len(self.entries) > self.max_images:
            del self.entries[: len(self.entries) - self.max_images]
        return True

    def __len__(self) -> int:
        return len(self.entries)
