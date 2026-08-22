"""要約結果の履歴をJSONファイルに保存・読み込みする。"""

import json
from datetime import datetime
from pathlib import Path

HISTORY_PATH = Path(__file__).resolve().parent / "history.json"


def load_history() -> list[dict]:
    """保存済みの要約履歴を新しい順で返す。"""
    if not HISTORY_PATH.exists():
        return []
    return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))


def _write_history(history: list[dict]) -> None:
    HISTORY_PATH.write_text(
        json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def save_entry(
    video_id: str, title: str, level: str, level_label: str, summary: str
) -> None:
    """新しい要約結果を履歴の先頭に追加する。"""
    history = load_history()
    history.insert(
        0,
        {
            "video_id": video_id,
            "title": title,
            "level": level,
            "level_label": level_label,
            "summary": summary,
            "memo": "",
            "created_at": datetime.now().isoformat(timespec="seconds"),
        },
    )
    _write_history(history)


def delete_entry(index: int) -> None:
    """指定インデックスの履歴を削除する。"""
    history = load_history()
    if 0 <= index < len(history):
        history.pop(index)
        _write_history(history)


def update_memo(index: int, memo: str) -> None:
    """指定インデックスの履歴に自分用メモを保存する。"""
    history = load_history()
    if 0 <= index < len(history):
        history[index]["memo"] = memo
        _write_history(history)
