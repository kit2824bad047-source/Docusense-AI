import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api';
const AUTH_STORAGE_KEY = 'docusense-auth';
export const SESSION_EXPIRED_EVENT = 'docusense:session-expired';

function responseErrorMessage(detail, fallback) {
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (typeof item?.msg === 'string' ? item.msg : ''))
      .filter(Boolean);
    if (messages.length) return messages.join(' ');
  }
  if (detail && typeof detail === 'object') {
    const message = typeof detail.message === 'string'
      ? detail.message
      : detail.message && typeof detail.message === 'object'
        ? responseErrorMessage(detail.message, '')
        : '';
    const filename = typeof detail.filename === 'string' ? detail.filename : '';
    if (message) return filename ? `${filename}: ${message}` : message;
  }
  return fallback;
}

function notifySessionExpired(status, url) {
  const isPublicAuthRequest = /\/auth\/(login|register)(?:\?|$)/.test(url || '');
  if (status === 401 && !isPublicAuthRequest) {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
}

function getStoredToken() {
  try {
    const stored = JSON.parse(window.localStorage.getItem(AUTH_STORAGE_KEY) || 'null');
    return stored?.access_token || '';
  } catch {
    return '';
  }
}

function authHeaders(extra = {}) {
  const token = getStoredToken();
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra;
}

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status;
    const message = responseErrorMessage(
      error.response?.data?.detail,
      error.code === 'ECONNABORTED'
        ? 'The request timed out. Please try again.'
        : error.message === 'Network Error'
          ? 'Unable to reach the DocuSense AI service. Check your connection and try again.'
          : error.message || 'The request could not be completed.'
    );
    notifySessionExpired(status, error.config?.url);

    return Promise.reject(new Error(message));
  }
);

export async function registerAccount(payload) {
  const response = await apiClient.post('/auth/register', payload);
  return response.data;
}

export async function loginAccount(payload) {
  const response = await apiClient.post('/auth/login', payload);
  return response.data;
}

export async function getCurrentUser() {
  const response = await apiClient.get('/auth/me');
  return response.data;
}

export async function logoutAccount() {
  await apiClient.post('/auth/logout');
}

/**
 * Verify backend service availability via GET /api/health.
 * @returns {Promise<Object>} Health check payload from FastAPI.
 */
export async function checkApiHealth() {
  const response = await apiClient.get('/health');
  return response.data;
}

export async function getChatHealth() {
  const response = await apiClient.get('/chat/health');
  return response.data;
}

export async function uploadDocument(file, onUploadProgress) {
  const formData = new FormData();
  formData.append('file', file);
  const response = await apiClient.post('/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress,
  });
  return response.data;
}

export async function uploadDocuments(files, onUploadProgress) {
  const formData = new FormData();
  files.forEach((file) => formData.append('files', file));
  const response = await apiClient.post('/documents/upload/multiple', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress,
  });
  return response.data;
}

export async function listDocuments() {
  const response = await apiClient.get('/documents');
  return response.data.documents || [];
}

export async function getDocument(documentId) {
  const response = await apiClient.get(`/documents/${documentId}`);
  return response.data;
}

export async function deleteDocument(documentId) {
  await apiClient.delete(`/documents/${documentId}`);
}

export async function extractDocument(documentId) {
  const response = await apiClient.post(`/documents/${documentId}/extract`);
  return response.data;
}

export async function getDocumentContent(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/content`);
  return response.data;
}

export async function getExtractionStatus(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/extraction-status`);
  return response.data;
}

export async function generateChunks(documentId, chunkSize = 800, chunkOverlap = 120) {
  const response = await apiClient.post(`/documents/${documentId}/chunk`, null, {
    params: { chunk_size: chunkSize, chunk_overlap: chunkOverlap },
  });
  return response.data;
}

export async function getDocumentChunks(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/chunks`);
  return response.data;
}

export async function getChunkStatus(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/chunk-status`);
  return response.data;
}

export async function deleteDocumentChunks(documentId) {
  await apiClient.delete(`/documents/${documentId}/chunks`);
}

export async function generateEmbeddings(documentId, batchSize = 32) {
  const response = await apiClient.post(`/documents/${documentId}/embed`, null, {
    params: { batch_size: batchSize },
    timeout: 120000,
  });
  return response.data;
}

export async function getDocumentEmbeddings(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/embeddings`);
  return response.data;
}

export async function getEmbeddingStatus(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/embedding-status`);
  return response.data;
}

export async function getChunkEmbedding(documentId, chunkId) {
  const response = await apiClient.get(`/documents/${documentId}/chunks/${chunkId}/embedding`);
  return response.data;
}

export async function deleteDocumentEmbeddings(documentId) {
  await apiClient.delete(`/documents/${documentId}/embeddings`);
}

export async function indexDocumentVectors(documentId, batchSize = 32) {
  const response = await apiClient.post(`/vectors/index/${documentId}`, null, {
    params: { batch_size: batchSize },
    timeout: 120000,
  });
  return response.data;
}

export async function getVectorIndexStatus(documentId) {
  const response = await apiClient.get(`/vectors/index-status/${documentId}`);
  return response.data;
}

export async function semanticSearch(query, documentId = null, topK = 5) {
  const response = await apiClient.post('/vectors/search', {
    query,
    document_id: documentId,
    top_k: topK,
  });
  return response.data;
}

export async function getCollectionStats() {
  const response = await apiClient.get('/vectors/collection-stats');
  return response.data;
}

export async function deleteDocumentVectorIndex(documentId) {
  await apiClient.delete(`/vectors/index/${documentId}`);
}

export async function listConversations() {
  const response = await apiClient.get('/chat/conversations');
  return response.data;
}

export async function createConversation(title = 'New conversation', documentId = null) {
  const response = await apiClient.post('/chat/conversations', {
    title,
    document_id: documentId,
  });
  return response.data;
}

export async function getConversation(conversationId) {
  const response = await apiClient.get(`/chat/conversations/${conversationId}`);
  return response.data;
}

export async function deleteConversation(conversationId) {
  await apiClient.delete(`/chat/conversations/${conversationId}`);
}

export async function streamChat(question, options, onEvent) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}/chat/stream`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json', Accept: 'text/event-stream' }),
      body: JSON.stringify({ question, ...options }),
    });
  } catch (error) {
    throw new Error(
      error.message === 'Failed to fetch'
        ? 'Unable to reach the DocuSense AI service. Check your connection and try again.'
        : error.message || 'The chat request could not be completed.'
    );
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    notifySessionExpired(response.status, '/chat/stream');
    throw new Error(
      responseErrorMessage(body?.detail, `Chat request failed (${response.status}).`)
    );
  }
  if (!response.body) throw new Error('Streaming is not supported by this browser.');

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const events = buffer.split(/\r?\n\r?\n/);
    buffer = events.pop() || '';
    for (const rawEvent of events) {
      const eventName = rawEvent.match(/^event:\s*(.+)$/m)?.[1]?.trim();
      const data = rawEvent.match(/^data:\s*(.+)$/m)?.[1];
      if (!data) continue;
      const payload = JSON.parse(data);
      await onEvent(eventName, payload);
      if (eventName === 'error') throw new Error(payload.detail || 'Chat request failed.');
    }
    if (done) break;
  }
}

export default apiClient;

