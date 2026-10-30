"""Small operator CLI: seed, health, ask and reset without the browser."""

from __future__ import annotations

import argparse
import json
import sys

from .config import settings
from .db import db
from . import ingest
from .memory import powercontext
from .retrieval import hybrid_search


def cmd_seed(_args) -> None:
    print(json.dumps(ingest.seed_samples(settings.sample_dir), ensure_ascii=False, indent=2))


def cmd_health(_args) -> None:
    version = db.wait_ready(timeout=20)
    db.ensure_schema()
    print(json.dumps({"seekdb": version, "stats": db.stats()}, ensure_ascii=False, indent=2))
    try:
        print(json.dumps({"powercontext": powercontext.info()["server"]["package_version"],
                          "scope": powercontext.ensure_scope()}, ensure_ascii=False, indent=2))
    except Exception as exc:
        print(f"PowerContext 不可用：{exc}")


def cmd_ask(args) -> None:
    result = hybrid_search(args.question, collection=args.collection, top_k=args.top_k)
    for item in result["results"]:
        print(f"[{item['rank']}] 《{item['title']}》{item['heading']}  rrf={item['rrf']}")
        print("    " + item["snippet"][:160])
    print("\n检索轨迹：", json.dumps(result["trace"]["candidate_counts"], ensure_ascii=False),
          result["trace"]["timings_ms"])


def cmd_reset(args) -> None:
    if not args.yes:
        raise SystemExit("请加 --yes 确认删除业务库中的所有数据")
    with db.cursor(with_database=False) as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{settings.seekdb_database}`")
    db.ensure_schema()
    print("已重建空库")


def main() -> None:
    parser = argparse.ArgumentParser(prog="suyuan")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("seed").set_defaults(func=cmd_seed)
    sub.add_parser("health").set_defaults(func=cmd_health)
    ask = sub.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--collection", default=None)
    ask.add_argument("--top-k", type=int, default=8)
    ask.set_defaults(func=cmd_ask)
    reset = sub.add_parser("reset")
    reset.add_argument("--yes", action="store_true")
    reset.set_defaults(func=cmd_reset)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
    sys.exit(0)