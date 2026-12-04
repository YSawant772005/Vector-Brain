<template>
  <aside class="doc-sidebar" aria-label="Document Sources">
    <div class="sidebar-header">
      <div class="sidebar-title-row">
        <div class="sidebar-title-group">
          <FileText :size="17" class="title-icon" />
          <h2>Sources</h2>
          <span class="count-pill">{{ documents.length }}</span>
        </div>

        <button
          type="button"
          class="add-btn"
          :disabled="isUploading"
          @click="triggerFilePicker"
        >
          <Upload :size="14" />
          <span>Add PDFs</span>
        </button>
      </div>

      <p class="sidebar-subtitle">
        Upload textbooks, papers, or notes to index into pgvector.
      </p>

      <!-- Query scope switcher -->
      <div v-if="documents.length > 0" class="scope-bar">
        <div class="scope-tabs" role="group" aria-label="Search scope">
          <button
            type="button"
            class="scope-tab"
            :class="{ active: allDocs }"
            @click="$emit('update:allDocs', true)"
          >
            All Docs ({{ documents.length }})
          </button>
          <button
            type="button"
            class="scope-tab"
            :class="{ active: !allDocs }"
            @click="switchToSelectedMode"
          >
            Selected ({{ selectedDocIds.length }})
          </button>
        </div>

        <div v-if="!allDocs" class="scope-actions">
          <button type="button" class="link-btn" @click="selectAll">Select all</button>
          <span class="dot-sep">•</span>
          <button type="button" class="link-btn" @click="$emit('update:selectedDocIds', [])">
            Clear
          </button>
        </div>
      </div>
    </div>

    <!-- Hidden multi-file input -->
    <input
      ref="fileInputRef"
      type="file"
      multiple
      accept=".pdf,.txt,.md"
      class="sr-only"
      @change="onFileInputChange"
    />

    <!-- Drag & drop upload zone -->
    <div
      class="drop-zone"
      :class="{ 'is-dragging': isDragging, 'is-compact': documents.length > 0 }"
      role="button"
      tabindex="0"
      aria-label="Drop PDF, TXT, or Markdown files to upload"
      @click="triggerFilePicker"
      @keydown.enter.prevent="triggerFilePicker"
      @keydown.space.prevent="triggerFilePicker"
      @dragover.prevent="isDragging = true"
      @dragleave.prevent="isDragging = false"
      @drop.prevent="onDrop"
    >
      <div class="drop-zone-icon">
        <Loader2 v-if="isUploading" :size="18" class="spin" />
        <Upload v-else :size="18" />
      </div>
      <div class="drop-zone-text">
        <strong>{{ isDragging ? 'Drop files to index' : 'Drop PDFs or click to upload' }}</strong>
        <span>Supports .pdf, .txt, .md • multi-file upload</span>
      </div>
    </div>

    <!-- Active upload progress queue -->
    <div v-if="uploadQueue.length > 0" class="upload-queue" aria-live="polite">
      <div
        v-for="item in uploadQueue"
        :key="item.localId"
        class="upload-item"
        :class="`status-${item.status}`"
      >
        <div class="upload-item-icon">
          <Loader2 v-if="item.status === 'uploading'" :size="14" class="spin" />
          <CheckCircle2 v-else-if="item.status === 'done'" :size="14" />
          <AlertCircle v-else :size="14" />
        </div>
        <div class="upload-item-body">
          <span class="upload-filename" :title="item.filename">{{ item.filename }}</span>
          <span class="upload-state">
            {{
              item.status === 'uploading'
                ? 'Parsing & embedding...'
                : item.status === 'done'
                  ? 'Indexed'
                  : item.error
            }}
          </span>
        </div>
      </div>
    </div>

    <!-- Document list -->
    <div class="doc-list-scroll">
      <div v-if="loadingDocs && documents.length === 0" class="empty-state">
        <Loader2 :size="24" class="spin muted-icon" />
        <p>Loading indexed documents...</p>
      </div>

      <div v-else-if="documents.length === 0" class="empty-state">
        <div class="empty-illustration">
          <FileText :size="26" />
        </div>
        <h3>No sources yet</h3>
        <p>
          Upload lecture notes, textbooks, or research PDFs to start asking cited questions.
        </p>
        <button type="button" class="empty-upload-btn" @click="triggerFilePicker">
          <Upload :size="14" />
          <span>Upload first document</span>
        </button>
      </div>

      <ul v-else class="doc-list">
        <li
          v-for="doc in documents"
          :key="doc.id"
          class="doc-card"
          :class="{
            'is-selected': !allDocs && isSelected(doc.id),
            'is-selectable': !allDocs,
          }"
          @click="handleCardClick(doc.id)"
        >
          <div v-if="!allDocs" class="doc-check" @click.stop="toggleSelection(doc.id)">
            <input
              type="checkbox"
              :checked="isSelected(doc.id)"
              :aria-label="`Include ${doc.filename} in search`"
              @change.stop="toggleSelection(doc.id)"
            />
          </div>

          <div class="doc-icon-badge" :title="doc.filename">
            <FileText :size="16" />
          </div>

          <div class="doc-info">
            <div class="doc-name" :title="doc.filename">{{ doc.filename }}</div>
            <div class="doc-meta">{{ formatDocumentMetadata(doc) }}</div>
            <div class="doc-badges">
              <span class="chunk-badge">{{ doc.chunk_count ?? 0 }} chunks</span>
              <span class="ready-badge">
                <Check :size="11" />
                {{ doc.status || 'ready' }}
              </span>
            </div>
          </div>

          <div class="doc-actions" @click.stop>
            <button
              v-if="confirmDeleteId === doc.id"
              type="button"
              class="confirm-delete-btn"
              :disabled="deletingId === doc.id"
              title="Click again to permanently remove document"
              @click="confirmDelete(doc)"
            >
              <Loader2 v-if="deletingId === doc.id" :size="13" class="spin" />
              <span v-else>Remove</span>
            </button>
            <button
              v-else
              type="button"
              class="delete-btn"
              :disabled="deletingId === doc.id"
              :aria-label="`Delete ${doc.filename}`"
              title="Delete document"
              @click="requestDelete(doc.id)"
            >
              <Trash2 :size="14" />
            </button>
          </div>
        </li>
      </ul>
    </div>
  </aside>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  FileText,
  Loader2,
  Trash2,
  Upload,
} from 'lucide-vue-next';
import { deleteDocument, uploadDocument } from '../services/api';
import { formatDocumentMetadata } from '../utils/formatters';

