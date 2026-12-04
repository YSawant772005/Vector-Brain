/**
 * Formatting and safe markdown rendering utilities for Vector-Brain.
 */

const HTML_ESCAPE_MAP = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

/**
 * Escapes HTML special characters to prevent XSS before formatting.
 * @param {string} value
 * @returns {string}
 */
export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => HTML_ESCAPE_MAP[char]);
}

/**
 * Formats byte size into human-readable units (e.g., "4.2 MB").
 * @param {number} bytes
 * @returns {string}
 */
export function formatBytes(bytes) {
  const num = Number(bytes);
  if (!Number.isFinite(num) || num <= 0) return '0 B';
  if (num < 1024) return `${Math.round(num)} B`;
  const kb = num / 1024;
  if (kb < 1024) return `${kb.toFixed(kb >= 100 ? 0 : 1)} KB`;
  const mb = kb / 1024;
  if (mb < 1024) return `${mb.toFixed(mb >= 100 ? 0 : 1)} MB`;
  const gb = mb / 1024;
  return `${gb.toFixed(2)} GB`;
}

/**
 * Formats document page count and file size metadata.
 * @param {{ page_count?: number, pageCount?: number, file_size?: number, fileSize?: number }} doc
 * @returns {string}
 */
export function formatDocumentMetadata(doc) {
  const pages = Number(doc?.page_count ?? doc?.pageCount ?? 0);
  const size = formatBytes(doc?.file_size ?? doc?.fileSize ?? 0);
  if (pages > 0) {
    const pageLabel = pages === 1 ? '1 page' : `${pages} pages`;
    return `${pageLabel} • ${size}`;
  }
  return size;
}

/**
 * Formats milliseconds into readable latency badge string.
 * @param {number | null | undefined} ms
 * @returns {string}
 */
export function formatDurationMs(ms) {
  const value = Number(ms);
  if (!Number.isFinite(value) || value < 0) return '';
  if (value < 1000) return `${Math.round(value)} ms`;
  return `${(value / 1000).toFixed(2)} s`;
}

/**
 * Formats inline markdown (bold, italic, inline code, citation chips) on already-escaped text.
 * @param {string} escapedLine
 * @returns {string}
 */
function formatInline(escapedLine) {
  const codeTokens = [];
  let text = escapedLine.replace(/`([^`]+)`/g, (_, code) => {
    const idx = codeTokens.length;
    codeTokens.push(`<code class="md-inline-code">${code}</code>`);
    return `\u0000CODE${idx}\u0000`;
  });

  text = text
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*]+)\*(?!\*)/g, '$1<em>$2</em>')
    .replace(
      /\[([^\[\]]+,\s*p\.\s*\d+|Source:[^\[\]]+)\]/g,
      (_, cite) => `<span class="md-inline-cite">[${cite}]</span>`,
    );

  return text.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => codeTokens[Number(idx)] ?? '');
}

/**
 * Converts plain or markdown-formatted LLM text into sanitized HTML.
 * Escapes all HTML entities first so raw HTML tags cannot execute.
 * @param {string} rawText
 * @returns {string}
 */
export function renderSafeMarkdown(rawText) {
  const escaped = escapeHtml(rawText).replace(/\r\n?/g, '\n');
  if (!escaped.trim()) return '';

  // Extract fenced code blocks before processing line-level markdown
  const codeBlocks = [];
  const withPlaceholders = escaped.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = codeBlocks.length;
    const langAttr = lang ? ` data-lang="${lang}"` : '';
    codeBlocks.push(`<pre class="md-code-block"${langAttr}><code>${code.replace(/\n$/, '')}</code></pre>`);
    return `\n\u0000BLOCK${idx}\u0000\n`;
  });

  const lines = withPlaceholders.split('\n');
  const htmlParts = [];
  let listType = null;
  let paragraphLines = [];

  const flushParagraph = () => {
    if (!paragraphLines.length) return;
    htmlParts.push(`<p>${paragraphLines.map(formatInline).join('<br />')}</p>`);
    paragraphLines = [];
  };

  const closeList = () => {
    if (!listType) return;
    htmlParts.push(`</${listType}>`);
    listType = null;
  };

  for (const line of lines) {
    const trimmed = line.trim();

    const blockMatch = trimmed.match(/^\u0000BLOCK(\d+)\u0000$/);
    if (blockMatch) {
      flushParagraph();
      closeList();
      htmlParts.push(codeBlocks[Number(blockMatch[1])] ?? '');
      continue;
    }

    if (!trimmed) {
      flushParagraph();
      closeList();
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      flushParagraph();
      closeList();
      const level = Math.min(headingMatch[1].length + 1, 5);
      htmlParts.push(`<h${level} class="md-heading">${formatInline(headingMatch[2])}</h${level}>`);
      continue;
    }

    const ulMatch = trimmed.match(/^[-*•]\s+(.+)$/);
    if (ulMatch) {
      flushParagraph();
      if (listType !== 'ul') {
        closeList();
        listType = 'ul';
        htmlParts.push('<ul class="md-list">');
      }
      htmlParts.push(`<li>${formatInline(ulMatch[1])}</li>`);
      continue;
    }

    const olMatch = trimmed.match(/^\d+[.)]\s+(.+)$/);
    if (olMatch) {
      flushParagraph();
      if (listType !== 'ol') {
        closeList();
        listType = 'ol';
        htmlParts.push('<ol class="md-list">');
      }
      htmlParts.push(`<li>${formatInline(olMatch[1])}</li>`);
      continue;
    }

    closeList();
    paragraphLines.push(trimmed);
  }

  flushParagraph();
  closeList();

  return htmlParts.join('');
}
