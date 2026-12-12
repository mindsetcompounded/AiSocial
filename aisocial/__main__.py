"""CLI: python -m aisocial make | review | approve | reject"""
from __future__ import annotations

import argparse
import sys

from .config import load_config, load_env
from .pipeline import list_pending, make_video, set_status
from .topics import Planner


def run_daily(cfg, count=None, topic=None, run="morning") -> int:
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
        if topic == "trading" and (cfg.get("director") or {}).get("enabled"):
            # Options channel: one long video for today's slot, plus its Shorts.
            from .options_pipeline import make_options_video
            log(f"daily run: options director, {run} slot")
            try:
                make_options_video(cfg, run=run, log=log)
                return 0
            except Exception as e:
                log(f"FAILED options video: {e}")
                logf.write(traceback.format_exc())
                return 1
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
    if topic == "trading" and cfg.get("director", {}).get("enabled"):
        print("Note: scheduled finance runs use the options channel's weekly plan (director), "
              "not these topics. These apply to manual finance runs with the director off, "
              "and to health/personality runs.")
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
    p.add_argument("--channel", help="child channel in config/channels/, e.g. health "
                                     "(default: AISOCIAL_CHANNEL, else the parent brand)")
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
    dl.add_argument("--run", default="morning", choices=["morning", "evening"],
                    help="which scheduled run (options channel: evening = Friday earnings recap)")

    op = sub.add_parser("options", help="make one options-channel video (long + Shorts) for a slot")
    op.add_argument("--run", default="morning", choices=["morning", "evening"])
    op.add_argument("--pillar", help="override today's slot, e.g. csp | leaps | backtest | earnings_recap")
    op.add_argument("--package", help="use this package.json instead of asking Claude")
    op.add_argument("--offline", action="store_true", help="no network: silent voice, no market data")
    op.add_argument("--no-shorts", action="store_true")
    op.add_argument("--idea", help="an angle to build the video around")

    hp = sub.add_parser("health", help="Health Compounded videos from the 730-day calendar (use --channel health)")
    hp.add_argument("--test", action="store_true",
                    help="make one video from the next calendar row without moving the calendar on "
                         "(never posted to Instagram)")
    hp.add_argument("--format", action="append", choices=["short", "long"],
                    help="make this format (repeat for both); implies a one-off run")
    hp.add_argument("--day", type=int, help="make this calendar day's video (one-off)")
    hp.add_argument("--offline", action="store_true", help="no API calls: canned script, silent voice")

    ep = sub.add_parser("ent", help="Tamil entertainment Shorts from script files (use --channel tamil)")
    ep.add_argument("scripts", nargs="+", help="script JSON files, e.g. samples/tamil/*.json")
    ep.add_argument("--offline", action="store_true", help="silent voice (no network)")
    ep.add_argument("--voice", help="try another Edge voice, e.g. ta-SG-VenbaNeural (output gets its name)")
    ep.add_argument("--pitch", help="Edge pitch, e.g. -4Hz")

    bp = sub.add_parser("banner", help="draw the YouTube channel banner (2560x1440) to upload in YouTube Studio")
    bp.add_argument("--out", default="banner.png")

    ls = sub.add_parser("log-sync", help="copy uploaded YouTube video ids into the video log")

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
    cfg = load_config(args.config, args.channel)

    if args.cmd == "make":
        for _ in range(args.count):
            make_video(cfg, offline=args.offline, topic=args.topic, playlist=args.playlist,
                       script_file=args.script)
    elif args.cmd == "daily":
        return run_daily(cfg, args.count, args.topic, args.run)
    elif args.cmd == "banner":
        from .banner import render_banner
        print(render_banner(args.out, name=cfg["channel"].get("watermark", "MINDSET COMPOUNDED")))
    elif args.cmd == "options":
        from .options_pipeline import make_options_video
        make_options_video(cfg, run=args.run, pillar=args.pillar, package_file=args.package,
                           offline=args.offline, shorts=not args.no_shorts, idea=args.idea)
    elif args.cmd == "health":
        from . import health
        if cfg.get("_channel_key") != "health":
            raise SystemExit("Run with --channel health (or AISOCIAL_CHANNEL=health).")
        return health.run(cfg, test=args.test, offline=args.offline, day=args.day,
                          formats=[f.upper() for f in args.format] if args.format else None)
    elif args.cmd == "ent":
        from . import entertainment
        if cfg.get("_channel_key") != "tamil":
            raise SystemExit("Run with --channel tamil (or AISOCIAL_CHANNEL=tamil).")
        if args.voice or args.pitch:
            for key in ("voice",):
                cfg[key] = dict(cfg[key])
            cfg["shorts"] = {**cfg.get("shorts", {}), "voice": dict((cfg.get("shorts") or {}).get("voice") or {})}
            if args.voice and "Chirp" in args.voice:  # a Google voice, e.g. ta-IN-Chirp3-HD-Aoede
                cfg["voice"].update(provider="google", google_voice=args.voice)
            elif args.voice:
                cfg["voice"]["edge_voice"] = args.voice
            if args.voice:
                cfg["output_dir"] = f"{cfg.get('output_dir', 'output/tamil')}/{args.voice}"
            if args.pitch:
                cfg["voice"]["pitch"] = cfg["shorts"]["voice"]["pitch"] = args.pitch
        return entertainment.run(cfg, args.scripts, offline=args.offline)
    elif args.cmd == "log-sync":
        from pathlib import Path
        from .options_pipeline import sync_log_video_ids
        print(f"log entries updated: {sync_log_video_ids(Path(cfg.get('review_queue_dir', 'data/queue')))}")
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
