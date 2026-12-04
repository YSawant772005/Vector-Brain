<template>
  <section class="chat-panel" aria-label="Notebook Q&A">
    <!-- Chat header -->
    <div class="chat-header">
      <div class="scope-status">
        <Sparkles :size="16" class="scope-icon" />
        <span>{{ scopeSummary }}</span>
      </div>

      <button
        v-if="messages.length > 0"
        type="button"
        class="clear-btn"
        :disabled="isStreaming"
        @click="clearChat"
      >
        <Trash2 :size="14" />
        <span>Clear chat</span>
      </button>
    </div>

    <!-- Message stream -->
    <div ref="scrollAreaRef" class="messages-scroll">
      <!-- Empty welcome / study prompts -->
      <div v-if="messages.length === 0" class="chat-empty">
        <div class="empty-brain-badge">
          <Brain :size="28" />
        </div>
        <h2>Ask your Vector-Brain Notebook</h2>
        <p v-if="documents.length === 0">
          Upload one or more PDFs, lecture notes, or markdown files in the left panel to begin
          asking grounded, page-cited questions.
        </p>
        <p v-else>
          Querying with 384-dim cosine similarity and real-time Groq streaming. Every answer cites
          the exact source file and page number.
        </p>

        <div class="prompt-chips">
          <button
            v-for="prompt in suggestedPrompts"
            :key="prompt"
            type="button"
            class="prompt-chip"
            :disabled="!canSubmit"
            @click="submitQuestion(prompt)"
          >
            <Sparkles :size="13" />
            <span>{{ prompt }}</span>
          </button>
        </div>
      </div>

      <!-- Conversation messages -->
      <div v-else class="message-list">
        <article
          v-for="msg in messages"
          :key="msg.id"
          class="message-row"
          :class="`role-${msg.role}`"
        >
          <div v-if="msg.role === 'user'" class="user-bubble">
            {{ msg.content }}
          </div>

          <div v-else class="assistant-card" :class="{ 'has-error': Boolean(msg.error) }">
            <div class="assistant-header">
              <div class="assistant-identity">
                <Brain :size="15" class="assistant-icon" />
                <span>Vector-Brain</span>
              </div>

              <div class="assistant-meta-actions">
                <span v-if="msg.latencyMs != null" class="latency-badge">
                  <Clock :size="12" />
                  <span>{{ formatLatencyLabel(msg) }}</span>
                </span>
                <button
                  v-if="msg.content && !msg.streaming"
                  type="button"
                  class="copy-btn"
                  :title="copiedId === msg.id ? 'Copied' : 'Copy answer'"
                  @click="copyAnswer(msg)"
                >
                  <Check v-if="copiedId === msg.id" :size="13" />
                  <Copy v-else :size="13" />
                </button>
              </div>
            </div>

            <!-- Answer text -->
            <div v-if="msg.error" class="error-callout">
              <AlertCircle :size="15" />
              <span>{{ msg.error }}</span>
            </div>
            <div v-else class="answer-content">
              <div
                v-if="msg.content"
                class="md-body"
                v-html="renderSafeMarkdown(msg.content)"
              />
              <span v-if="msg.streaming" class="streaming-cursor" aria-label="Streaming response" />
              <span v-if="msg.streaming && !msg.content" class="thinking-label">
                Searching vector index & generating answer...
              </span>
            </div>

            <!-- Expandable Source Citation Chips -->
            <div v-if="msg.sources && msg.sources.length > 0" class="citations-section">
              <div class="citations-label">Retrieved Sources ({{ msg.sources.length }})</div>
              <div class="citation-chips">
                <button
                  v-for="(source, idx) in msg.sources"
                  :key="`${msg.id}-src-${source.chunk_id ?? idx}`"
                  type="button"
                  class="citation-chip"
                  :class="{ expanded: isSourceExpanded(msg.id, idx) }"
                  @click="toggleSource(msg.id, idx)"
                >
                  <FileText :size="12" />
                  <span>{{ formatCitationChip(source) }}</span>
                  <ChevronDown v-if="isSourceExpanded(msg.id, idx)" :size="13" />
                  <ChevronRight v-else :size="13" />
                </button>
              </div>

              <!-- Expanded source excerpt drawers -->
              <div
                v-for="(source, idx) in msg.sources"
                v-show="isSourceExpanded(msg.id, idx)"
                :key="`${msg.id}-drawer-${source.chunk_id ?? idx}`"
                class="excerpt-drawer"
              >
                <div class="excerpt-header">
                  <strong>{{ source.filename }}</strong>
                  <span>Page {{ source.page_number }} • {{ formatMatchPct(source.similarity) }} match</span>
                </div>
                <p class="excerpt-text">{{ source.content }}</p>
              </div>
            </div>
          </div>
        </article>
      </div>
    </div>

    <!-- Bottom question composer -->
    <form class="composer-bar" @submit.prevent="handleSubmit">
      <div class="composer-box" :class="{ disabled: !canSubmit && !isStreaming }">
        <textarea
          ref="inputRef"
          v-model="draftQuestion"
          rows="1"
          :placeholder="inputPlaceholder"
          :disabled="!canSubmit && !isStreaming"
          aria-label="Ask a question across your documents"
          @keydown.enter.exact.prevent="handleSubmit"
          @input="autoResizeInput"
        />
        <button
          type="submit"
          class="send-btn"
          :disabled="!canSubmit || !draftQuestion.trim() || isStreaming"
          aria-label="Send question"
        >
          <Loader2 v-if="isStreaming" :size="16" class="spin" />
          <Send v-else :size="16" />
          <span>{{ isStreaming ? 'Streaming' : 'Send' }}</span>
        </button>
      </div>
      <div class="composer-hint">
        <span v-if="documents.length === 0">
          Upload at least one PDF, TXT, or MD file on the left to unlock Q&amp;A.
        </span>
        <span v-else-if="!allDocs && selectedDocIds.length === 0">
          Select at least one document in the left panel or switch back to "All Docs".
        </span>
        <span v-else>
          Press <strong>Enter</strong> to send • <strong>Shift + Enter</strong> for new line
        </span>
      </div>
    </form>
  </section>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref } from 'vue';
