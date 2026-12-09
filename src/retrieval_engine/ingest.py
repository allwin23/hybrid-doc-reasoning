"""
Unified multi-format document ingestion pipeline (JSON, Markdown, PDF).

Generates synchronized PageIndex tree structures, LightRAG entities/edges,
and ColPali visual-layout regions + rendered PNG page thumbnails with region overlays.
"""

from __future__ import annotations

import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
from pypdf import PdfReader

from retrieval_engine.adapters.graph_adapter import extract_graph_from_text
from retrieval_engine.adapters.tree_adapter import build_markdown_tree, iter_tree_nodes
from retrieval_engine.models import (
    DocumentRecord,
    GraphEdge,
    GraphEntity,
    PageContent,
    VisualRegion,
)

_PAGE_MARKER_RE = re.compile(r"<!--\s*page:\s*(\d+)\s*-->", re.I)
_CHART_BLOCK_RE = re.compile(r"```chart\s*\n(.*?)```", re.DOTALL | re.I)


def ingest_file(path: str | Path, pages_dir: Path | None = None, collection: str = "default") -> DocumentRecord:
    """Ingest a `.json`, `.md`, `.txt`, or `.pdf` document into a unified DocumentRecord."""
    src = Path(path)
    suffix = src.suffix.lower()
    if suffix == ".json":
        doc = _ingest_structured_json(src)
    elif suffix in (".md", ".markdown", ".txt"):
        doc = _ingest_markdown(src)
    elif suffix in (".html", ".htm"):
        doc = _ingest_html(src)
    elif suffix == ".pdf":
        doc = _ingest_pdf(src)
    else:
        raise ValueError(f"Unsupported document format: {suffix}")

    doc.collection = collection or "default"
    doc.content_sha256 = hashlib.sha256(src.read_bytes()).hexdigest()
    if pages_dir is not None:
        pages_dir.mkdir(parents=True, exist_ok=True)
        _render_document_pages(doc, pages_dir)
    return doc


def _ingest_structured_json(src: Path) -> DocumentRecord:
    try:
        payload: Any = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON document `{src.name}`: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"Structured JSON document `{src.name}` must be a JSON object.")
    doc_id = str(payload.get("doc_id") or src.stem)
    title = str(payload.get("title") or doc_id)

    pages: list[PageContent] = []
    md_pages: list[tuple[int, str]] = []
    visual_regions: list[VisualRegion] = []
    entities: list[GraphEntity] = []
    edges: list[GraphEdge] = []

    raw_pages = payload.get("pages", [])
    for idx, p in enumerate(raw_pages, start=1):
        p_num = int(p.get("page_number", idx))
        layout_mode = p.get("layout_mode", "single_column")
        sections_text: list[str] = []

        for sec in p.get("sections", []):
            lvl = int(sec.get("level", 1))
            sec_title = str(sec.get("title", "Section"))
            sec_body = str(sec.get("text", "")).strip()
            prefix = "#" * max(1, min(6, lvl))
            sections_text.append(f"{prefix} {sec_title}\n{sec_body}")

        # Include flattened table/chart text inside page raw_text for fair baseline comparison
        region_texts: list[str] = []
        for r_idx, reg in enumerate(p.get("visual_regions", []), start=1):
            region_id = str(reg.get("region_id") or f"{doc_id}-p{p_num}-r{r_idx}")
            reg_type = reg.get("region_type", "table")
            reg_title = str(reg.get("title", f"Visual Region {r_idx}"))
            headers = [str(h) for h in reg.get("headers", [])]
            rows = [[str(c) for c in row] for row in reg.get("rows", [])]
            series = reg.get("series", {})
            raw_rtext = str(reg.get("raw_text", ""))
            bbox = [float(x) for x in reg.get("bbox", [0.06, 0.14 + 0.25 * (r_idx - 1), 0.94, 0.36 + 0.25 * (r_idx - 1)])]

            vr = VisualRegion(
                region_id=region_id,
                doc_id=doc_id,
                page_number=p_num,
                region_type=reg_type,
                title=reg_title,
                bbox=bbox,
                headers=headers,
                rows=rows,
                series=series,
                raw_text=raw_rtext,
            )
            visual_regions.append(vr)

            # Build flattened text that simulates OCR scraping across columns/tables
            flat_parts = [reg_title]
            if headers:
                flat_parts.append(" ".join(headers))
            for row in rows:
                flat_parts.append(" ".join(row))
            for s_name, pts in series.items():
                if isinstance(pts, dict):
                    flat_parts.append(f"{s_name} " + " ".join(f"{k} {v}" for k, v in pts.items()))
            if raw_rtext:
                flat_parts.append(raw_rtext)
            region_texts.append(" ".join(flat_parts))

        page_md = "\n\n".join(sections_text)
        md_pages.append((p_num, page_md))
        full_raw = "\n\n".join(sections_text + region_texts).strip()
        pages.append(
            PageContent(
                page_number=p_num,
                raw_text=full_raw,
                layout_mode=layout_mode,
            )
        )

    tree = build_markdown_tree(doc_id, md_pages)
    _attach_section_ids_to_pages(tree, pages)

    # Load explicit entities & edges if provided, plus extract from section prose
    for ent in payload.get("entities", []):
        entities.append(
            GraphEntity(
                entity_id=str(ent.get("entity_id") or f"{doc_id}:ent:{len(entities)+1}"),
                name=str(ent["name"]),
                entity_type=str(ent.get("entity_type", "Component")),
                description=str(ent.get("description", "")),
                doc_id=doc_id,
                page_number=int(ent.get("page_number", 1)),
                section_id=str(ent.get("section_id", "")),
                section_breadcrumb=str(ent.get("section_breadcrumb", "")),
            )
        )
    for ed in payload.get("edges", []):
        edges.append(
            GraphEdge(
                source=str(ed["source"]),
                target=str(ed["target"]),
                relation=str(ed.get("relation", "RELATED_TO")),
                weight=float(ed.get("weight", 1.0)),
                evidence=str(ed.get("evidence", "")),
                doc_id=doc_id,
                page_number=int(ed.get("page_number", 1)),
                section_id=str(ed.get("section_id", "")),
            )
        )

    for node in iter_tree_nodes(tree):
        if node.text:
            ext_ents, ext_edges = extract_graph_from_text(
                doc_id, node.page_start, node.node_id, node.breadcrumb, node.text
            )
            entities.extend(ext_ents)
            edges.extend(ext_edges)

    t_ents, t_edges = _extract_graph_from_visual_tables(doc_id, visual_regions)
    entities.extend(t_ents)
    edges.extend(t_edges)

    return DocumentRecord(
        doc_id=doc_id,
        title=title,
        source_path=str(src),
        doc_type="structured_json",
        page_count=len(pages),
        pages=pages,
        tree=tree,
        visual_regions=visual_regions,
        entities=entities,
        edges=edges,
    )


