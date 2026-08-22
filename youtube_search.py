"""YouTube Data API を使ってキーワード検索し、動画タイトルとURLを表示する。"""

import argparse
import os
import sys
from pathlib import Path

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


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


def search_videos(api_key: str, keyword: str, max_results: int = 10) -> list[dict]:
    """キーワードで動画を検索し、タイトルとURLのリストを返す。"""
    youtube = build("youtube", "v3", developerKey=api_key)

    request = youtube.search().list(
        part="snippet",
        q=keyword,
        type="video",
        maxResults=max_results,
        order="relevance",
    )
    response = request.execute()

    results = []
    for item in response.get("items", []):
        video_id = item["id"]["videoId"]
        title = item["snippet"]["title"]
        url = f"https://www.youtube.com/watch?v={video_id}"
        results.append({"title": title, "url": url})

    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="YouTube Data API でキーワード検索を行い、動画タイトルとURLを表示します。"
    )
    parser.add_argument(
        "keyword",
        nargs="?",
        help="検索キーワード",
    )
    parser.add_argument(
        "-n",
        "--max-results",
        type=int,
        default=10,
        help="取得する動画数（最大50、デフォルト: 10）",
    )
    args = parser.parse_args()

    load_dotenv()

    api_key = os.environ.get("YOUTUBE_API_KEY")
    if not api_key:
        print(
            "エラー: API キーが設定されていません。\n"
            "次のいずれかの方法で YOUTUBE_API_KEY を設定してください:\n"
            "  1. .env ファイルに記述: YOUTUBE_API_KEY=あなたのAPIキー\n"
            "  2. PowerShell: $env:YOUTUBE_API_KEY = \"あなたのAPIキー\"",
            file=sys.stderr,
        )
        sys.exit(1)

    keyword = args.keyword
    if not keyword:
        keyword = input("検索キーワードを入力してください: ").strip()
        if not keyword:
            print("エラー: キーワードが空です。", file=sys.stderr)
            sys.exit(1)

    max_results = max(1, min(args.max_results, 50))

    print(f"「{keyword}」を検索中...", flush=True)

    try:
        videos = search_videos(api_key, keyword, max_results)
    except HttpError as e:
        reason = getattr(e, "reason", str(e))
        if "API key expired" in reason or "API key not valid" in reason:
            print(
                "エラー: API キーが無効または期限切れです。\n"
                "  1. Google Cloud Console で新しいキーを発行\n"
                "  2. .env の YOUTUBE_API_KEY を更新\n"
                "  3. PowerShell で古いキーが残っている場合は解除:\n"
                '     Remove-Item Env:YOUTUBE_API_KEY',
                file=sys.stderr,
            )
        else:
            print(f"API エラー: {reason}", file=sys.stderr)
        sys.exit(1)

    if not videos:
        print(f"キーワード「{keyword}」に一致する動画は見つかりませんでした。")
        return

    print(f"\n検索キーワード: {keyword}")
    print(f"検索結果: {len(videos)} 件\n")
    print("-" * 60)

    for i, video in enumerate(videos, start=1):
        print(f"{i}. {video['title']}")
        print(f"   {video['url']}")
        print()

    print("-" * 60)


if __name__ == "__main__":
    main()
