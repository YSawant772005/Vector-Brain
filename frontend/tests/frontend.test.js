import test from 'node:test';
import assert from 'node:assert/strict';

import { consumeSseChunk, parseSseBlock, streamChat } from '../src/services/api.js';
import {
  formatBytes,
  formatDocumentMetadata,
  formatDurationMs,
  renderSafeMarkdown,
} from '../src/utils/formatters.js';

test('parseSseBlock parses event name and JSON payload', () => {
  const block = 'event: token\ndata: {"token":"Hello "}';
  assert.deepEqual(parseSseBlock(block), {
    event: 'token',
    data: { token: 'Hello ' },
  });
});

test('consumeSseChunk handles partial SSE frames split across chunks', () => {
  const state = { buffer: '' };

  const chunk1 = 'event: sources\ndata: {"sources":[{"filename":"a.pdf","page_number":3}]';
  assert.deepEqual(consumeSseChunk(state, chunk1), []);

  const chunk2 = ',"retrieval_ms":12.4}\r\n\r\nevent: token\r\ndata: {"token":"Hi"}\r\n\r\nevent: do';
  const events2 = consumeSseChunk(state, chunk2);
  assert.equal(events2.length, 2);
  assert.equal(events2[0].event, 'sources');
  assert.equal(events2[0].data.retrieval_ms, 12.4);
  assert.equal(events2[1].event, 'token');
  assert.equal(events2[1].data.token, 'Hi');

  const chunk3 = 'ne\ndata: {"latency_ms":380}';
  assert.deepEqual(consumeSseChunk(state, chunk3, false), []);

  const flushed = consumeSseChunk(state, '', true);
  assert.deepEqual(flushed, [{ event: 'done', data: { latency_ms: 380 } }]);
});

test('streamChat streams sources, tokens, and done across partial byte boundaries', async () => {
  const originalFetch = globalThis.fetch;
  const encoder = new TextEncoder();
  const byteChunks = [
    encoder.encode('event: sources\ndata: {"sources":[{"chunk_id":1,"filename":"Notes.pdf","page_number":2,"similarity":0.91,"content":"Excerpt"}]'),
    encoder.encode(',"retrieval_ms":18}\n\nevent: token\ndata: {"token":"Quantum "}\n\n'),
    encoder.encode('event: token\ndata: {"token":"mechanics"}\n\nevent: done\ndata: {"retrieval_ms":18,"latency_ms":412}\n\n'),
  ];

  let capturedRequest = null;
  globalThis.fetch = async (url, init) => {
    capturedRequest = { url, init };
    let idx = 0;
    const stream = new ReadableStream({
      pull(controller) {
        if (idx < byteChunks.length) {
          controller.enqueue(byteChunks[idx++]);
        } else {
          controller.close();
        }
      },
    });
    return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
  };

  try {
    let sourcesPayload = null;
    let tokens = '';
    let donePayload = null;
    let errorSeen = null;

    await streamChat(
      { question: 'What is quantum mechanics?', allDocs: false, documentIds: [7], topK: 5 },
      {
        onSources: (p) => {
          sourcesPayload = p;
        },
        onToken: (t) => {
          tokens += t;
        },
        onDone: (d) => {
          donePayload = d;
        },
        onError: (e) => {
          errorSeen = e;
        },
      },
    );

    assert.equal(errorSeen, null);
    assert.equal(capturedRequest.url, '/api/chat');
    assert.deepEqual(JSON.parse(capturedRequest.init.body), {
      question: 'What is quantum mechanics?',
      allDocs: false,
      documentIds: [7],
      topK: 5,
      stream: true,
    });
    assert.equal(sourcesPayload.sources.length, 1);
    assert.equal(sourcesPayload.retrieval_ms, 18);
    assert.equal(tokens, 'Quantum mechanics');
    assert.deepEqual(donePayload, { retrieval_ms: 18, latency_ms: 412 });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('renderSafeMarkdown escapes XSS payloads while rendering markdown and citations', () => {
  const unsafe =
    '## Summary\n- **Newton**: `F = ma` [Physics_Textbook.pdf, p. 45]\n<script>alert("xss")</script>';
  const html = renderSafeMarkdown(unsafe);

  assert.equal(html.includes('<script>'), false);
  assert.equal(html.includes('&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;'), true);
  assert.equal(html.includes('<strong>Newton</strong>'), true);
  assert.equal(html.includes('<code class="md-inline-code">F = ma</code>'), true);
  assert.equal(
    html.includes('<span class="md-inline-cite">[Physics_Textbook.pdf, p. 45]</span>'),
    true,
  );
});

test('formatters format bytes, document metadata, and durations accurately', () => {
  assert.equal(formatBytes(0), '0 B');
  assert.equal(formatBytes(4404019), '4.2 MB');
  assert.equal(
    formatDocumentMetadata({ page_count: 245, file_size: 4404019 }),
    '245 pages • 4.2 MB',
  );
  assert.equal(formatDurationMs(412), '412 ms');
  assert.equal(formatDurationMs(1250), '1.25 s');
});
