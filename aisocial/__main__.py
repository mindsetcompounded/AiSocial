"""CLI: python -m aisocial make | review | approve | reject"""
from __future__ import annotations

import argparse
import sys

from .config import load_config, load_env
from .pipeline import list_pending, make_video, set_status


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aisocial")
    p.add_argument("--config", help="path to channel.yaml (default config/channel.yaml)")
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make", help="make one video and leave it for review")
    m.add_argument("--offline", action="store_true",
                   help="no API calls: canned script, silent audio, coloured placeholder clips")
    m.add_argument("--topic", help="a topic_mix key from the config, e.g. trading | health | personality")
    m.add_argument("--playlist", help="exact playlist name from the config")
    m.add_argument("-n", "--count", type=int, default=1)

    sub.add_parser("review", help="list videos waiting for review")
    for name in ("approve", "reject"):
        s = sub.add_parser(name)
        s.add_argument("folder")
        s.add_argument("--note")

    args = p.parse_args(argv)
    load_env()
    cfg = load_config(args.config)

    if args.cmd == "make":
        for _ in range(args.count):
            make_video(cfg, offline=args.offline, topic=args.topic, playlist=args.playlist)
    elif args.cmd == "review":
        pending = list_pending(cfg)
        if not pending:
            print("Nothing waiting for review.")
        for folder, meta in pending:
            print(f"{folder}\n  [{meta['topic']} / {meta['playlist']}] {meta['title']} "
                  f"({meta['duration_seconds']}s)")
    else:
        set_status(args.folder, "approved" if args.cmd == "approve" else "rejected", args.note)
        print(f"{args.folder}: {args.cmd}d")
    return 0


if __name__ == "__main__":
    sys.exit(main())