const ALLOWED_EXTENSIONS = new Set(['.pdf', '.txt', '.md']);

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
  loadingDocs: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits([
  'document-added',
  'document-deleted',
  'update:selectedDocIds',
  'update:allDocs',
  'notify',
]);

const fileInputRef = ref(null);
const isDragging = ref(false);
const uploadQueue = ref([]);
const deletingId = ref(null);
const confirmDeleteId = ref(null);
let confirmTimer = null;

const isUploading = computed(() =>
  uploadQueue.value.some((item) => item.status === 'uploading'),
);

function triggerFilePicker() {
  if (isUploading.value) return;
  fileInputRef.value?.click();
}

function isAllowedFile(file) {
  const lower = (file?.name || '').toLowerCase();
  const dotIdx = lower.lastIndexOf('.');
  if (dotIdx === -1) return false;
  return ALLOWED_EXTENSIONS.has(lower.slice(dotIdx));
}

function onFileInputChange(event) {
  const files = Array.from(event.target?.files || []);
  if (files.length) {
    uploadFiles(files);
  }
  if (event.target) {
    event.target.value = '';
  }
}

function onDrop(event) {
  isDragging.value = false;
  const files = Array.from(event.dataTransfer?.files || []);
  if (files.length) {
    uploadFiles(files);
  }
}

/**
 * Loops through selected files and uploads each via POST /api/documents/upload.
 * @param {File[]} files
 */
async function uploadFiles(files) {
  const validFiles = [];
  for (const file of files) {
    if (isAllowedFile(file)) {
      validFiles.push(file);
    } else {
      emit('notify', {
        type: 'error',
        message: `Unsupported file "${file.name}". Please upload .pdf, .txt, or .md files.`,
      });
    }
  }

  if (!validFiles.length) return;

  const queueItems = validFiles.map((file, idx) => ({
    localId: `${Date.now()}-${idx}-${file.name}`,
    filename: file.name,
    status: 'uploading',
    error: '',
    file,
  }));

  uploadQueue.value.unshift(...queueItems);

  for (const item of queueItems) {
    const formData = new FormData();
    formData.append('file', item.file);

    try {
      const uploadedDoc = await uploadDocument(formData);
      item.status = 'done';
      emit('document-added', uploadedDoc);
      emit('notify', {
        type: 'success',
        message: `Indexed "${uploadedDoc.filename}" (${uploadedDoc.chunk_count ?? 0} chunks).`,
      });
    } catch (err) {
      item.status = 'error';
      item.error = err?.message || 'Upload failed';
      emit('notify', {
        type: 'error',
        message: `Failed to upload "${item.filename}": ${item.error}`,
      });
    }
  }

  // Clear finished items after a short delay while keeping errors visible briefly
  setTimeout(() => {
    const finishedIds = new Set(queueItems.map((q) => q.localId));
    uploadQueue.value = uploadQueue.value.filter(
      (q) => !finishedIds.has(q.localId) || q.status === 'uploading',
    );
  }, 3500);
}

