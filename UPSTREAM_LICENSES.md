# Upstream Licenses & Integration Notes

This project references and adapts architectural patterns from three open-source repositories cloned into `upstream/` (excluded from version control via `.gitignore` and reproducible via `scripts/clone_upstreams.sh`). All three upstream projects are licensed under the **MIT License**.

## 1. VectifyAI / PageIndex
- **Repository:** https://github.com/VectifyAI/PageIndex
- **License:** MIT License (`Copyright (c) 2025 Vectify AI`)
- **Python Requirement:** `>=3.10`
- **Key Inspected Entrypoints:**
  - `pageindex/page_index_md.py` (`extract_nodes_from_markdown`, `extract_node_text_content`, `tree_thinning_for_index`, `build_tree_from_nodes`, `md_to_tree`)
  - `pageindex/page_index_classic.py` (PDF outline / ToC tree construction)
  - `pageindex/page_search.py` (`PageSearchClient`)
- **Runtime & Gap Notes:**
  - Upstream relies on OpenAI/LiteLLM (`openai>=2.45.0`, `litellm>=1.109.0`) or PageIndex Cloud API keys for LLM-guided node traversal and summary generation.
  - Upstream produces a clean hierarchical JSON tree (`node_id`, `title`, `level`, `line_num` / `page_index`, `nodes[]`), which solves flat-chunk structural loss.
  - **v1 Adaptation:** `src/retrieval_engine/adapters/tree_adapter.py` implements PageIndex-compatible markdown/PDF heading tree construction, hierarchical path breadcrumb tracking (`Section > Subsection`), tree thinning/coalescing, and local reasoned tree-beam navigation (with optional LLM reranking when `OPENAI_API_KEY` is configured).

## 2. HKUDS / LightRAG
- **Repository:** https://github.com/HKUDS/LightRAG
- **License:** MIT License (`Copyright (c) 2025 LightRAG Team`)
- **Python Requirement:** `>=3.11`
- **Key Inspected Entrypoints:**
  - `lightrag/lightrag.py` & `lightrag/base.py` (`QueryParam`, dual-level storage abstractions)
  - `lightrag/operate.py` (`kg_query`, `_get_node_data`, `_get_edge_data`, entity/relation extraction & merging)
- **Runtime & Gap Notes:**
  - Upstream uses `networkx`, `nano-vectordb`, `numpy`, and `tiktoken`, plus an LLM extractor during ingestion and dual-level retrieval (`local` entity neighborhood, `global` relation themes, `hybrid` fusion).
  - By itself, LightRAG operates over flat text chunks and requires external LLM/embedding endpoints; it does not preserve PageIndex hierarchical paths or visual page regions.
  - **v1 Adaptation:** `src/retrieval_engine/adapters/graph_adapter.py` builds a real `networkx.MultiDiGraph` dual-level knowledge graph (entities, typed attributes, section/page provenance, weighted relation edges) supporting `local` (1-2 hop entity neighborhood), `global` (relation-path / community traversal), and `hybrid` multi-hop path scoring—with deterministic structured + NLP entity/relation extraction locally and optional LLM extraction hooks.

## 3. Microsoft / multi-modal-rag-with-colpali
- **Repository:** https://github.com/microsoft/multi-modal-rag-with-colpali
- **License:** MIT License (`Copyright (c) 2025 Microsoft`)
- **Python Requirement:** `3.14` (per `modules/*/uv.lock`)
- **Key Inspected Entrypoints:**
  - `modules/document_processor/src/document_processor/page_processing.py` & `qdrant_index.py` (page image extraction and multi-vector indexing)
  - `modules/colpali_inference/src/colpali_inference/inference.py` & `models.py` (ColQwen3 multi-vector embeddings, row/column/hierarchical pooling)
  - `modules/agent/src/agent/document_retriever.py` (`DocumentRetriever`, two-stage prefetch/rerank + RRF fusion, page image citations)
- **Runtime & Gap Notes:**
  - Upstream targets Kubernetes + Azure Blob Storage + Qdrant + CUDA 12.9 vLLM sidecars (`torch==2.13.0`, `colpali-engine==0.3.18`, `vllm==0.32.0+cu129`).
  - On CPU-only developer/evaluation machines (like this environment without `nvidia-smi`), the GPU sidecar cannot run directly.
  - **v1 Adaptation:** `src/retrieval_engine/adapters/visual_adapter.py` implements page-level layout parsing & visual page rendering (generating PNG page thumbnails with Pillow for PDF/Markdown/structured pages, extracting tables, charts/figures, and multi-column visual regions with bounding boxes `bbox`), plus late-interaction MaxSim patch/row/column scoring locally on CPU and an optional HTTP hook (`COLPALI_INFERENCE_ENDPOINT` / `QDRANT_ENDPOINT`) matching upstream's contract.

## 4. OSU-NLP-Group / HippoRAG
- **Repository:** https://github.com/OSU-NLP-Group/HippoRAG
- **License:** MIT License (`Copyright (c) 2025 OSU Natural Language Processing`)
- **Key Inspected Entrypoints:**
  - `src/hipporag/HippoRAG.py` (`graph_search_with_fact_entities`, `rerank_facts`, `run_ppr`)
  - `src/hipporag/information_extraction/` & `src/hipporag/embedding_store.py`
- **Runtime & Gap Notes:**
  - Upstream relies on OpenAI / vLLM OpenIE triple extraction, `python-igraph` Personalized PageRank (`personalized_pagerank` with `damping=0.5`), and dense passage/fact vector stores.
  - **v1 Adaptation:** `src/retrieval_engine/adapters/hippo_adapter.py` implements HippoRAG's hippocampal associative memory graph over `NetworkX` (bipartite `entity <-> passage` links, OpenIE triple `entity <-> entity` edges, hub-dampened phrase linking `score / degree`, dense passage priors `passage_node_weight=0.05`, and Personalized PageRank `nx.pagerank` propagation) locally on CPU with zero required external API keys.
