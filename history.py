"""要約結果の履歴をSupabase(PostgreSQL)に保存・読み込みする。"""

import os

import streamlit as st
from supabase import Client, create_client

TABLE_NAME = "summaries"


def _get_secret(key: str) -> str | None:
    """環境変数（.env）優先、なければStreamlit Secretsから取得する。"""
    value = os.environ.get(key)
    if value:
        return value
    try:
        return st.secrets.get(key)
    except Exception:
        return None


def get_client() -> Client:
    url = _get_secret("SUPABASE_URL")
    key = _get_secret("SUPABASE_KEY")
    if not url or not key:
        raise RuntimeError(
            "SUPABASE_URL / SUPABASE_KEY が設定されていません。"
            "ローカルなら.env、Streamlit CloudならSecretsに設定してください。"
        )
    return create_client(url, key)


def load_history() -> list[dict]:
    """保存済みの要約履歴を新しい順で返す。"""
    client = get_client()
    response = (
        client.table(TABLE_NAME)
        .select("*")
        .order("created_at", desc=True)
        .execute()
    )
    return response.data


def save_entry(
    video_id: str, title: str, level: str, level_label: str, summary: str
) -> None:
    """新しい要約結果を保存する。"""
    client = get_client()
    client.table(TABLE_NAME).insert(
        {
            "video_id": video_id,
            "title": title,
            "level": level,
            "level_label": level_label,
            "summary": summary,
            "memo": "",
        }
    ).execute()


def delete_entry(entry_id: int) -> None:
    """指定IDの履歴を削除する。"""
    client = get_client()
    client.table(TABLE_NAME).delete().eq("id", entry_id).execute()


def update_memo(entry_id: int, memo: str) -> None:
    """指定IDの履歴に自分用メモを保存する。"""
    client = get_client()
    client.table(TABLE_NAME).update({"memo": memo}).eq("id", entry_id).execute()
