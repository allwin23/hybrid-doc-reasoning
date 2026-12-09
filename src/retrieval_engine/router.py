"""
Adaptive query router selecting and weighting Tree (PageIndex), Graph (LightRAG),
and Visual-Layout (ColPali) retrieval strategies from query signals.
"""

from __future__ import annotations

import re

from retrieval_engine.models import RoutingDecision, StrategyName

_STRUCTURAL_RE = re.compile(
    r"\b(section|subsection|chapter|outline|hierarchy|overview|appendix|scope|phase|step|procedure|policy|heading|under which)\b",
    re.I,
)
_MULTI_HOP_RE = re.compile(
    r"\b(depend|depends|dependency|impact|impacts|affect|trace|chain|own|owns|owner|team|mitigat|caus|between|across|both|connect|downstream|upstream|route|routes)\b",
    re.I,
)
_VISUAL_RE = re.compile(
    r"\b(table|chart|graph|figure|plot|diagram|column|row|metric|p95|p99|latency|throughput|q1|q2|q3|q4|cost|revenue|margin|comparison|compare|matrix|benchmark|callout)\b",
    re.I,
)


class QueryRouter:
    """Classifies query intent and assigns normalized strategy weights."""

    def route(self, query: str, strategy_override: StrategyName = "auto") -> RoutingDecision:
        if strategy_override == "baseline":
            return RoutingDecision(
                query_intent="baseline",
                weights={"tree": 0.0, "graph": 0.0, "visual": 0.0, "baseline": 1.0},
                active_strategies=["baseline"],
                reasons=["Explicit baseline flat-chunk mode requested."],
            )
        if strategy_override in ("tree", "graph", "visual"):
            intent_map = {
                "tree": "structural",
                "graph": "multi_hop",
                "visual": "visual_layout",
            }
            return RoutingDecision(
                query_intent=intent_map[strategy_override],  # type: ignore[arg-type]
                weights={
                    "tree": 1.0 if strategy_override == "tree" else 0.0,
                    "graph": 1.0 if strategy_override == "graph" else 0.0,
                    "visual": 1.0 if strategy_override == "visual" else 0.0,
                },
                active_strategies=[strategy_override],
                reasons=[f"Explicit single-adapter override: {strategy_override}."],
            )

        struct_hits = _STRUCTURAL_RE.findall(query)
        hop_hits = _MULTI_HOP_RE.findall(query)
        vis_hits = _VISUAL_RE.findall(query)

        # Base priors keep all three paradigms active in hybrid mode while amplifying dominant signals
        raw_tree = 0.28 + 0.16 * min(3, len(struct_hits))
        raw_graph = 0.28 + 0.18 * min(3, len(hop_hits))
        raw_visual = 0.26 + 0.18 * min(3, len(vis_hits))

        reasons: list[str] = []
        if struct_hits:
            reasons.append(f"Structural cues matched ({', '.join(dict.fromkeys(h.lower() for h in struct_hits))}) -> boosted Tree/PageIndex.")
        if hop_hits:
            reasons.append(f"Multi-hop relational cues matched ({', '.join(dict.fromkeys(h.lower() for h in hop_hits))}) -> boosted Graph/LightRAG.")
        if vis_hits:
            reasons.append(f"Visual/tabular cues matched ({', '.join(dict.fromkeys(h.lower() for h in vis_hits))}) -> boosted Visual/ColPali.")
        if not reasons:
            reasons.append("Balanced hybrid weights assigned across Tree, Graph, and Visual adapters.")

        total = raw_tree + raw_graph + raw_visual
        weights = {
            "tree": round(raw_tree / total, 4),
            "graph": round(raw_graph / total, 4),
            "visual": round(raw_visual / total, 4),
        }

        if strategy_override == "hybrid":
            intent = "hybrid"
        else:
            max_key = max(weights, key=weights.get)  # type: ignore[arg-type]
            second_val = sorted(weights.values(), reverse=True)[1]
            if weights[max_key] - second_val < 0.08:
                intent = "hybrid"
            elif max_key == "tree":
                intent = "structural"
            elif max_key == "graph":
                intent = "multi_hop"
            else:
                intent = "visual_layout"

        return RoutingDecision(
            query_intent=intent,  # type: ignore[arg-type]
            weights=weights,
            active_strategies=["tree", "graph", "visual"],
            reasons=reasons,
        )
