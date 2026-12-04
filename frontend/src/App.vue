<template>
  <div class="notebook-shell">
    <!-- Top Header Bar -->
    <header class="topbar">
      <div class="topbar-left">
        <button
          type="button"
          class="mobile-sources-toggle"
          :aria-expanded="mobileSidebarOpen"
          @click="mobileSidebarOpen = !mobileSidebarOpen"
        >
          <FileText :size="16" />
          <span>Sources ({{ documents.length }})</span>
        </button>

        <div class="brand">
          <div class="brand-logo">
            <Brain :size="20" />
          </div>
          <div class="brand-text">
            <h1>Vector-Brain</h1>
            <span>Notebook LLM Lite</span>
          </div>
        </div>
      </div>

      <div class="topbar-right">
        <div class="doc-count-pill">
          <FileText :size="14" />
          <span>{{ documents.length }} {{ documents.length === 1 ? 'document' : 'documents' }}</span>
        </div>

        <div
          class="health-pill"
          :class="healthBadgeClass"
          :title="healthTooltip"
          @click="refreshStatus"
        >
          <span class="status-dot" />
          <span>{{ healthLabel }}</span>
        </div>
      </div>
    </header>

    <!-- Toast Notification -->
    <Transition name="toast-fade">
      <div v-if="toast" class="toast-banner" :class="`toast-${toast.type}`" role="status">
        <CheckCircle2 v-if="toast.type === 'success'" :size="16" />
        <AlertCircle v-else-if="toast.type === 'error'" :size="16" />
        <Sparkles v-else :size="16" />
        <span>{{ toast.message }}</span>
        <button type="button" class="toast-close" aria-label="Dismiss" @click="toast = null">
          ×
        </button>
      </div>
    </Transition>

    <!-- Responsive 2-Panel Notebook Layout -->
    <main class="workspace-grid">
      <div
        v-if="mobileSidebarOpen"
        class="mobile-backdrop"
        @click="mobileSidebarOpen = false"
      />

      <div class="sidebar-slot" :class="{ 'is-open': mobileSidebarOpen }">
        <DocumentManager
          :documents="documents"
          :selected-doc-ids="selectedDocIds"
          :all-docs="allDocs"
          :loading-docs="loadingDocs"
          @update:all-docs="allDocs = $event"
          @update:selected-doc-ids="selectedDocIds = $event"
          @document-added="handleDocumentAdded"
          @document-deleted="handleDocumentDeleted"
          @notify="showToast"
        />
      </div>

      <div class="chat-slot">
        <ChatInterface
          :documents="documents"
          :selected-doc-ids="selectedDocIds"
          :all-docs="allDocs"
          @notify="showToast"
        />
      </div>
    </main>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { AlertCircle, Brain, CheckCircle2, FileText, Sparkles } from 'lucide-vue-next';
import ChatInterface from './components/ChatInterface.vue';
import DocumentManager from './components/DocumentManager.vue';
import { checkHealth, fetchDocuments } from './services/api';

const documents = ref([]);
const selectedDocIds = ref([]);
const allDocs = ref(true);
const loadingDocs = ref(true);
const mobileSidebarOpen = ref(false);

const healthStatus = ref({
  status: 'checking',
  database: 'unknown',
  groq_configured: false,
  embedding_model: '',
});

const toast = ref(null);
let toastTimer = null;

const healthBadgeClass = computed(() => {
  if (healthStatus.value.status === 'checking') return 'is-checking';
  if (
    healthStatus.value.status === 'ok' &&
    healthStatus.value.database === 'connected' &&
    healthStatus.value.groq_configured
  ) {
    return 'is-healthy';
  }
  if (healthStatus.value.status === 'offline') return 'is-offline';
  return 'is-degraded';
});

const healthLabel = computed(() => {
  if (healthStatus.value.status === 'checking') return 'Checking API...';
  if (healthStatus.value.status === 'offline') return 'Backend Offline';
  if (healthStatus.value.database !== 'connected') return 'DB Disconnected';
  if (!healthStatus.value.groq_configured) return 'DB Ready • Groq Key Needed';
  return 'pgvector + Groq Ready';
});

const healthTooltip = computed(() => {
  const h = healthStatus.value;
  return `Status: ${h.status} | DB: ${h.database} | Groq: ${h.groq_configured ? 'configured' : 'missing'} | Embedder: ${h.embedding_model || 'n/a'} (click to refresh)`;
});

function showToast({ message, type = 'info' }) {
  if (!message) return;
  toast.value = { message, type };
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.value = null;
  }, 4500);
}

function handleDocumentAdded(doc) {
  if (!doc) return;
  const existingIdx = documents.value.findIndex((item) => item.id === doc.id);
  if (existingIdx >= 0) {
    documents.value.splice(existingIdx, 1, doc);
  } else {
    documents.value = [doc, ...documents.value];
  }
  if (!allDocs.value && !selectedDocIds.value.includes(doc.id)) {
    selectedDocIds.value = [...selectedDocIds.value, doc.id];
  }
}

