"""Management command to profile engine latency and index memory footprint."""

from __future__ import annotations

import json
import resource
import time

from django.core.management.base import BaseCommand

from retrieval_web.services import get_engine


class Command(BaseCommand):
    help = "Profile retrieval engine query latencies and memory footprint."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--iterations", type=int, default=3)

    def handle(self, *args, **options) -> None:
        engine = get_engine()
        sample_queries = [
            "Which database stores billing quotas?",
            "Trace which team owns Redis-Cluster-EU whose eviction caused INC-408.",
            "What was ColQwen-Inference-GPU p99 latency in Q3 2026?",
        ]
        timings: list[float] = []
        for _ in range(max(1, options["iterations"])):
            for q in sample_queries:
                t0 = time.perf_counter()
                engine.query(q, strategy="auto", use_cache=False)
                timings.append((time.perf_counter() - t0) * 1000.0)

        timings.sort()
        rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        p50 = timings[len(timings) // 2]
        p95 = timings[min(len(timings) - 1, int(0.95 * (len(timings) - 1)))]
        self.stdout.write(
            json.dumps(
                {
                    "runs": len(timings),
                    "p50_ms": round(p50, 3),
                    "p95_ms": round(p95, 3),
                    "max_rss_mb": round(rss_kb / 1024.0, 2),
                    "stats": engine.stats(),
                },
                indent=2,
            )
        )
