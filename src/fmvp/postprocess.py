from __future__ import annotations

import re
from pathlib import Path

# ====== UNIVERSAL_MARTS_MD_POSTPROCESS ======
def postprocess_marts_md(md: str) -> str:
    """
    行业通用 marts md 后处理（口径层）：
    - 禁止旧快照口径：=🟡YELLOW/=🟠ORANGE/=🔴RED -> ：🟡YELLOW/：🟠ORANGE/：🔴RED
    - 禁止“总灯降级%”残留：总灯降级% -> 总灯降级
    """
    if not md:
        return md
    md = md.replace("\r\n", "\n")
    md = re.sub(r"(总灯降级)\s*%+", r"\1", md)
    md = md.replace("=🟡YELLOW", "：🟡YELLOW")
    md = md.replace("=🟠ORANGE", "：🟠ORANGE")
    md = md.replace("=🔴RED", "：🔴RED")
    return md


def postprocess_file_inplace(path: Path) -> bool:
    """
    读取->后处理->回写。若发生改写返回 True，否则 False。
    """
    if not path.exists() or not path.is_file():
        return False
    txt = path.read_text(encoding="utf-8", errors="ignore")
    txt2 = postprocess_marts_md(txt)
    if txt2 != txt:
        path.write_text(txt2, encoding="utf-8")
        return True
    return False


def postprocess_dir_marts_inplace(marts_dir: Path) -> int:
    """
    对 marts_dir 下所有 *.md 执行后处理。返回改写文件数。
    """
    n = 0
    if not marts_dir.exists():
        return 0
    for f in marts_dir.glob("*.md"):
        if postprocess_file_inplace(f):
            n += 1
    return n
# ====== END UNIVERSAL_MARTS_MD_POSTPROCESS ======
