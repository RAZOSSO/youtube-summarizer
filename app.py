"""YouTube動画の字幕を要約するStreamlitアプリ。"""

import os

import streamlit as st
from anthropic import APIError
from youtube_transcript_api import (
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
)

import history
from youtube_summarize import (
    DEFAULT_SUMMARY_LEVEL,
    SUMMARY_LEVELS,
    extract_video_id,
    fetch_transcript_text,
    fetch_video_title,
    load_dotenv,
    summarize_transcript,
)

st.set_page_config(page_title="YouTube動画 要約", page_icon="📺")

load_dotenv()


def get_secret(key: str) -> str | None:
    """環境変数（.env）優先、なければStreamlit Secretsから取得する。"""
    value = os.environ.get(key)
    if value:
        return value
    try:
        return st.secrets.get(key)
    except Exception:
        return None


st.title("📺 YouTube動画 要約アプリ")
st.caption("動画の字幕から、章立て・タイムスタンプ付きの要約を作成します。")

anthropic_api_key = get_secret("ANTHROPIC_API_KEY")
youtube_api_key = get_secret("YOUTUBE_API_KEY")

if not anthropic_api_key:
    st.error(
        "ANTHROPIC_API_KEYが設定されていません。"
        "ローカルなら .env ファイルに `ANTHROPIC_API_KEY=あなたのAPIキー` を追記、"
        "Streamlit CloudならSecretsに設定してください。"
    )
    st.stop()

tab_new, tab_history = st.tabs(["新規要約", "履歴"])

with tab_new:
    video_input = st.text_input(
        "動画のURLまたは動画ID",
        placeholder="https://www.youtube.com/watch?v=xxxxxxxxxxx",
    )

    level_keys = list(SUMMARY_LEVELS.keys())
    level = st.radio(
        "要約の形式",
        options=level_keys,
        format_func=lambda k: SUMMARY_LEVELS[k]["label"],
        index=level_keys.index(DEFAULT_SUMMARY_LEVEL),
        horizontal=True,
    )

    if st.button("要約する", type="primary", disabled=not video_input):
        try:
            video_id = extract_video_id(video_input)
        except ValueError as e:
            st.error(str(e))
            st.stop()

        title = fetch_video_title(youtube_api_key, video_id)

        try:
            with st.spinner("字幕を取得中..."):
                transcript_text = fetch_transcript_text(video_id)
        except TranscriptsDisabled:
            st.error("この動画は字幕が無効化されているため要約できません。")
            st.stop()
        except NoTranscriptFound:
            st.error("この動画には日本語・英語の字幕が見つかりませんでした。")
            st.stop()
        except VideoUnavailable:
            st.error("動画が見つからないか、視聴できません。")
            st.stop()
        except CouldNotRetrieveTranscript as e:
            st.error(f"字幕を取得できませんでした（{e}）")
            st.stop()

        level_label = SUMMARY_LEVELS[level]["label"]
        try:
            with st.spinner(f"要約を生成中...（{level_label}）"):
                summary = summarize_transcript(anthropic_api_key, transcript_text, level)
        except APIError as e:
            st.error(f"Claude APIの呼び出しに失敗しました（{e}）")
            st.stop()

        try:
            history.save_entry(video_id, title, level, level_label, summary)
        except Exception as e:
            st.warning(f"履歴の保存に失敗しました（要約結果は表示されます）: {e}")

        st.session_state["summary"] = summary
        st.session_state["video_id"] = video_id
        st.session_state["title"] = title
        st.session_state["level"] = level

    if "summary" in st.session_state:
        st.divider()
        st.subheader(st.session_state["title"])
        st.caption(
            f"詳細度: {SUMMARY_LEVELS[st.session_state['level']]['label']}"
            f" ｜ https://www.youtube.com/watch?v={st.session_state['video_id']}"
        )
        st.markdown(st.session_state["summary"])
        st.download_button(
            "Markdownでダウンロード",
            data=f"# {st.session_state['title']}\n\n{st.session_state['summary']}",
            file_name=f"{st.session_state['video_id']}_{st.session_state['level']}_summary.md",
            mime="text/markdown",
        )

with tab_history:
    try:
        entries = history.load_history()
    except Exception as e:
        entries = None
        st.error(f"履歴を読み込めませんでした: {e}")

    if entries is not None and not entries:
        st.info("まだ要約履歴がありません。「新規要約」タブから作成してください。")
    elif entries:
        for entry in entries:
            entry_id = entry["id"]
            header = f"{entry['title']}　({entry['level_label']} ｜ {entry['created_at']})"
            with st.expander(header):
                st.caption(
                    f"https://www.youtube.com/watch?v={entry['video_id']}"
                )
                st.markdown(entry["summary"])

                st.markdown("**自分のメモ**")
                memo_value = st.text_area(
                    "自分のメモ",
                    value=entry.get("memo") or "",
                    key=f"memo_{entry_id}",
                    label_visibility="collapsed",
                    placeholder="気づいたこと、感想などを自由に書けます",
                )

                col1, col2, col3 = st.columns([1, 1, 1])
                with col1:
                    if st.button("メモを保存", key=f"save_memo_{entry_id}"):
                        history.update_memo(entry_id, memo_value)
                        st.toast("メモを保存しました")
                with col2:
                    memo_text = f"\n\n## 自分のメモ\n{memo_value}" if memo_value else ""
                    st.download_button(
                        "Markdownでダウンロード",
                        data=f"# {entry['title']}\n\n{entry['summary']}{memo_text}",
                        file_name=f"{entry['video_id']}_{entry['level']}_summary.md",
                        mime="text/markdown",
                        key=f"download_{entry_id}",
                    )
                with col3:
                    if st.button("削除", key=f"delete_{entry_id}"):
                        history.delete_entry(entry_id)
                        st.rerun()
