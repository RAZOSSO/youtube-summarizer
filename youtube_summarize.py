"""YouTube動画の字幕を取得し、Claude APIで章立て要約する。"""

import argparse
import os
import re
import sys
from pathlib import Path

from anthropic import Anthropic, APIError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from youtube_transcript_api import (
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)

SUMMARY_MODEL = "claude-sonnet-5"
TRANSCRIPT_LANGUAGES = ["ja", "en"]

SUMMARY_LEVELS = {
    "brief": {
        "label": "一言サマリー",
        "max_tokens": 1024,
        "instruction": (
            "動画全体の趣旨・結論を3〜5行程度で簡潔にまとめてください。"
            "章立てやタイムスタンプは不要です。"
        ),
    },
    "bullet": {
        "label": "箇条書き要点リスト",
        "max_tokens": 2048,
        "instruction": (
            "章立てやタイムスタンプは使わず、動画全体の要点を"
            "フラットな箇条書きリストでまとめてください。"
            "重要な具体例・数値・固有名詞があれば省略せず含めてください。"
            "動画の内容量に応じて、目安10〜20項目程度で過不足なく列挙してください。\n\n"
            "出力フォーマット:\n"
            "- 要点1\n"
            "- 要点2\n"
            "- ...\n"
        ),
    },
    "standard": {
        "label": "標準（章立て要約）",
        "max_tokens": 4096,
        "instruction": (
            "動画内で話題が切り替わるごとに章として区切り、"
            "章立て＋タイムスタンプ付き要約を作成してください。"
            "各章の要点には、字幕中に登場する具体例・数値・固有名詞も"
            "省略せずに含めてください。\n\n"
            "出力フォーマット:\n"
            "## [MM:SS] 章のタイトル\n"
            "- 要点1（具体例・数値を含む）\n"
            "- 要点2（具体例・数値を含む）\n"
            "(話題が変わるたびに上記を繰り返す)"
        ),
    },
    "detailed": {
        "label": "詳細（深掘り解説）",
        "max_tokens": 8192,
        "instruction": (
            "動画内で話題が切り替わるごとに章として区切り、章はできるだけ細かい単位で"
            "分割したうえで、章立て＋タイムスタンプ付きの詳細な解説を作成してください。"
            "各章には次の要素をすべて含めてください。\n"
            "- 要点（字幕中の具体例・数値・固有名詞を省略せず記載）\n"
            "- なぜそう言えるのか、背景や理由、論理展開の説明\n"
            "- 話者の意図や含意についての考察\n\n"
            "出力フォーマット:\n"
            "## [MM:SS] 章のタイトル\n"
            "- 要点: ...\n"
            "- 背景・理由: ...\n"
            "- 考察: ...\n"
            "(話題が変わるたびに上記を繰り返す)"
        ),
    },
}
DEFAULT_SUMMARY_LEVEL = "standard"

VIDEO_ID_PATTERNS = [
    r"(?:v=|/shorts/|/embed/|youtu\.be/)([0-9A-Za-z_-]{11})",
]


def load_dotenv() -> None:
    """プロジェクト直下の .env ファイルから環境変数を読み込む。"""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ[key.strip()] = value.strip()


def extract_video_id(url_or_id: str) -> str:
    """URL または動画IDの文字列から動画IDを取り出す。"""
    url_or_id = url_or_id.strip()

    for pattern in VIDEO_ID_PATTERNS:
        match = re.search(pattern, url_or_id)
        if match:
            return match.group(1)

    if re.fullmatch(r"[0-9A-Za-z_-]{11}", url_or_id):
        return url_or_id

    raise ValueError(f"動画URLまたは動画IDとして認識できません: {url_or_id}")


