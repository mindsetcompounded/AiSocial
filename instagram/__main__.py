"""CLI:  python -m instagram check | auto [-n N] [--dry-run] | caption metadata.json

Env: INSTAGRAM_ACCESS_TOKEN; for auto also GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_SHA
(all set by GitHub Actions).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from .caption import build_caption
from .client import AccessBlocked, InstagramClient, InstagramError, TokenExpired

CONFIG = Path(__file__).resolve().parent.parent / "config" / "instagram.json"
TOKEN_HELP = ("Instagram sign-in expired or invalid. In the Meta app dashboard open Use cases > "
              "Customize > API setup with Unified login, click Generate token next to "
              "mindsetcompounded, and paste it into the INSTAGRAM_ACCESS_TOKEN repository secret.")


ACCESS_BLOCKED_HELP = ("Meta has blocked this app's API access (a restriction on Meta's side, not "
                       "an expired token). Nothing was posted. Check the app's dashboard at "
                       "developers.facebook.com/apps for a restriction or required action, and "
                       "Account Quality at business.facebook.com for the portfolio and account.")


def load_cfg(path=CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def summary(line: str) -> None:
    print(line)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(line + "\n")


def token_days_left(ig: InstagramClient) -> None:
    """Refresh the token. Meta usually extends the same token; if it issues a new one, say so."""
    try:
        new, secs = ig.refresh_token()
    except InstagramError as e:
        print(f"Token refresh skipped: {e}")
        return
    days = secs // 86400
    if new == ig.token:
        print(f"Instagram token renewed: good for {days} more days.")
    else:
        print(f"::warning::Meta issued a new Instagram token. The current one still works for now; "
              f"before it runs out, generate a fresh one in the Meta dashboard and update the "
              f"INSTAGRAM_ACCESS_TOKEN secret.")


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(prog="python -m instagram")
    p.add_argument("--config", default=str(CONFIG))
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="check the token and that it's the brand account")
    a = sub.add_parser("auto", help="post the next unposted daily video(s)")
    a.add_argument("-n", "--count", type=int, default=1)
    a.add_argument("--dry-run", action="store_true", help="show what would post; change nothing")
    c = sub.add_parser("caption", help="preview the caption for a metadata.json")
    c.add_argument("file")
    args = p.parse_args(argv)
    cfg = load_cfg(args.config)

    if args.cmd == "caption":
        print(build_caption(json.loads(Path(args.file).read_text(encoding="utf-8")), cfg))
        return 0

    from .poster import WrongAccount, check_account, run_auto

    ig = InstagramClient(os.environ.get("INSTAGRAM_ACCESS_TOKEN", ""), cfg.get("graph_version", "v26.0"),
                         account_id=os.environ.get("INSTAGRAM_ACCOUNT_ID", ""),
                         username=cfg.get("username", ""))
    try:
        if args.cmd == "check":
            check_account(ig, cfg)
            print(f"Connected to @{cfg.get('username')}.")
            token_days_left(ig)
            return 0

        from .github import GitHub

        gh = GitHub(os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"])
        if args.dry_run:
            gh = _DryRunGitHub(gh)
        token_days_left(ig)
        posted = run_auto(ig if not args.dry_run else _DryRunIG(ig), gh, cfg,
                          os.environ.get("GITHUB_SHA", ""), args.count)
        if not posted:
            summary("No new daily video to post to Instagram.")
        for v, link in posted:
            summary(f"Posted to Instagram: **{v.meta.get('title', v.item_id)}** {link}")
        return 0
    except TokenExpired:
        print("::error::" + TOKEN_HELP, file=sys.stderr)
        return 4
    except AccessBlocked as e:
        print(f"::error::{ACCESS_BLOCKED_HELP} Meta said: {e}", file=sys.stderr)
        return 5
    except WrongAccount as e:
        print(f"::error::{e}", file=sys.stderr)
        return 3
    except InstagramError as e:
        print(f"::error::Instagram: {e}", file=sys.stderr)
        return 1


class _DryRunGitHub:
    """Reads for real, writes nothing."""
    def __init__(self, gh):
        self.gh = gh

    def __getattr__(self, name):
        return getattr(self.gh, name)

    def claim(self, item_id, sha):
        pass

    def unclaim(self, item_id):
        pass

    def host_video(self, item_id, video):
        return None, f"(public link for {video.name})"

    def host_file(self, release_id, path, name, content_type):
        return f"(public link for {name})"

    def remove_release(self, release_id):
        pass


class _DryRunIG:
    def __init__(self, ig):
        self.ig = ig

    def __getattr__(self, name):
        return getattr(self.ig, name)

    def create_reel(self, ig_id, url, caption, share_to_feed=True, cover_url=None, thumb_offset_ms=None):
        print(f"[dry run] cover: {'cover.jpg' if cover_url else f'frame at {thumb_offset_ms} ms'}")
        print(f"[dry run] would post with caption:\n{caption}\n")
        return "dry-run"

    def wait_until_ready(self, *a, **k):
        pass

    def publish(self, ig_id, container):
        return "dry-run"

    def permalink(self, media_id):
        return "(dry run, nothing posted)"


if __name__ == "__main__":
    sys.exit(main())
