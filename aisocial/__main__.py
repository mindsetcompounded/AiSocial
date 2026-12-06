"""CLI: python -m aisocial make | review | approve | reject"""
from __future__ import annotations

import argparse
import sys

from .config import load_config, load_env
from .pipeline import list_pending, make_video, set_status


def run_daily(cfg, count=None, topic=None) -> int:
    """Meant for a scheduler (Windows Task Scheduler, cron, GitHub Actions)."""
    import datetime as dt
    import traceback
    from pathlib import Path

    n = count or cfg.get("daily", {}).get("videos_per_run", 2)
    # topic: a topic_mix key, or "mix" to pick by the topic_mix weights. Default: daily.topic.
    topic = topic or cfg.get("daily", {}).get("topic") or "mix"
    if topic != "mix" and topic not in cfg.get("topic_mix", {}):
        raise SystemExit(f"Unknown topic {topic!r}. Use one of: mix, {', '.join(cfg.get('topic_mix', {}))}")
    log_path = Path(cfg.get("output_dir", "output")) / "daily.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    failures = 0
    with open(log_path, "a", encoding="utf-8") as logf:
        def log(msg):
            line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
            print(line)
            logf.write(line + "\n")
            logf.flush()
        log(f"daily run: {n} video(s), topic {topic}")
        for i in range(n):
            try:
                make_video(cfg, topic=None if topic == "mix" else topic, log=log)
            except Exception as e:  # keep going; one bad topic shouldn't stop the day
                failures += 1
                log(f"FAILED video {i + 1}: {e}")
                logf.write(traceback.format_exc())
        log(f"daily run done: {n - failures} made, {failures} failed")
    return 1 if failures == n else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aisocial")
    p.add_argument("--config", help="path to channel.yaml (default config/channel.yaml)")
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make", help="make one video and leave it for review")
    m.add_argument("--offline", action="store_true",
                   help="no API calls: canned script, silent audio, coloured placeholder clips")
    m.add_argument("--topic", help="a topic_mix key from the config, e.g. trading | health | personality")
    m.add_argument("--playlist", help="exact playlist name from the config")
    m.add_argument("--script", help="use this script.json instead of asking Claude")
    m.add_argument("-n", "--count", type=int, default=1)

    dl = sub.add_parser("daily", help="unattended run: make the day's videos, skip failures, log")
    dl.add_argument("-n", "--count", type=int, help="videos to make (default: daily.videos_per_run)")
    dl.add_argument("--topic", help="trading | health | personality | mix (default: daily.topic)")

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
            make_video(cfg, offline=args.offline, topic=args.topic, playlist=args.playlist,
                       script_file=args.script)
    elif args.cmd == "daily":
        return run_daily(cfg, args.count, args.topic)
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
