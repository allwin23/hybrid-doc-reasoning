"""Retrieval adapters implementing PageIndex, LightRAG, ColPali, and baseline patterns."""

from retrieval_engine.adapters.base import BaselineChunkRetriever, BaseRetrieverAdapter
from retrieval_engine.adapters.graph_adapter import GraphRetrieverAdapter
from retrieval_engine.adapters.hippo_adapter import HippoRAGRetrieverAdapter
from retrieval_engine.adapters.tree_adapter import TreeRetrieverAdapter
from retrieval_engine.adapters.visual_adapter import VisualRetrieverAdapter

__all__ = [
    "BaseRetrieverAdapter",
    "BaselineChunkRetriever",
    "TreeRetrieverAdapter",
    "GraphRetrieverAdapter",
    "HippoRAGRetrieverAdapter",
    "VisualRetrieverAdapter",
]
