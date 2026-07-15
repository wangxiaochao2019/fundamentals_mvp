from __future__ import annotations

from pathlib import Path
from typing import Optional

from fmvp.postprocess import postprocess_marts_md


def write_md(path: Path, content: str, *, encoding: str = "utf-8", postprocess: bool = True) -> Path:
    """
    统一写 md：写盘前 postprocess 一次（源头），写盘后再读回检查一次（兜底）。
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    txt = postprocess_marts_md(content) if postprocess else content
    path.write_text(txt, encoding=encoding)

    # 写盘兜底：防止某些路径绕开源头
    try:
        on_disk = path.read_text(encoding=encoding, errors="ignore")
        on_disk2 = postprocess_marts_md(on_disk) if postprocess else on_disk
        if on_disk2 != on_disk:
            path.write_text(on_disk2, encoding=encoding)
    except Exception:
        pass

    return path
