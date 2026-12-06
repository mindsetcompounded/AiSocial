"""Command line entry point.

    python -m review_queue serve            open the review page
    python -m review_queue add ID ...        put a finished video in the queue
    python -m review_queue list [--status approved]
    python -m review_queue seed             add a few sample videos to try it out
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .store import InvalidInput, Store

DEFAULT_DIR = os.environ.get("REVIEW_QUEUE_DIR", "data/queue")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="review_queue")
    p.add_argument("--dir", default=DEFAULT_DIR, help="queue folder (default: %(default)s)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the review web page")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)

    a = sub.add_parser("add", help="add a finished video to the queue")
    a.add_argument("id")
    a.add_argument("--title", required=True)
    a.add_argument("--script", required=True, help="script text, or @path/to/script.txt")
    a.add_argument("--description", default="", help="text, or @path/to/file.txt")
    a.add_argument("--tags", default="", help="comma separated")
    a.add_argument("--topic", default="", help="trading, health or personality")
    a.add_argument("--format", default="", choices=["", "short", "long"])
    a.add_argument("--source", action="append", default=[], help="a source URL or citation; repeat for more")
    a.add_argument("--playlist", default="")
    a.add_argument("--video", help="path to the rendered video file")

    ls = sub.add_parser("list", help="list videos as JSON")
    ls.add_argument("--status", default="all", choices=["all", "pending", "approved", "rejected", "uploaded", "failed"])

    sub.add_parser("seed", help="add sample videos (no real video files)")

    args = p.parse_args(argv)
    store = Store(args.dir)

    def text(v: str) -> str:
        if v.startswith("@"):
            with open(v[1:], encoding="utf-8") as f:
                return f.read()
        return v

    try:
        if args.cmd == "serve":
            from .server import serve
            serve(store, args.host, args.port)
        elif args.cmd == "add":
            item = store.add(args.id, title=args.title, script=text(args.script),
                             description=text(args.description), tags=args.tags,
                             topic=args.topic, playlist=args.playlist, video=args.video,
                             sources=args.source, format=args.format)
            print(f"Added '{item['id']}' to the review queue")
        elif args.cmd == "list":
            json.dump(store.list(args.status), sys.stdout, indent=2, ensure_ascii=False)
            print()
        elif args.cmd == "seed":
            from .samples import seed
            print(f"Added {seed(store)} sample videos to {args.dir}")
    except InvalidInput as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