import {
  AlertCircle,
  Brain,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  FileText,
  Loader2,
  Send,
  Sparkles,
  Trash2,
} from 'lucide-vue-next';
import { streamChat } from '../services/api';
import { formatDurationMs, renderSafeMarkdown } from '../utils/formatters';

const SUGGESTED_PROMPTS = [
  'Summarize the key concepts across my uploaded documents.',
  'Compare the main definitions or formulas explained in the sources.',
  'Create a concise study guide with key takeaways and page citations.',
  'What are the most important conclusions or limitations mentioned?',
];

const props = defineProps({
  documents: {
    type: Array,
    default: () => [],
  },
  selectedDocIds: {
    type: Array,
    default: () => [],
  },
  allDocs: {
    type: Boolean,
    default: true,
  },
});

const emit = defineEmits(['notify']);

const messages = ref([]);
const draftQuestion = ref('');
const isStreaming = ref(false);
const expandedSources = ref({});
const copiedId = ref(null);
const scrollAreaRef = ref(null);
const inputRef = ref(null);

let activeAbortController = null;
let copyResetTimer = null;

const suggestedPrompts = SUGGESTED_PROMPTS;

const canSubmit = computed(() => {
  if (props.documents.length === 0) return false;
  if (!props.allDocs && props.selectedDocIds.length === 0) return false;
  return true;
});

const scopeSummary = computed(() => {
  const total = props.documents.length;
  if (total === 0) return 'Upload documents to start querying';
  if (props.allDocs) {
    return `Querying all ${total} ${total === 1 ? 'document' : 'documents'}`;
  }
  const selected = props.selectedDocIds.length;
  return `Querying ${selected} selected ${selected === 1 ? 'document' : 'documents'}`;
});

const inputPlaceholder = computed(() => {
  if (props.documents.length === 0) {
    return 'Upload a document to ask questions...';
  }
  if (!props.allDocs && props.selectedDocIds.length === 0) {
    return 'Select at least one document in Sources...';
  }
  if (props.allDocs) {
    return 'Ask a question across all documents...';
  }
  return `Ask across ${props.selectedDocIds.length} selected document${props.selectedDocIds.length === 1 ? '' : 's'}...`;
});

function formatMatchPct(similarity) {
  const pct = Math.round(Number(similarity ?? 0) * 100);
  return `${Math.max(0, Math.min(100, pct))}%`;
}

function formatCitationChip(source) {
  return `Source: ${source.filename}, p. ${source.page_number} • ${formatMatchPct(source.similarity)} match`;
}

function formatLatencyLabel(msg) {
  const total = formatDurationMs(msg.latencyMs);
  const retrieval = formatDurationMs(msg.retrievalMs);
  if (total && retrieval) {
    return `${total} • retrieval ${retrieval}`;
  }
  return total || retrieval;
}

