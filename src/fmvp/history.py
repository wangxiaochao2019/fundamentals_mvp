from pathlib import Path
import json
from datetime import datetime
def save_snapshot(stock: str, name: str, data: dict):
    """
    保存最小历史快照
    """
    now = datetime.now()
    stamp = now.strftime("%Y-%m-%d_%H%M%S")
    base_dir = Path("data/history") / stock
    base_dir.mkdir(parents=True, exist_ok=True)
    file_path = base_dir / f"{stamp}.json"
    snapshot = {
        "stock": stock,
        "name": name,
        "report_date": data.get("report_date", ""),
        "price": data.get("price", ""),
        "pe_ttm": data.get("pe_ttm", ""),
        "dividend_yield": data.get("dividend_yield", ""),
        "total_light": data.get("total_light", ""),
        "created_at": now.isoformat()
    }
    for key, value in data.items():
        if key not in snapshot:
            snapshot[key] = value
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
    print(f"[history] snapshot saved: {file_path}")
