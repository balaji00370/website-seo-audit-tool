"""Run an audit from the command line, without the database.

    python -m app.cli https://example.com --max-pages 20 --device mobile
"""

import argparse
import asyncio
import sys
from collections import Counter

from app.audits.analyze import analyze
from app.audits.registry import RULES
from app.crawler.crawler import CrawlOptions, crawl
from app.crawler.url_safety import UnsafeURLError

SEVERITY_ORDER = {"critical": 0, "warning": 1, "notice": 2}


async def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a website for SEO problems.")
    parser.add_argument("url")
    parser.add_argument("--max-pages", type=int, default=30)
    parser.add_argument("--max-depth", type=int, default=3)
    parser.add_argument("--device", choices=["desktop", "mobile"], default="desktop")
    parser.add_argument("--allow-private", action="store_true",
                        help="allow localhost and private addresses (for local testing only)")
    args = parser.parse_args()

    options = CrawlOptions(max_pages=args.max_pages, max_depth=args.max_depth, device=args.device,
                           allow_private=True if args.allow_private else None)

    async def progress(count: int) -> None:
        print(f"\rCrawled {count} page(s)...", end="", flush=True)

    try:
        result = await crawl(args.url, options, progress)
    except UnsafeURLError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2
    print()
    outcome = analyze(result)

    print(f"\nHealth score: {outcome.score}/100")
    print("Categories:  " + ", ".join(f"{k} {v}" for k, v in outcome.category_scores.items()))
    print(f"Pages: {len(result.pages)}   Links checked: {len(result.links)}")

    counts = Counter((i.rule_id, i.severity) for i in outcome.issues)
    print("\nIssues (pages affected):")
    for (rule_id, severity), n in sorted(counts.items(), key=lambda x: (SEVERITY_ORDER[x[0][1]], -x[1])):
        print(f"  [{severity:8}] {RULES[rule_id].title:35} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