function isSourceExpanded(messageId, idx) {
  return Boolean(expandedSources.value[`${messageId}:${idx}`]);
}

function toggleSource(messageId, idx) {
  const key = `${messageId}:${idx}`;
  expandedSources.value = {
    ...expandedSources.value,
    [key]: !expandedSources.value[key],
  };
}

function autoResizeInput() {
  const el = inputRef.value;
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = `${Math.min(el.scrollHeight, 140)}px`;
}

async function scrollToBottom() {
  await nextTick();
  const el = scrollAreaRef.value;
  if (el) {
    el.scrollTop = el.scrollHeight;
  }
}

function handleSubmit() {
  const question = draftQuestion.value.trim();
  if (!question || !canSubmit.value || isStreaming.value) return;
  draftQuestion.value = '';
  if (inputRef.value) {
    inputRef.value.style.height = 'auto';
  }
  submitQuestion(question);
}

async function submitQuestion(questionText) {
  const question = (questionText || '').trim();
  if (!question || !canSubmit.value || isStreaming.value) return;

  const userMsg = {
    id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    role: 'user',
    content: question,
  };

  const assistantMsg = reactive({
    id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    role: 'assistant',
    content: '',
    sources: [],
    retrievalMs: null,
    latencyMs: null,
    streaming: true,
    error: '',
  });

  messages.value.push(userMsg, assistantMsg);
  isStreaming.value = true;
  await scrollToBottom();

  activeAbortController = new AbortController();

  try {
    await streamChat(
      {
        question,
        allDocs: props.allDocs,
        documentIds: props.allDocs ? [] : props.selectedDocIds,
        topK: 5,
        signal: activeAbortController.signal,
      },
      {
        onSources({ sources, retrieval_ms }) {
          assistantMsg.sources = Array.isArray(sources) ? sources : [];
          if (retrieval_ms != null) {
            assistantMsg.retrievalMs = retrieval_ms;
          }
          scrollToBottom();
        },
        onToken(token) {
          assistantMsg.content += token;
          scrollToBottom();
        },
        onDone(payload) {
          assistantMsg.streaming = false;
          if (payload?.retrieval_ms != null) {
            assistantMsg.retrievalMs = payload.retrieval_ms;
          }
          if (payload?.latency_ms != null) {
            assistantMsg.latencyMs = payload.latency_ms;
          }
          scrollToBottom();
        },
        onError(err) {
          assistantMsg.streaming = false;
          assistantMsg.error = err?.message || 'Failed to generate answer.';
          emit('notify', {
            type: 'error',
            message: assistantMsg.error,
          });
          scrollToBottom();
        },
      },
    );
  } finally {
    assistantMsg.streaming = false;
    isStreaming.value = false;
    activeAbortController = null;
  }
}

function clearChat() {
  if (isStreaming.value) return;
  messages.value = [];
  expandedSources.value = {};
}

async function copyAnswer(msg) {
  try {
    await navigator.clipboard.writeText(msg.content || '');
    copiedId.value = msg.id;
    clearTimeout(copyResetTimer);
    copyResetTimer = setTimeout(() => {
      copiedId.value = null;
    }, 2000);
  } catch {
    emit('notify', {
      type: 'error',
      message: 'Could not copy response to clipboard.',
    });
  }
}

onBeforeUnmount(() => {
  activeAbortController?.abort();
  clearTimeout(copyResetTimer);
});
</script>

<style scoped>
.chat-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  background: var(--bg-app);
}

.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.72rem 1.25rem;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}

.scope-status {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.scope-icon {
  color: var(--accent);
}

.clear-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.34rem 0.68rem;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.clear-btn:hover:not(:disabled) {
  background: var(--bg-subtle);
  color: var(--text-primary);
}

.clear-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.messages-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 1.5rem 1.25rem;
}

.chat-empty {
  max-width: 640px;
  margin: 2.5rem auto 0;
  text-align: center;
}

.empty-brain-badge {
  width: 58px;
  height: 58px;
  margin: 0 auto 1rem;
  border-radius: 16px;
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  color: #ffffff;
  display: grid;
  place-items: center;
  box-shadow: 0 8px 20px rgba(79, 70, 229, 0.22);
}

.chat-empty h2 {
  margin: 0 0 0.45rem;
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--text-primary);
}