def _ingest_markdown(src: Path) -> DocumentRecord:
    text = src.read_text(encoding="utf-8")
    doc_id = src.stem
    first_h1 = re.search(r"^#\s+(.+)$", text, re.M)
    title = first_h1.group(1).strip() if first_h1 else doc_id

    page_chunks = _split_markdown_pages(text)
    pages: list[PageContent] = []
    visual_regions: list[VisualRegion] = []

    for p_num, p_text in page_chunks:
        has_table = "|" in p_text and "---" in p_text
        has_chart = "```chart" in p_text.lower()
        layout_mode = "mixed_visual" if (has_table or has_chart) else "single_column"
        pages.append(PageContent(page_number=p_num, raw_text=p_text, layout_mode=layout_mode))
        visual_regions.extend(_extract_markdown_visuals(doc_id, p_num, p_text))

    tree = build_markdown_tree(doc_id, page_chunks)
    _attach_section_ids_to_pages(tree, pages)

    entities: list[GraphEntity] = []
    edges: list[GraphEdge] = []
    for node in iter_tree_nodes(tree):
        if node.text:
            ext_ents, ext_edges = extract_graph_from_text(
                doc_id, node.page_start, node.node_id, node.breadcrumb, node.text
            )
            entities.extend(ext_ents)
            edges.extend(ext_edges)

    t_ents, t_edges = _extract_graph_from_visual_tables(doc_id, visual_regions)
    entities.extend(t_ents)
    edges.extend(t_edges)

    return DocumentRecord(
        doc_id=doc_id,
        title=title,
        source_path=str(src),
        doc_type="markdown",
        page_count=len(pages),
        pages=pages,
        tree=tree,
        visual_regions=visual_regions,
        entities=entities,
        edges=edges,
    )


