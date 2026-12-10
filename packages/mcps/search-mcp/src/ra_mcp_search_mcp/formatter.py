"""
Plain text formatter for MCP/LLM output without any Rich markup.
"""

from ra_mcp_common.formatting import format_error_message, highlight_keyword_markdown, iiif_manifest_to_bildvisaren, page_id_to_number


class PlainTextFormatter:
    """Formatter that produces plain text without any Rich markup."""

    #: Number of documents the most recent format_search_results() call scanned before
    #: hitting the display limit. The caller reads this to bound the dedup state update.
    #: Declared here so a read before the first format_search_results() call yields 0
    #: instead of AttributeError.
    items_scanned: int = 0

    def highlight_search_keyword(self, text_content: str, search_keyword: str) -> str:
        """Highlight search keywords using markdown-style bold."""
        return highlight_keyword_markdown(text_content, search_keyword)

    def _iiif_manifest_to_bildvisaren(self, iiif_manifest_url: str) -> str:
        """Convert IIIF manifest URL to bildvisaren URL."""
        return iiif_manifest_to_bildvisaren(iiif_manifest_url)

    def format_error_message(self, error_message: str, error_suggestions: list[str] | None = None) -> str:
        """Format an error message with optional suggestions."""
        return format_error_message(error_message, error_suggestions)

    def format_no_results_message(self, search_result) -> str:
        """
        Generate appropriate message when no results are found.

        Args:
            search_result: SearchResult containing keyword, offset, and total_hits

        Returns:
            Formatted no results message
        """
        if search_result.offset > 0:
            return f"No more results found for '{search_result.keyword}' at offset {search_result.offset}. Total results: {search_result.total_hits}"
        return f"No results found for '{search_result.keyword}'. make sure to use \"\" "

    def _format_document_header(self, lines: list[str], document) -> None:
        """Emit ref_code, institution, date, and title lines for a document."""
        lines.append(f"📚 Document: {document.metadata.reference_code or document.id}")

        if document.metadata.archival_institution:
            institution = document.metadata.archival_institution[0].caption
            lines.append(f"🏛️  Institution: {institution}")

        if document.metadata.date:
            lines.append(f"📅 Date: {document.metadata.date}")

        title = document.get_title()
        title_display = title[:100] + "..." if len(title) > 100 else title
        lines.append(f"📄 Title: {title_display}")

    def _format_metadata_fields(self, lines: list[str], document) -> None:
        """Emit type, hierarchy, provenance, link, and IIIF lines for metadata-only documents."""
        if document.object_type:
            type_info = document.object_type
            if document.type:
                type_info += f" / {document.type}"
            lines.append(f"🏷️  Type: {type_info}")

        if document.metadata.hierarchy:
            hierarchy_parts = [h.caption for h in document.metadata.hierarchy[:3]]
            if hierarchy_parts:
                hierarchy_text = " → ".join(hierarchy_parts)
                if len(hierarchy_text) > 150:
                    hierarchy_text = hierarchy_text[:147] + "..."
                lines.append(f"📂 Context: {hierarchy_text}")

        if document.metadata.provenance:
            prov = document.metadata.provenance[0]
            prov_text = prov.caption
            if prov.date:
                prov_text += f" ({prov.date})"
            lines.append(f"👤 Creator: {prov_text}")

        if document.links and document.links.html:
            lines.append(f"🔗 Object page: {document.links.html}")

        if document.links and document.links.image:
            bildvisaren_url = self._iiif_manifest_to_bildvisaren(document.links.image[0])
            if bildvisaren_url:
                lines.append(f"🖼️  View Images: {bildvisaren_url}")
            else:
                lines.append(f"🖼️  IIIF: {document.links.image[0]}")

    def _format_document_snippets(self, lines: list[str], document, keyword: str) -> None:
        """Emit page numbers, hit counts, and first 3 snippets for a transcribed document."""
        page_numbers = sorted({page.id for snippet in document.transcribed_text.snippets for page in snippet.pages})
        trimmed_page_numbers = [str(page_id_to_number(pid)) for pid in page_numbers]

        doc_snippet_count = len(document.transcribed_text.snippets)
        total_hits = document.get_total_hits()
        hit_label = "hit" if doc_snippet_count == 1 else "hits"

        lines.append(f"📖 Pages with hits: {', '.join(trimmed_page_numbers)}")

        if total_hits > doc_snippet_count:
            lines.append(f"💡 {doc_snippet_count} {hit_label} shown ({total_hits} total)")
        else:
            lines.append(f"💡 {doc_snippet_count} {hit_label} found")

        for snippet in document.transcribed_text.snippets[:3]:
            snippet_text = self.highlight_search_keyword(snippet.text, keyword)
            if snippet.pages:
                page_id = snippet.pages[0].id
                lines.append(f"   Page {page_id}: {snippet_text}")

        if len(document.transcribed_text.snippets) > 3:
            lines.append(f"   ...and {len(document.transcribed_text.snippets) - 3} more pages with hits")

    def format_search_results(
        self,
        search_result,
        maximum_documents_to_display: int = 20,
        seen_pages: dict[str, list[int]] | None = None,
    ) -> str:
        """
        Format search results as plain text with emojis for MCP/LLM consumption.

        Args:
            search_result: SearchResult containing documents and metadata
            maximum_documents_to_display: Maximum number of documents to display
            seen_pages: Optional dict mapping reference_code to list of already-seen page numbers.
                        When provided, documents/snippets that were already shown are compacted or skipped.

        Returns:
            Formatted plain text search results
        """
        if not search_result.items:
            self.items_scanned = 0
            return self.format_no_results_message(search_result)

        lines = []
        snippet_count = search_result.count_snippets()
        skipped_count = 0
        displayed_count = 0
        items_scanned = 0

        # Show "100+" if we hit the max limit, indicating more are available
        document_count = len(search_result.items)
        if document_count >= search_result.limit:
            document_display = f"{document_count}+"
        else:
            document_display = str(document_count)

        # Different summary for metadata search vs transcribed search
        if snippet_count > 0:
            lines.append(f"Found {snippet_count} page-level hits across {document_display} volumes")
        else:
            lines.append(f"Found {document_display} volumes matching metadata")
        lines.append("")

        # Iterate all items — skipped (deduped) docs don't count against the display limit
        for idx, document in enumerate(search_result.items):
            if displayed_count >= maximum_documents_to_display:
                break
            items_scanned = idx + 1

            has_snippets = document.transcribed_text and document.transcribed_text.snippets
            if snippet_count > 0 and not has_snippets:
                continue

            # Match the key the dedup store is written under (_update_seen_search_state /
            # _extract_unique_documents both use `reference_code or id`); without the
            # fallback, records with a null reference_code never dedup and print "Document: None".
            ref_code = document.metadata.reference_code or document.id

            # --- Dedup logic ---
            if seen_pages is not None and ref_code in seen_pages:
                prev_page_nums = set(seen_pages.get(ref_code, []))

                if has_snippets:
                    new_snippets = [s for s in document.transcribed_text.snippets if any(page_id_to_number(p.id) not in prev_page_nums for p in s.pages)]
                    if not new_snippets:
                        skipped_count += 1
                        continue
                    lines.append(f"📚 Document: {ref_code} (previously shown — new pages only)")
                    self._format_compact_snippets(lines, new_snippets, search_result.keyword)
                    lines.append("")
                    displayed_count += 1
                    continue
                skipped_count += 1
                continue

            # --- Full rendering ---
            displayed_count += 1
            self._format_document_header(lines, document)

            if not has_snippets:
                self._format_metadata_fields(lines, document)

            if has_snippets:
                self._format_document_snippets(lines, document, search_result.keyword)

            lines.append("")

        if skipped_count > 0:
            lines.append(f"({skipped_count} previously shown document(s) omitted)")
            lines.append("")

        # Track how many items were scanned so the caller can limit state updates
        self.items_scanned = items_scanned

        total_remaining = len(search_result.items) - items_scanned
        if total_remaining > 0:
            lines.append(f"... and {total_remaining} more documents")

        lines.append("")
        lines.append("Tip: Use browse_document to read full pages of interesting results.")
        if any(line.startswith("🔗 Object page:") for line in lines):
            lines.append(
                "Tip: To show the user a unit (arkiv/serie/volym), open it in the chat with view_archive_object "
                "and its Object page link, instead of sending them the link."
            )

        return "\n".join(lines)

    def _format_compact_snippets(self, lines: list[str], snippets: list, keyword: str) -> None:
        """Render snippets compactly for a previously-seen document (new pages only)."""
        page_numbers = sorted({page.id for snippet in snippets for page in snippet.pages})
        trimmed = [str(page_id_to_number(pid)) for pid in page_numbers]
        lines.append(f"📖 New pages: {', '.join(trimmed)}")
        for snippet in snippets[:3]:
            snippet_text = self.highlight_search_keyword(snippet.text, keyword)
            if snippet.pages:
                page_id = snippet.pages[0].id
                lines.append(f"   Page {page_id}: {snippet_text}")
        if len(snippets) > 3:
            lines.append(f"   ...and {len(snippets) - 3} more pages with hits")
