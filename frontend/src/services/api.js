/**
 * API client and SSE streaming parser for Vector-Brain FastAPI backend.
 */

const API_BASE = '/api';

/**
 * Extracts a human-readable error message from a failed Fetch response.
 * @param {Response} response
 * @returns {Promise<string>}
 */
async function readErrorMessage(response) {
  const fallback = `Request failed (${response.status} ${response.statusText || 'Error'})`;
  try {
    const contentType = response.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      const payload = await response.json();
      return payload?.detail || payload?.error || payload?.message || fallback;
    }
    const text = (await response.text()).trim();
    return text || fallback;
  } catch {
    return fallback;
  }
}

/**
 * Performs a JSON request against the backend API.
 * @param {string} path
 * @param {RequestInit} [options]
 * @returns {Promise<any>}
 */
async function requestJson(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, options);
  if (!response.ok) {
    throw new Error(await readErrorMessage(response));
  }
  return response.json();
}

/**
 * Checks backend, PostgreSQL/pgvector, and Groq configuration health.
 * @returns {Promise<{ status: string, database: string, groq_configured: boolean, embedding_model: string }>}
 */
export async function checkHealth() {
  return requestJson('/health');
}

/**
 * Fetches all uploaded documents ordered by newest first.
 * @returns {Promise<Array<object>>}
 */
export async function fetchDocuments() {
  const payload = await requestJson('/documents');
  if (Array.isArray(payload)) return payload;
  return Array.isArray(payload?.documents) ? payload.documents : [];
}

/**
 * Uploads a single document using multipart FormData containing 'file'.
 * @param {FormData} formData
 * @returns {Promise<object>}
 */
export async function uploadDocument(formData) {
  const payload = await requestJson('/documents/upload', {
    method: 'POST',
    body: formData,
  });
  return payload?.document ?? payload;
}

/**
 * Deletes a document and its vector chunks by ID.
 * @param {number|string} id
 * @returns {Promise<{ deleted: boolean, id: number }>}
 */
export async function deleteDocument(id) {
  return requestJson(`/documents/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

/**
 * Parses a single raw SSE event block into { event, data }.
 * @param {string} rawBlock
 * @returns {{ event: string, data: any } | null}
 */
export function parseSseBlock(rawBlock) {
  const lines = rawBlock.split('\n');
  let eventName = 'message';
  const dataLines = [];

  for (const line of lines) {
    if (!line || line.startsWith(':')) continue;
    if (line.startsWith('event:')) {
      eventName = line.slice(6).trim() || 'message';
    } else if (line.startsWith('data:')) {
      const value = line.slice(5);
      dataLines.push(value.startsWith(' ') ? value.slice(1) : value);
    }
  }

  if (!dataLines.length) return null;
  const rawData = dataLines.join('\n');
  try {
    return { event: eventName, data: JSON.parse(rawData) };
  } catch {
    return { event: eventName, data: rawData };
  }
}

/**
 * Feeds a decoded text chunk into an incremental SSE parser state,
 * preserving partial frames across stream read boundaries.
 * @param {{ buffer: string }} state
 * @param {string} chunk
 * @param {boolean} [flush=false]
 * @returns {Array<{ event: string, data: any }>}
 */
export function consumeSseChunk(state, chunk, flush = false) {
  if (chunk) {
    state.buffer += chunk.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  }

  const events = [];
  let separatorIndex = state.buffer.indexOf('\n\n');
  while (separatorIndex !== -1) {
    const rawBlock = state.buffer.slice(0, separatorIndex);
    state.buffer = state.buffer.slice(separatorIndex + 2);
    const parsed = parseSseBlock(rawBlock);
    if (parsed) events.push(parsed);
    separatorIndex = state.buffer.indexOf('\n\n');
  }

  if (flush && state.buffer.trim()) {
    const parsed = parseSseBlock(state.buffer);
    state.buffer = '';
    if (parsed) events.push(parsed);
  }

  return events;
}

/**
 * Dispatches parsed SSE events to the streamChat callbacks.
 * @param {{ event: string, data: any }} sseEvent
 * @param {{ onSources?: Function, onToken?: Function, onDone?: Function, onError?: Function }} callbacks
 * @returns {boolean} True if terminal event (`done` or `error`) was handled
 */
function dispatchSseEvent(sseEvent, callbacks) {
  const { event, data } = sseEvent;
  if (event === 'sources') {
    const sources = Array.isArray(data) ? data : (data?.sources ?? []);
    callbacks.onSources?.({
      sources,
      retrieval_ms: data?.retrieval_ms ?? null,
    });
    return false;
  }
  if (event === 'token') {
    const token =
      typeof data === 'string'
        ? data
        : (data?.token ?? data?.content ?? data?.delta ?? '');
    if (token) callbacks.onToken?.(token);
    return false;
  }
  if (event === 'done') {
    callbacks.onDone?.(data ?? {});
    return true;
  }
  if (event === 'error') {
    const message =
      typeof data === 'string'
        ? data
        : (data?.error || data?.detail || data?.message || 'Streaming failed.');
    callbacks.onError?.(new Error(message));
    return true;
  }
  return false;
}

/**
 * Streams RAG chat responses from POST /api/chat via SSE.
 * @param {{ question: string, allDocs?: boolean, documentIds?: number[], topK?: number, signal?: AbortSignal }} params
 * @param {{ onSources?: Function, onToken?: Function, onDone?: Function, onError?: Function }} callbacks
 * @returns {Promise<void>}
 */
export async function streamChat(
  { question, allDocs = true, documentIds = [], topK = 5, signal },
  callbacks = {},
) {
  let response;
  try {
    response = await fetch(`${API_BASE}/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({
        question,
        allDocs: Boolean(allDocs),
        documentIds: allDocs ? null : documentIds,
        topK,
        stream: true,
      }),
      signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') return;
    callbacks.onError?.(err instanceof Error ? err : new Error(String(err)));
    return;
  }

  if (!response.ok) {
    const message = await readErrorMessage(response);
    callbacks.onError?.(new Error(message));
    return;
  }

  if (!response.body) {
    callbacks.onError?.(new Error('Streaming response body is unavailable.'));
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  const parserState = { buffer: '' };
  let finished = false;

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        const trailingEvents = consumeSseChunk(
          parserState,
          decoder.decode(),
          true,
        );
        for (const evt of trailingEvents) {
          if (dispatchSseEvent(evt, callbacks)) finished = true;
        }
        break;
      }

      const decoded = decoder.decode(value, { stream: true });
      const events = consumeSseChunk(parserState, decoded, false);
      for (const evt of events) {
        if (dispatchSseEvent(evt, callbacks)) finished = true;
      }
    }

    if (!finished) {
      callbacks.onDone?.({});
    }
  } catch (err) {
    if (err?.name === 'AbortError') return;
    callbacks.onError?.(err instanceof Error ? err : new Error(String(err)));
  } finally {
    reader.releaseLock();
  }
}