class _StructuredHTMLParser(HTMLParser):
    """Extract clean headings, prose, and HTML tables while ignoring script/style tags."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_heading: int | None = None
        self._in_title = False
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._is_header_cell = False
        self._heading_buf: list[str] = []
        self._title_buf: list[str] = []
        self._cell_buf: list[str] = []
        self._current_table_headers: list[str] = []
        self._current_table_rows: list[list[str]] = []
        self._current_row: list[str] = []
        self.doc_title: str = ""
        self.md_lines: list[str] = []
        self.tables: list[tuple[list[str], list[list[str]]]] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6") and self._skip_depth == 0:
            self._in_heading = int(t[1])
            self._heading_buf = []
        elif t == "table" and self._skip_depth == 0:
            self._in_table = True
            self._current_table_headers = []
            self._current_table_rows = []
        elif t == "tr" and self._in_table:
            self._in_row = True
            self._current_row = []
        elif t in ("th", "td") and self._in_row:
            self._in_cell = True
            self._is_header_cell = t == "th"
            self._cell_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False
            self.doc_title = " ".join("".join(self._title_buf).split())
        elif self._in_heading and t == f"h{self._in_heading}":
            heading_txt = " ".join("".join(self._heading_buf).split())
            if heading_txt:
                self.md_lines.append(f"{'#' * self._in_heading} {heading_txt}")
            self._in_heading = None
        elif t in ("th", "td") and self._in_cell:
            cell_txt = " ".join("".join(self._cell_buf).split())
            self._current_row.append(cell_txt)
            self._in_cell = False
        elif t == "tr" and self._in_row:
            if any(self._current_row):
                if self._is_header_cell and not self._current_table_headers:
                    self._current_table_headers = list(self._current_row)
                else:
                    self._current_table_rows.append(list(self._current_row))
            self._in_row = False
        elif t == "table" and self._in_table:
            if self._current_table_headers or self._current_table_rows:
                if not self._current_table_headers and self._current_table_rows:
                    self._current_table_headers = self._current_table_rows.pop(0)
                self.tables.append((self._current_table_headers, self._current_table_rows))
            self._in_table = False
        elif t in ("p", "li", "div", "section") and self._skip_depth == 0:
            self.md_lines.append("")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self._title_buf.append(data)
        elif self._in_heading is not None:
            self._heading_buf.append(data)
        elif self._in_cell:
            self._cell_buf.append(data)
        else:
            cleaned = " ".join(data.split())
            if cleaned:
                self.md_lines.append(cleaned)


def _ingest_html(src: Path) -> DocumentRecord:
    raw_html = src.read_text(encoding="utf-8")
    parser = _StructuredHTMLParser()
    parser.feed(raw_html)
    parser.close()

    doc_id = src.stem
    md_text = "\n".join(parser.md_lines).strip()
    title = parser.doc_title or doc_id
    page_chunks = [(1, md_text)]
    visual_regions: list[VisualRegion] = []

    for t_idx, (headers, rows) in enumerate(parser.tables, start=1):
        visual_regions.append(
            VisualRegion(
                region_id=f"{doc_id}-p1-html-table-{t_idx}",
                doc_id=doc_id,
                page_number=1,
                region_type="table",
                title=f"HTML Table {t_idx}",
                bbox=[0.06, min(0.75, 0.18 + 0.22 * (t_idx - 1)), 0.94, min(0.95, 0.38 + 0.22 * (t_idx - 1))],
                headers=headers,
                rows=rows,
            )
        )

    flat_table_text = " ".join(
        " ".join(vr.headers + [c for row in vr.rows for c in row]) for vr in visual_regions
    )
    pages = [
        PageContent(
            page_number=1,
            raw_text=f"{md_text}\n\n{flat_table_text}".strip(),
            layout_mode="mixed_visual" if visual_regions else "single_column",
        )
    ]
    tree = build_markdown_tree(doc_id, page_chunks)
    _attach_section_ids_to_pages(tree, pages)

    entities: list[GraphEntity] = []
    edges: list[GraphEdge] = []
    for node in iter_tree_nodes(tree):
        if node.text:
            ext_ents, ext_edges = extract_graph_from_text(
                doc_id, node.page_start, node.node_id, node.breadcrumb, node.text
            )
            entities.extend(ext_ents)
            edges.extend(ext_edges)
    t_ents, t_edges = _extract_graph_from_visual_tables(doc_id, visual_regions)
    entities.extend(t_ents)
    edges.extend(t_edges)

    return DocumentRecord(
        doc_id=doc_id,
        title=title,
        source_path=str(src),
        doc_type="html",
        page_count=1,
        pages=pages,
        tree=tree,
        visual_regions=visual_regions,
        entities=entities,
        edges=edges,
    )


def _ingest_pdf(src: Path) -> DocumentRecord:
    reader = PdfReader(str(src))
    doc_id = src.stem
    title = (reader.metadata.title if reader.metadata and reader.metadata.title else None) or doc_id

    page_chunks: list[tuple[int, str]] = []
    pages: list[PageContent] = []
    visual_regions: list[VisualRegion] = []

    for idx, page in enumerate(reader.pages, start=1):
        raw_text = (page.extract_text() or "").strip()
        md_like = _promote_pdf_headings(raw_text)
        page_chunks.append((idx, md_like))
        pages.append(PageContent(page_number=idx, raw_text=raw_text, layout_mode="single_column"))
        # Heuristic table detection for whitespace-aligned PDF rows
        table_lines = [ln for ln in raw_text.splitlines() if re.search(r"\S+\s{2,}\S+\s{2,}\S+", ln)]
        if len(table_lines) >= 2:
            headers = re.split(r"\s{2,}", table_lines[0].strip())
            rows = [re.split(r"\s{2,}", ln.strip()) for ln in table_lines[1:8]]
            visual_regions.append(
                VisualRegion(
                    region_id=f"{doc_id}-p{idx}-pdf-table-1",
                    doc_id=doc_id,
                    page_number=idx,
                    region_type="table",
                    title=f"Extracted PDF Table (Page {idx})",
                    bbox=[0.06, 0.25, 0.94, 0.72],
                    headers=headers,
                    rows=rows,
                    raw_text="\n".join(table_lines),
                )
            )

    tree = build_markdown_tree(doc_id, page_chunks)
    _attach_section_ids_to_pages(tree, pages)

    entities: list[GraphEntity] = []
    edges: list[GraphEdge] = []
    for node in iter_tree_nodes(tree):
        if node.text:
            ext_ents, ext_edges = extract_graph_from_text(
                doc_id, node.page_start, node.node_id, node.breadcrumb, node.text
            )
            entities.extend(ext_ents)
            edges.extend(ext_edges)

    t_ents, t_edges = _extract_graph_from_visual_tables(doc_id, visual_regions)
    entities.extend(t_ents)
    edges.extend(t_edges)

    return DocumentRecord(
        doc_id=doc_id,
        title=title,
        source_path=str(src),
        doc_type="pdf",
        page_count=len(pages),
        pages=pages,
        tree=tree,
        visual_regions=visual_regions,
        entities=entities,
        edges=edges,
    )


def _promote_pdf_headings(raw_text: str) -> str:
    out: list[str] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z].{2,70}$", stripped):
            depth = stripped.split()[0].rstrip(".").count(".") + 1
            out.append(f"{'#' * min(4, depth)} {stripped}")
        else:
            out.append(line)
    return "\n".join(out)


def _split_markdown_pages(text: str) -> list[tuple[int, str]]:
    matches = list(_PAGE_MARKER_RE.finditer(text))
    if not matches:
        return [(1, text)]
    pages: list[tuple[int, str]] = []
    for idx, m in enumerate(matches):
        p_num = int(m.group(1))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        pages.append((p_num, text[start:end].strip()))
    return pages


def _extract_markdown_visuals(doc_id: str, page_num: int, page_text: str) -> list[VisualRegion]:
    regions: list[VisualRegion] = []
    lines = page_text.splitlines()
    i = 0
    table_idx = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1].strip()):
            table_idx += 1
            headers = [c.strip() for c in line.strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows.append(row)
                i += 1
            regions.append(
                VisualRegion(
                    region_id=f"{doc_id}-p{page_num}-table-{table_idx}",
                    doc_id=doc_id,
                    page_number=page_num,
                    region_type="table",
                    title=f"Table {table_idx} (Page {page_num})",
                    bbox=[0.06, 0.18 + 0.25 * (table_idx - 1), 0.94, 0.40 + 0.25 * (table_idx - 1)],
                    headers=headers,
                    rows=rows,
                )
            )
            continue
        i += 1

    for c_idx, match in enumerate(_CHART_BLOCK_RE.finditer(page_text), start=1):
        try:
            chart_obj = json.loads(match.group(1))
        except json.JSONDecodeError:
            chart_obj = {"raw": match.group(1).strip()}
        regions.append(
            VisualRegion(
                region_id=f"{doc_id}-p{page_num}-chart-{c_idx}",
                doc_id=doc_id,
                page_number=page_num,
                region_type="chart",
                title=str(chart_obj.get("title", f"Chart {c_idx} (Page {page_num})")),
                bbox=[0.08, 0.48, 0.92, 0.85],
                series=chart_obj.get("series", {}),
                raw_text=str(chart_obj.get("caption", "")),
            )
        )
    return regions


def _extract_graph_from_visual_tables(
    doc_id: str, visual_regions: list[VisualRegion]
) -> tuple[list[GraphEntity], list[GraphEdge]]:
    """Link named entities across table rows into the KG with exact table-region provenance."""
    entities: list[GraphEntity] = []
    edges: list[GraphEdge] = []
    seen_ent: set[str] = set()
    for vr in visual_regions:
        if vr.region_type != "table" or not vr.rows:
            continue
        for row in vr.rows:
            ent_cells = [
                c.strip()
                for c in row
                if c.strip() and re.match(r"^[A-Z][A-Za-z0-9._-]+(?:[-_][A-Za-z0-9._-]+)+$", c.strip())
            ]
            for cell in ent_cells:
                if cell not in seen_ent:
                    seen_ent.add(cell)
                    entities.append(
                        GraphEntity(
                            entity_id=f"{doc_id}:tbl-ent:{cell.lower()}",
                            name=cell,
                            entity_type="TableEntity",
                            description=f"{vr.title}: {' | '.join(row)}",
                            doc_id=doc_id,
                            page_number=vr.page_number,
                            section_id="",
                            section_breadcrumb=f"Page {vr.page_number} > {vr.title}",
                        )
                    )
            if len(ent_cells) >= 2:
                src = ent_cells[0]
                for tgt in ent_cells[1:]:
                    if src != tgt:
                        edges.append(
                            GraphEdge(
                                source=src,
                                target=tgt,
                                relation="TABLE_LINK",
                                weight=1.1,
                                evidence=f"{vr.title}: {' | '.join(row)}",
                                doc_id=doc_id,
                                page_number=vr.page_number,
                                section_id="",
                            )
                        )
    return entities, edges


def _attach_section_ids_to_pages(tree, pages: list[PageContent]) -> None:
    page_map = {p.page_number: p for p in pages}
    for node in iter_tree_nodes(tree):
        for p_num in range(node.page_start, node.page_end + 1):
            if p_num in page_map and node.node_id not in page_map[p_num].section_ids:
                page_map[p_num].section_ids.append(node.node_id)


def _render_document_pages(doc: DocumentRecord, pages_dir: Path) -> None:
    """Render lightweight PNG page previews with visual-region bounding-box overlays."""
    width, height = 680, 880
    region_colors = {
        "table": (56, 189, 248),
        "chart": (251, 191, 36),
        "multi_column": (167, 139, 250),
        "figure": (52, 211, 153),
        "text_block": (148, 163, 184),
    }
    regions_by_page: dict[int, list[VisualRegion]] = {}
    for vr in doc.visual_regions:
        regions_by_page.setdefault(vr.page_number, []).append(vr)

    for page in doc.pages:
        img = Image.new("RGB", (width, height), color=(15, 23, 42))
        draw = ImageDraw.Draw(img)
        draw.rectangle([16, 16, width - 16, height - 16], outline=(51, 65, 85), width=2)
        header = f"{doc.title[:54]} | Page {page.page_number}/{doc.page_count}"
        draw.text((32, 28), header, fill=(226, 232, 240))
        draw.line([(32, 52), (width - 32, 52)], fill=(51, 65, 85), width=1)

        y_cursor = 68
        for line in page.raw_text.splitlines()[:22]:
            clipped = line[:82]
            if clipped.strip():
                draw.text((32, y_cursor), clipped, fill=(148, 163, 184))
            y_cursor += 18

        for vr in regions_by_page.get(page.page_number, []):
            raw_box = vr.bbox if len(vr.bbox) == 4 else [0.05, 0.15, 0.95, 0.45]
            x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in raw_box]
            if x1 <= x0:
                x0, x1 = min(x0, x1), min(1.0, max(x0, x1) + 0.05)
            if y1 <= y0:
                y0, y1 = min(y0, y1), min(1.0, max(y0, y1) + 0.05)
            box = [int(x0 * width), int(y0 * height), int(x1 * width), int(y1 * height)]
            color = region_colors.get(vr.region_type, (56, 189, 248))
            draw.rectangle(box, outline=color, width=3)
            draw.rectangle([box[0], max(54, box[1] - 18), min(width - 20, box[0] + 240), box[1]], fill=color)
            draw.text((box[0] + 6, max(56, box[1] - 16)), f"{vr.region_type}: {vr.title[:26]}", fill=(15, 23, 42))
            vr.image_path = str(pages_dir / f"{doc.doc_id}_p{page.page_number}.png")

        out_path = pages_dir / f"{doc.doc_id}_p{page.page_number}.png"
        img.save(out_path, format="PNG")
        page.image_path = str(out_path)
