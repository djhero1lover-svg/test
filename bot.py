#!/usr/bin/env python3
"""Fetches images from e621 and posts them to Bluesky."""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Iterable

import requests
from atproto import Client

E621_API_URL = "https://e621.net/posts.json"
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm"}


@dataclass
class E621Config:
    tags: list[str]
    limit: int
    user_agent: str
    username: str | None
    api_key: str | None


@dataclass
class BlueskyConfig:
    handle: str
    password: str


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Search e621 for tags and post the first image to Bluesky."
    )
    parser.add_argument(
        "tags",
        nargs="+",
        help="Tags to search on e621 (space separated).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Number of posts to scan before giving up.",
    )
    parser.add_argument(
        "--text",
        default="",
        help="Optional text for the Bluesky post.",
    )
    parser.add_argument(
        "--user-agent",
        default=os.getenv("E621_USER_AGENT", "e621-bluesky-bot/1.0"),
        help="User-Agent header (E621 requires one).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Seconds to wait between checks. Set to 0 to run once.",
    )
    parser.add_argument(
        "--state-file",
        default=os.getenv("E621_BOT_STATE_FILE", ".e621_bluesky_state.txt"),
        help="Path to store posted e621 IDs.",
    )
    parser.add_argument(
        "--block-followers",
        action="store_true",
        help="Block any accounts that follow the Bluesky account.",
    )
    parser.add_argument(
        "--block-state-file",
        default=os.getenv("BLUESKY_BLOCK_STATE_FILE", ".bluesky_blocked.txt"),
        help="Path to store blocked Bluesky DIDs.",
    )
    return parser.parse_args(list(argv))


def load_e621_config(args: argparse.Namespace) -> E621Config:
    return E621Config(
        tags=args.tags,
        limit=args.limit,
        user_agent=args.user_agent,
        username=os.getenv("E621_USER"),
        api_key=os.getenv("E621_API_KEY"),
    )


def load_bluesky_config() -> BlueskyConfig:
    handle = os.getenv("BLUESKY_HANDLE")
    password = os.getenv("BLUESKY_PASSWORD")
    if not handle or not password:
        raise RuntimeError("BLUESKY_HANDLE and BLUESKY_PASSWORD must be set.")
    return BlueskyConfig(handle=handle, password=password)


def build_headers(config: E621Config) -> dict[str, str]:
    headers = {"User-Agent": config.user_agent}
    if config.username and config.api_key:
        headers["Authorization"] = requests.auth._basic_auth_str(
            config.username, config.api_key
        )
    return headers


def is_supported_image(filename: str | None) -> bool:
    if not filename:
        return False
    lower = filename.lower()
    return any(lower.endswith(ext) for ext in ALLOWED_IMAGE_EXTENSIONS)


def is_supported_video(filename: str | None) -> bool:
    if not filename:
        return False
    lower = filename.lower()
    return any(lower.endswith(ext) for ext in ALLOWED_VIDEO_EXTENSIONS)


def fetch_posts(config: E621Config) -> list[dict]:
    params = {"tags": " ".join(config.tags), "limit": config.limit}
    response = requests.get(E621_API_URL, params=params, headers=build_headers(config), timeout=30)
    response.raise_for_status()
    payload = response.json()
    return payload.get("posts", [])


def load_seen_ids(path: str) -> set[int]:
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as handle:
        return {int(line.strip()) for line in handle if line.strip().isdigit()}


def save_seen_ids(path: str, seen_ids: set[int]) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        for post_id in sorted(seen_ids):
            handle.write(f"{post_id}\n")


def load_seen_values(path: str) -> set[str]:
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as handle:
        return {line.strip() for line in handle if line.strip()}


def save_seen_values(path: str, seen_values: set[str]) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        for value in sorted(seen_values):
            handle.write(f"{value}\n")


def extract_artist(post: dict) -> str | None:
    tags = post.get("tags", {})
    artist_tags = tags.get("artist", [])
    if not isinstance(artist_tags, list):
        return None
    for tag in artist_tags:
        if isinstance(tag, str) and tag:
            return tag
    return None


def select_media(
    posts: list[dict], seen_ids: set[int]
) -> tuple[int, str, str, str | None, str]:
    for post in posts:
        file_info = post.get("file", {})
        url = file_info.get("url")
        filename = file_info.get("name") or url
        post_id = post.get("id")
        if not url:
            continue
        if not isinstance(post_id, int) or post_id in seen_ids:
            continue
        artist = extract_artist(post)
        if is_supported_image(filename):
            return post_id, url, filename, artist, "image"
        if is_supported_video(filename):
            return post_id, url, filename, artist, "video"
    raise RuntimeError("No supported media found in the fetched posts.")


def build_post_text(base_text: str, artist: str | None) -> str:
    parts = []
    if base_text:
        parts.append(base_text)
    if artist:
        parts.append(f"artist: {artist}")
    return "\n".join(parts)


def download_image(url: str) -> bytes:
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.content


def create_bluesky_client(config: BlueskyConfig) -> Client:
    client = Client()
    client.login(config.handle, config.password)
    return client


def post_to_bluesky(client: Client, image_bytes: bytes, text: str) -> None:
    uploaded = client.upload_blob(image_bytes)
    client.send_image(text=text, image=uploaded, image_alt="e621 image")


def post_video_link(client: Client, text: str, video_url: str) -> None:
    body = "\n".join([line for line in [text, f"video: {video_url}"] if line])
    client.send_post(text=body)


def block_followers(client: Client, blocked_dids: set[str]) -> set[str]:
    cursor = None
    while True:
        response = client.app.bsky.graph.get_followers(
            actor=client.me.did,
            limit=100,
            cursor=cursor,
        )
        followers = getattr(response, "followers", [])
        for follower in followers:
            did = getattr(follower, "did", None)
            if not did or did in blocked_dids:
                continue
            record = {
                "subject": did,
                "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            }
            client.com.atproto.repo.create_record(
                repo=client.me.did,
                collection="app.bsky.graph.block",
                record=record,
            )
            blocked_dids.add(did)
        cursor = getattr(response, "cursor", None)
        if not cursor:
            break
    return blocked_dids


def run(argv: Iterable[str]) -> int:
    args = parse_args(argv)
    e621_config = load_e621_config(args)
    bluesky_config = load_bluesky_config()
    client = create_bluesky_client(bluesky_config)
    seen_ids = load_seen_ids(args.state_file)
    blocked_dids = load_seen_values(args.block_state_file) if args.block_followers else set()

    print(
        "Configured to scan up to "
        f"{e621_config.limit} e621 posts every {args.interval} seconds."
    )

    while True:
        posts = fetch_posts(e621_config)
        try:
            post_id, media_url, _, artist, media_kind = select_media(posts, seen_ids)
        except RuntimeError as exc:
            print(f"No new supported media found: {exc}")
        else:
            post_text = build_post_text(args.text, artist)
            if media_kind == "image":
                image_bytes = download_image(media_url)
                post_to_bluesky(client, image_bytes, post_text)
            else:
                post_video_link(client, post_text, media_url)
            seen_ids.add(post_id)
            save_seen_ids(args.state_file, seen_ids)
            print(f"Posted e621 ID {post_id} to Bluesky.")

        if args.block_followers:
            blocked_dids = block_followers(client, blocked_dids)
            save_seen_values(args.block_state_file, blocked_dids)

        if args.interval <= 0:
            return 0
        print(f"Sleeping for {args.interval} seconds before next check.")
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1:]))