.chat-empty p {
  margin: 0 auto 1.4rem;
  max-width: 520px;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.prompt-chips {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 0.65rem;
  text-align: left;
}

.prompt-chip {
  display: flex;
  align-items: flex-start;
  gap: 0.55rem;
  padding: 0.78rem 0.9rem;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.83rem;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  box-shadow: var(--shadow-sm);
  transition: border-color 0.15s ease, transform 0.12s ease, background 0.15s ease;
}

.prompt-chip svg {
  flex-shrink: 0;
  margin-top: 0.15rem;
  color: var(--accent);
}

.prompt-chip:hover:not(:disabled) {
  border-color: var(--accent-border);
  background: #fafbff;
  transform: translateY(-1px);
}

.prompt-chip:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.message-list {
  max-width: 820px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 1.1rem;
}

.message-row.role-user {
  display: flex;
  justify-content: flex-end;
}

.user-bubble {
  max-width: 78%;
  padding: 0.72rem 1rem;
  border-radius: 14px 14px 4px 14px;
  background: var(--accent);
  color: #ffffff;
  font-size: 0.92rem;
  line-height: 1.5;
  white-space: pre-wrap;
  box-shadow: var(--shadow-sm);
}

.assistant-card {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 0.95rem 1.1rem;
  box-shadow: var(--shadow-sm);
}

.assistant-card.has-error {
  border-color: var(--danger-border);
}

.assistant-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.65rem;
  margin-bottom: 0.65rem;
}

.assistant-identity {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--text-primary);
}

.assistant-icon {
  color: var(--accent);
}

.assistant-meta-actions {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
}

.latency-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.18rem 0.5rem;
  border-radius: 999px;
  background: var(--success-bg);
  border: 1px solid var(--success-border);
  color: var(--success-text);
  font-family: var(--font-mono);
  font-size: 0.71rem;
  font-weight: 500;
}

.copy-btn {
  width: 26px;
  height: 26px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg-surface);
  color: var(--text-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
}

.copy-btn:hover {
  background: var(--bg-subtle);
  color: var(--text-primary);
}

.answer-content {
  min-height: 1.4rem;
}

.thinking-label {
  font-size: 0.85rem;
  color: var(--text-muted);
  margin-left: 0.35rem;
}

.error-callout {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  padding: 0.65rem 0.8rem;
  border-radius: var(--radius-sm);
  background: var(--danger-bg);
  color: var(--danger-text);
  font-size: 0.86rem;
}

.error-callout svg {
  flex-shrink: 0;
  margin-top: 0.12rem;
}

.citations-section {
  margin-top: 0.9rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--border);
}

.citations-label {
  font-size: 0.73rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
  margin-bottom: 0.45rem;
}

.citation-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}

.citation-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.28rem 0.58rem;
  border: 1px solid var(--accent-border);
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease;
}

.citation-chip:hover,
.citation-chip.expanded {
  background: #e0e7ff;
}

.excerpt-drawer {
  margin-top: 0.55rem;
  padding: 0.7rem 0.85rem;
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: var(--radius-sm);
  background: #f8fafc;
}

.excerpt-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.4rem;
  font-size: 0.76rem;
  margin-bottom: 0.35rem;
  color: var(--text-secondary);
}

.excerpt-header strong {
  color: var(--text-primary);
}

.excerpt-text {
  margin: 0;
  font-size: 0.81rem;
  line-height: 1.55;
  color: var(--text-secondary);
  white-space: pre-wrap;
}

.composer-bar {
  padding: 0.8rem 1.25rem 0.95rem;
  background: var(--bg-surface);
  border-top: 1px solid var(--border);
}

.composer-box {
  max-width: 820px;
  margin: 0 auto;
  display: flex;
  align-items: flex-end;
  gap: 0.6rem;
  padding: 0.5rem 0.55rem 0.5rem 0.85rem;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.composer-box:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.12);
}

.composer-box.disabled {
  background: var(--bg-subtle);
}

.composer-box textarea {
  flex: 1;
  border: none;
  outline: none;
  resize: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 0.92rem;
  line-height: 1.45;
  max-height: 140px;
  padding: 0.25rem 0;
}

.composer-box textarea::placeholder {
  color: var(--text-muted);
}

.send-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.52rem 0.9rem;
  border: none;
  border-radius: 9px;
  background: var(--accent);
  color: #ffffff;
  font-size: 0.84rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease;
}

.send-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.send-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.composer-hint {
  max-width: 820px;
  margin: 0.4rem auto 0;
  font-size: 0.74rem;
  color: var(--text-muted);
  text-align: center;
}
</style>