function switchToSelectedMode() {
  emit('update:allDocs', false);
  if (props.selectedDocIds.length === 0 && props.documents.length > 0) {
    emit(
      'update:selectedDocIds',
      props.documents.map((doc) => doc.id),
    );
  }
}

function selectAll() {
  emit(
    'update:selectedDocIds',
    props.documents.map((doc) => doc.id),
  );
}

function isSelected(docId) {
  return props.selectedDocIds.includes(docId);
}

function toggleSelection(docId) {
  const next = new Set(props.selectedDocIds);
  if (next.has(docId)) {
    next.delete(docId);
  } else {
    next.add(docId);
  }
  emit('update:selectedDocIds', Array.from(next));
}

function handleCardClick(docId) {
  if (!props.allDocs) {
    toggleSelection(docId);
  }
}

function requestDelete(docId) {
  confirmDeleteId.value = docId;
  clearTimeout(confirmTimer);
  confirmTimer = setTimeout(() => {
    if (confirmDeleteId.value === docId) {
      confirmDeleteId.value = null;
    }
  }, 3500);
}

async function confirmDelete(doc) {
  clearTimeout(confirmTimer);
  deletingId.value = doc.id;
  try {
    await deleteDocument(doc.id);
    confirmDeleteId.value = null;
    emit('document-deleted', doc.id);
    emit('notify', {
      type: 'info',
      message: `Removed "${doc.filename}".`,
    });
  } catch (err) {
    emit('notify', {
      type: 'error',
      message: err?.message || `Failed to delete "${doc.filename}".`,
    });
  } finally {
    deletingId.value = null;
  }
}

onBeforeUnmount(() => {
  clearTimeout(confirmTimer);
});

defineExpose({ uploadFiles });
</script>

<style scoped>
.doc-sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-surface);
  border-right: 1px solid var(--border);
  overflow: hidden;
}

.sidebar-header {
  padding: 1rem 1rem 0.75rem;
  border-bottom: 1px solid var(--border);
}

.sidebar-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.sidebar-title-group {
  display: flex;
  align-items: center;
  gap: 0.45rem;
}

.sidebar-title-group h2 {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 700;
  color: var(--text-primary);
}

.title-icon {
  color: var(--accent);
}

.count-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 20px;
  padding: 0 0.4rem;
  font-size: 0.73rem;
  font-weight: 600;
  color: var(--accent);
  background: var(--accent-soft);
  border-radius: 999px;
}

.add-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.4rem 0.7rem;
  border: 1px solid var(--accent-border);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.add-btn:hover:not(:disabled) {
  background: #e0e7ff;
  border-color: #a5b4fc;
}

.add-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.sidebar-subtitle {
  margin: 0.35rem 0 0;
  font-size: 0.78rem;
  color: var(--text-muted);
}

.scope-bar {
  margin-top: 0.75rem;
}

.scope-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.25rem;
  padding: 0.2rem;
  background: var(--bg-subtle);
  border-radius: var(--radius-sm);
}

.scope-tab {
  border: none;
  background: transparent;
  padding: 0.36rem 0.5rem;
  border-radius: 6px;
  font-size: 0.77rem;
  font-weight: 600;
  color: var(--text-secondary);
  cursor: pointer;
  transition: all 0.15s ease;
}

.scope-tab.active {
  background: var(--bg-surface);
  color: var(--accent);
  box-shadow: var(--shadow-sm);
}

.scope-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.35rem;
  margin-top: 0.4rem;
  font-size: 0.74rem;
}

.link-btn {
  border: none;
  background: transparent;
  padding: 0;
  color: var(--accent);
  font-weight: 600;
  cursor: pointer;
}

.link-btn:hover {
  text-decoration: underline;
}

