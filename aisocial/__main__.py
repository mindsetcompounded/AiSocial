"""CLI: python -m aisocial make | review | approve | reject"""
from __future__ import annotations

import argparse
import sys

from .config import load_config, load_env
from .pipeline import list_pending, make_video, set_status
from .topics import Planner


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
        planner = Planner(cfg, topic=None if topic == "mix" else topic, log=log)
        for i in range(n):
            try:
                make_video(cfg, topic=None if topic == "mix" else topic, log=log, planner=planner)
            except Exception as e:  # keep going; one bad topic shouldn't stop the day
                failures += 1
                log(f"FAILED video {i + 1}: {e}")
                logf.write(traceback.format_exc())
        log(f"daily run done: {n - failures} made, {failures} failed")
    return 1 if failures == n else 0


def run_topics(cfg, args) -> int:
    from pathlib import Path

    from .topics import apply_record, list_path, read_list

    if args.apply:
        print(f"Recorded {apply_record(cfg, Path(args.apply))} topic(s).")
        return 0
    topic = args.topic or cfg.get("daily", {}).get("topic") or "mix"
    waiting = read_list(list_path(cfg))
    print(f"Your topic list: {len(waiting)} waiting" + (f" (next: {waiting[0][1]})" if waiting else ""))
    planner = Planner(cfg, topic=None if topic == "mix" else topic)
    for i in range(args.count):
        p = planner.next()
        print(f"{i + 1}. [{p.source}] {p.topic} / {p.playlist}: {p.idea or '(writer invents one)'}")
        if p.angle:
            print(f"   why now: {p.angle}")
    return 0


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

    tp = sub.add_parser("topics", help="show the next topics (topic list, then trends, then seed ideas)")
    tp.add_argument("-n", "--count", type=int, default=2)
    tp.add_argument("--topic", help="trading | health | personality | mix (default: daily.topic)")
    tp.add_argument("--apply", metavar="FILE",
                    help="record a run's topics-run.json in topics/used.json and the topic list")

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
    elif args.cmd == "topics":
        return run_topics(cfg, args)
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