function handleDocumentDeleted(docId) {
  documents.value = documents.value.filter((doc) => doc.id !== docId);
  selectedDocIds.value = selectedDocIds.value.filter((id) => id !== docId);
}

async function loadHealth() {
  try {
    healthStatus.value = await checkHealth();
  } catch {
    healthStatus.value = {
      status: 'offline',
      database: 'disconnected',
      groq_configured: false,
      embedding_model: '',
    };
  }
}

async function loadDocuments() {
  loadingDocs.value = true;
  try {
    documents.value = await fetchDocuments();
    const validIds = new Set(documents.value.map((d) => d.id));
    selectedDocIds.value = selectedDocIds.value.filter((id) => validIds.has(id));
  } catch (err) {
    showToast({
      type: 'error',
      message: err?.message || 'Unable to load documents from backend.',
    });
  } finally {
    loadingDocs.value = false;
  }
}

async function refreshStatus() {
  await Promise.all([loadHealth(), loadDocuments()]);
}

onMounted(() => {
  refreshStatus();
});

onBeforeUnmount(() => {
  clearTimeout(toastTimer);
});
</script>

<style scoped>
.notebook-shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
  background: var(--bg-app);
}

.topbar {
  height: 58px;
  flex-shrink: 0;
  padding: 0 1.15rem;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  gap: 0.7rem;
}

.mobile-sources-toggle {
  display: none;
  align-items: center;
  gap: 0.35rem;
  padding: 0.38rem 0.65rem;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-subtle);
  color: var(--text-primary);
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.brand {
  display: flex;
  align-items: center;
  gap: 0.65rem;
}

.brand-logo {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  color: #ffffff;
  display: grid;
  place-items: center;
  box-shadow: 0 3px 10px rgba(79, 70, 229, 0.25);
}

.brand-text {
  display: flex;
  align-items: baseline;
  gap: 0.55rem;
}

.brand-text h1 {
  margin: 0;
  font-size: 1.04rem;
  font-weight: 700;
  letter-spacing: -0.01em;
}

.brand-text span {
  font-size: 0.78rem;
  font-weight: 500;
  color: var(--text-muted);
}

.doc-count-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.28rem 0.65rem;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 0.77rem;
  font-weight: 600;
}

.health-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.42rem;
  padding: 0.28rem 0.72rem;
  border-radius: 999px;
  border: 1px solid var(--border);
  font-size: 0.76rem;
  font-weight: 600;
  cursor: pointer;
  user-select: none;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: currentColor;
}

.health-pill.is-healthy {
  background: var(--success-bg);
  border-color: var(--success-border);
  color: var(--success-text);
}

.health-pill.is-degraded,
.health-pill.is-checking {
  background: var(--warning-bg);
  border-color: var(--warning-border);
  color: var(--warning-text);
}

.health-pill.is-offline {
  background: var(--danger-bg);
  border-color: var(--danger-border);
  color: var(--danger-text);
}

.toast-banner {
  position: fixed;
  top: 70px;
  right: 18px;
  z-index: 60;
  display: flex;
  align-items: center;
  gap: 0.5rem;
  max-width: min(420px, calc(100vw - 36px));
  padding: 0.65rem 0.85rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  font-size: 0.83rem;
  font-weight: 500;
  box-shadow: var(--shadow-md);
}

.toast-banner.toast-success {
  border-color: var(--success-border);
  background: var(--success-bg);
  color: var(--success-text);
}

.toast-banner.toast-error {
  border-color: var(--danger-border);
  background: var(--danger-bg);
  color: var(--danger-text);
}

.toast-banner.toast-info {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--accent);
}

.toast-close {
  border: none;
  background: transparent;
  color: inherit;
  font-size: 1.1rem;
  line-height: 1;
  cursor: pointer;
  margin-left: 0.25rem;
}

.toast-fade-enter-active,
.toast-fade-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.toast-fade-enter-from,
.toast-fade-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}

.workspace-grid {
  position: relative;
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
}

.sidebar-slot,
.chat-slot {
  min-height: 0;
  height: 100%;
}

.mobile-backdrop {
  display: none;
}

@media (max-width: 900px) {
  .mobile-sources-toggle {
    display: inline-flex;
  }

  .brand-text span,
  .doc-count-pill {
    display: none;
  }

  .workspace-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .sidebar-slot {
    position: fixed;
    top: 58px;
    left: 0;
    bottom: 0;
    width: min(340px, 88vw);
    z-index: 45;
    transform: translateX(-100%);
    transition: transform 0.2s ease;
    box-shadow: var(--shadow-md);
  }

  .sidebar-slot.is-open {
    transform: translateX(0);
  }

  .mobile-backdrop {
    display: block;
    position: fixed;
    inset: 58px 0 0;
    background: rgba(15, 23, 42, 0.35);
    z-index: 40;
  }
}
</style>