.dot-sep {
  color: var(--text-muted);
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

.drop-zone {
  margin: 0.8rem 1rem 0.5rem;
  padding: 1rem 0.85rem;
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background: #fafbff;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.drop-zone.is-compact {
  padding: 0.65rem 0.8rem;
}

.drop-zone:hover,
.drop-zone.is-dragging {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.drop-zone-icon {
  flex-shrink: 0;
  width: 34px;
  height: 34px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  background: var(--accent-soft);
  color: var(--accent);
}

.drop-zone-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.drop-zone-text strong {
  font-size: 0.82rem;
  color: var(--text-primary);
}

.drop-zone-text span {
  font-size: 0.73rem;
  color: var(--text-muted);
}

.upload-queue {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  padding: 0.25rem 1rem 0.5rem;
}

.upload-item {
  display: flex;
  align-items: center;
  gap: 0.55rem;
  padding: 0.45rem 0.65rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  font-size: 0.77rem;
}

.upload-item.status-uploading {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--accent);
}

.upload-item.status-done {
  border-color: var(--success-border);
  background: var(--success-bg);
  color: var(--success-text);
}

.upload-item.status-error {
  border-color: var(--danger-border);
  background: var(--danger-bg);
  color: var(--danger-text);
}

.upload-item-icon {
  flex-shrink: 0;
  display: flex;
}

.upload-item-body {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.upload-filename {
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.upload-state {
  font-size: 0.71rem;
  opacity: 0.9;
}

.doc-list-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 0.4rem 1rem 1rem;
}

.empty-state {
  margin-top: 1.5rem;
  padding: 1.5rem 1rem;
  text-align: center;
  border: 1px dashed var(--border);
  border-radius: var(--radius-md);
  background: #fafbfd;
}

.empty-illustration {
  width: 48px;
  height: 48px;
  margin: 0 auto 0.75rem;
  border-radius: 12px;
  background: var(--accent-soft);
  color: var(--accent);
  display: grid;
  place-items: center;
}

.muted-icon {
  color: var(--text-muted);
  margin-bottom: 0.5rem;
}

.empty-state h3 {
  margin: 0 0 0.35rem;
  font-size: 0.92rem;
  font-weight: 600;
}

.empty-state p {
  margin: 0 0 0.9rem;
  font-size: 0.8rem;
  color: var(--text-muted);
}

.empty-upload-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.5rem 0.9rem;
  border: none;
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: #ffffff;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.empty-upload-btn:hover {
  background: var(--accent-hover);
}

.doc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
}

.doc-card {
  display: flex;
  align-items: flex-start;
  gap: 0.6rem;
  padding: 0.7rem 0.72rem;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  transition: border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
}

.doc-card.is-selectable {
  cursor: pointer;
}

.doc-card:hover {
  border-color: var(--border-strong);
  box-shadow: var(--shadow-sm);
}

.doc-card.is-selected {
  border-color: var(--accent);
  background: #f8faff;
}

.doc-check {
  padding-top: 0.2rem;
}

.doc-check input {
  width: 15px;
  height: 15px;
  accent-color: var(--accent);
  cursor: pointer;
}

.doc-icon-badge {
  flex-shrink: 0;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: #fef2f2;
  color: #dc2626;
  display: grid;
  place-items: center;
}

.doc-info {
  flex: 1;
  min-width: 0;
}

.doc-name {
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.doc-meta {
  margin-top: 0.15rem;
  font-size: 0.74rem;
  color: var(--text-muted);
}

.doc-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.4rem;
}

.chunk-badge,
.ready-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  padding: 0.12rem 0.42rem;
  border-radius: 999px;
  font-size: 0.69rem;
  font-weight: 600;
}

.chunk-badge {
  background: var(--bg-subtle);
  color: var(--text-secondary);
}

.ready-badge {
  background: var(--success-bg);
  color: var(--success-text);
}

.doc-actions {
  flex-shrink: 0;
}

.delete-btn {
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: var(--text-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.delete-btn:hover:not(:disabled) {
  background: var(--danger-bg);
  color: var(--danger-text);
}

.confirm-delete-btn {
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--danger-border);
  border-radius: 6px;
  background: var(--danger-bg);
  color: var(--danger-text);
  font-size: 0.72rem;
  font-weight: 600;
  cursor: pointer;
}

.confirm-delete-btn:hover:not(:disabled) {
  background: #fee2e2;
}
</style>
