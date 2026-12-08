"""CLI:  python -m scheduler run [--dry-run]   |   status   |   approve FILE   |   auth"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys

from .config import Config, ConfigError, credentials_from_env
from .queue import load_queue


def _load_dotenv(path: str = ".env") -> None:
    """Tiny .env loader so no extra dependency is needed. Real env vars win."""
    if not os.path.exists(path):
        return
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


SIGN_IN_EXPIRED = (
    "YouTube sign-in expired or doesn't match the client. Get a new refresh token in the "
    "OAuth Playground with 'Use your own OAuth credentials' (same client as the "
    "YOUTUBE_CLIENT_ID secret) and paste it into the YOUTUBE_REFRESH_TOKEN repository secret "
    "(see docs/automation.md). Today's videos are in this run's downloads."
)


def cmd_run(args) -> int:
    from .runner import run_once

    cfg = Config.load(args.config, args.queue)
    if args.all_pending:
        if not args.drafts:
            raise ConfigError("--all-pending only works with --drafts, so nothing goes public unreviewed.")
        for it in load_queue(cfg.queue_dir):
            if it.status == "pending":
                it.set_status("approved", "sent to YouTube Studio for review")
                it.save()
    if args.dry_run:
        yt = None
    else:
        from .youtube import YouTubeClient

        yt = YouTubeClient(**{k.lower().removeprefix("youtube_"): v for k, v in credentials_from_env().items()})
    from .runner import ChannelMismatch

    try:
        rows = run_once(cfg, yt, dry_run=args.dry_run, drafts=args.drafts)
    except ChannelMismatch as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 3
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ != "RefreshError":
            raise
        # Google refused the refresh token: expired (apps in Testing expire after 7 days) or revoked.
        print("::error::" + SIGN_IN_EXPIRED, file=sys.stderr)
        print(f"Stopped: {SIGN_IN_EXPIRED} ({e})", file=sys.stderr)
        return 4
    for r in rows:
        print(json.dumps(r))
    if not rows:
        print("Nothing approved to upload.")
    if any(r.get("thumbnail") == "failed" for r in rows):
        print("::warning::YouTube refused the custom thumbnail. Custom thumbnails need a phone-verified "
              "channel (youtube.com/verify). The thumbnail.jpg is in the run's download to upload by hand.")
    deferred = sum(r["result"] == "deferred" for r in rows)
    if deferred:
        print(f"::warning::YouTube's daily upload limit was reached: {deferred} video(s) not uploaded. "
              "Verifying the channel by phone (youtube.com/verify) raises the limit.")
    return 1 if any(r["result"] == "failed" for r in rows) else 0


def cmd_status(args) -> int:
    cfg = Config.load(args.config, args.queue)
    for it in load_queue(cfg.queue_dir):
        d = it.data
        print(f"{it.status:9} {d.get('topic') or '?':8} {d.get('publish_at') or '-':21} {d.get('title', '')}")
    return 0


def cmd_approve(args) -> int:
    cfg = Config.load(args.config, args.queue)
    for it in load_queue(cfg.queue_dir):
        if it.name in args.files or it.path.name in args.files or str(it.path) in args.files:
            from datetime import datetime, timezone
            it.data.pop("error", None)
            it.set_status("approved", "approved from scheduler CLI",
                          datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            it.save()
            print(f"approved {it.path}")
    return 0


def cmd_auth(args) -> int:
    """One-time: open a browser, sign in to the channel, print a refresh token."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    from .youtube import SCOPES, TOKEN_URI

    cid, secret = os.environ.get("YOUTUBE_CLIENT_ID"), os.environ.get("YOUTUBE_CLIENT_SECRET")
    if not cid or not secret:
        raise ConfigError("Set YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET first.")
    flow = InstalledAppFlow.from_client_config(
        {"installed": {"client_id": cid, "client_secret": secret, "token_uri": TOKEN_URI,
                       "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                       "redirect_uris": ["http://localhost"]}},
        scopes=SCOPES,
    )
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    from .youtube import YouTubeClient

    cid_, title = YouTubeClient(cid, secret, creds.refresh_token).my_channel()
    print(f"\nSigned in to YouTube channel: {title} ({cid_})")
    cfg_id = Config.load(args.config, args.queue).channel_id
    if cfg_id and cfg_id != cid_:
        print(f"WARNING: config channel_id is {cfg_id}. Sign in again and pick the right channel.")
    print("Add this to your .env file (never to git):\nYOUTUBE_REFRESH_TOKEN=" + creds.refresh_token)
    return 0


def main(argv=None) -> int:
    _load_dotenv()
    p = argparse.ArgumentParser(prog="python -m scheduler")
    p.add_argument("--config", help="path to schedule.json")
    p.add_argument("--queue", help="queue folder")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="upload approved videos")
    r.add_argument("--dry-run", action="store_true", help="show what would happen, call nothing")
    r.add_argument("--drafts", action="store_true",
                   help="upload as private drafts with no publish time; review and schedule in YouTube Studio")
    r.add_argument("--all-pending", action="store_true",
                   help="treat pending items as approved (use with --drafts: YouTube Studio is the review)")
    r.set_defaults(func=cmd_run)
    sub.add_parser("status", help="list the queue").set_defaults(func=cmd_status)
    a = sub.add_parser("approve", help="mark sidecar JSON files approved after review")
    a.add_argument("files", nargs="+")
    a.set_defaults(func=cmd_approve)
    sub.add_parser("auth", help="get a refresh token once").set_defaults(func=cmd_auth)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")
    try:
        return args.func(args)
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