def format_timestamp(seconds: float) -> str:
    total_seconds = int(seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def fetch_video_title(youtube_api_key: str, video_id: str) -> str:
    """YouTube Data APIで動画タイトルを取得する。取得できない場合は動画IDを返す。"""
    if not youtube_api_key:
        return video_id

    try:
        youtube = build("youtube", "v3", developerKey=youtube_api_key)
        response = youtube.videos().list(part="snippet", id=video_id).execute()
    except HttpError:
        return video_id

    items = response.get("items", [])
    if not items:
        return video_id
    return items[0]["snippet"]["title"]


def fetch_transcript_text(video_id: str) -> str:
    """字幕を取得し、タイムスタンプ付きのプレーンテキストに変換する。"""
    api = YouTubeTranscriptApi()
    transcript = api.fetch(video_id, languages=TRANSCRIPT_LANGUAGES)

    lines = [
        f"[{format_timestamp(snippet.start)}] {snippet.text}"
        for snippet in transcript
    ]
    return "\n".join(lines)


def summarize_transcript(
    api_key: str, transcript_text: str, level: str = DEFAULT_SUMMARY_LEVEL
) -> str:
    """Claude APIで字幕を指定した詳細度の要約に変換する。"""
    if level not in SUMMARY_LEVELS:
        raise ValueError(f"不明な要約レベルです: {level}")

    level_config = SUMMARY_LEVELS[level]
    client = Anthropic(api_key=api_key)

    prompt = (
        "以下はYouTube動画の字幕です。タイムスタンプ（[分:秒]形式）が付いています。\n"
        "字幕が英語など日本語以外の言語であっても、出力はすべて日本語に翻訳して書いてください。"
        "出力に英語（固有名詞を除く）を残さないでください。\n\n"
        f"{level_config['instruction']}\n\n"
        "字幕:\n"
        f"{transcript_text}"
    )

    response = client.messages.create(
        model=SUMMARY_MODEL,
        max_tokens=level_config["max_tokens"],
        messages=[{"role": "user", "content": prompt}],
    )
    text_blocks = [block.text for block in response.content if block.type == "text"]
    return "\n".join(text_blocks)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="YouTube動画の字幕を取得し、章立て・タイムスタンプ付き要約を生成します。"
    )
    parser.add_argument(
        "video",
        nargs="?",
        help="動画のURLまたは動画ID",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="要約結果を保存するMarkdownファイルのパス（省略時はコンソール表示のみ）",
    )
    parser.add_argument(
        "-l",
        "--level",
        choices=list(SUMMARY_LEVELS.keys()),
        default=DEFAULT_SUMMARY_LEVEL,
        help=(
            "要約の形式: "
            + ", ".join(f"{k}({v['label']})" for k, v in SUMMARY_LEVELS.items())
            + f"（デフォルト: {DEFAULT_SUMMARY_LEVEL}）"
        ),
    )
    args = parser.parse_args()

    load_dotenv()

    youtube_id_or_url = args.video
    if not youtube_id_or_url:
        youtube_id_or_url = input("動画のURLまたは動画IDを入力してください: ").strip()
        if not youtube_id_or_url:
            print("エラー: 動画URL/IDが空です。", file=sys.stderr)
            sys.exit(1)

    anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not anthropic_api_key:
        print(
            "エラー: Anthropic APIキーが設定されていません。\n"
            "次のいずれかの方法で ANTHROPIC_API_KEY を設定してください:\n"
            "  1. .env ファイルに記述: ANTHROPIC_API_KEY=あなたのAPIキー\n"
            "  2. PowerShell: $env:ANTHROPIC_API_KEY = \"あなたのAPIキー\"",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        video_id = extract_video_id(youtube_id_or_url)
    except ValueError as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"動画ID「{video_id}」の字幕を取得中...", flush=True)

    try:
        transcript_text = fetch_transcript_text(video_id)
    except TranscriptsDisabled:
        print(
            "エラー: この動画は字幕が無効化されているため要約できません。",
            file=sys.stderr,
        )
        sys.exit(1)
    except NoTranscriptFound:
        print(
            "エラー: この動画には日本語・英語の字幕が見つかりませんでした。",
            file=sys.stderr,
        )
        sys.exit(1)
    except VideoUnavailable:
        print("エラー: 動画が見つからないか、視聴できません。", file=sys.stderr)
        sys.exit(1)
    except CouldNotRetrieveTranscript as e:
        print(f"エラー: 字幕を取得できませんでした（{e}）", file=sys.stderr)
        sys.exit(1)

    level_label = SUMMARY_LEVELS[args.level]["label"]
    print(f"字幕を取得しました。要約を生成中...（{level_label}）", flush=True)

    try:
        summary = summarize_transcript(anthropic_api_key, transcript_text, args.level)
    except APIError as e:
        print(f"エラー: Claude APIの呼び出しに失敗しました（{e}）", file=sys.stderr)
        sys.exit(1)

    print("\n" + "=" * 60)
    print(summary)
    print("=" * 60)

    if args.output:
        output_path = Path(args.output)
        output_path.write_text(summary, encoding="utf-8")
        print(f"\n要約を保存しました: {output_path}")


if __name__ == "__main__":
    main()
