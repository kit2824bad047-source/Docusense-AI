import { useCallback, useEffect, useRef, useState } from 'react';
import {
  extractDocument, generateChunks, generateEmbeddings, getChunkStatus,
  getEmbeddingStatus, getExtractionStatus, getVectorIndexStatus, indexDocumentVectors,
} from '../../services/api';

const FAILURE_STORAGE_KEY = 'docusense-document-pipeline-failures';
const STAGE_INDEX = { extract: 1, chunks: 2, embeddings: 2, index: 3 };

function shortError(error) {
  const message = typeof error?.message === 'string' ? error.message.split(/\r?\n/)[0].trim() : '';
  return (message || 'Something went wrong while preparing this document.').slice(0, 220);
}

function readFailures() {
  try {
    return JSON.parse(window.localStorage.getItem(FAILURE_STORAGE_KEY) || '{}');
  } catch {
    return {};
  }
}

function writeFailure(documentId, value) {
  try {
    const failures = readFailures();
    failures[documentId] = value;
    window.localStorage.setItem(FAILURE_STORAGE_KEY, JSON.stringify(failures));
  } catch {
    // The in-memory retry state remains available if browser storage is disabled.
  }
}

function clearFailure(documentId) {
  try {
    const failures = readFailures();
    delete failures[documentId];
    window.localStorage.setItem(FAILURE_STORAGE_KEY, JSON.stringify(failures));
  } catch {
    // Storage is only used to preserve retry position across page reloads.
  }
}

async function startingStage(document) {
  switch (document.processing_status) {
    case 'indexed': return null;
    case 'embedded': return 'index';
    case 'chunked': return 'embeddings';
    case 'extracted': return 'chunks';
    case 'extracting': return 'extract';
    case 'processing_failed': {
      const savedFailure = readFailures()[document.id];
      if (savedFailure?.stage) return savedFailure.stage;
      try {
        const extraction = await getExtractionStatus(document.id);
        if (extraction.extraction_status !== 'completed') return 'extract';
        const chunks = await getChunkStatus(document.id);
        if (chunks.chunk_status !== 'completed') return 'chunks';
        const embeddings = await getEmbeddingStatus(document.id);
        if (embeddings.embedding_status !== 'completed') return 'embeddings';
        const index = await getVectorIndexStatus(document.id);
        if (index.index_status !== 'indexed') return 'index';
        return null;
      } catch {
        return 'extract';
      }
    }
    default: return 'extract';
  }
}

export default function useDocumentPipeline({ settings, refreshDocuments, onIndexed }) {
  const [progressById, setProgressById] = useState(() => {
    const failures = readFailures();
    return Object.fromEntries(Object.entries(failures).map(([id, failure]) => {
      const failedStepIndex = STAGE_INDEX[failure.stage] ?? 1;
      return [id, {
        active: null,
        error: failure.error,
        failedStepIndex,
        completedThrough: Math.max(0, failedStepIndex - 1),
      }];
    }));
  });
  const busyIds = useRef(new Set());
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const setProgress = useCallback((id, progress) => {
    if (mounted.current) {
      setProgressById((current) => ({ ...current, [id]: progress }));
    }
  }, []);

  const runDocument = useCallback(async (document) => {
    if (busyIds.current.has(document.id) || document.processing_status === 'indexed') return;
    busyIds.current.add(document.id);
    const steps = ['extract', 'chunks', 'embeddings', 'index'];
    let stage = await startingStage(document);
    if (!mounted.current) {
      busyIds.current.delete(document.id);
      return;
    }
    if (!stage) {
      await refreshDocuments();
      busyIds.current.delete(document.id);
      return;
    }

    try {
      let stepIndex = steps.indexOf(stage);
      let completedThrough = Math.max(0, (STAGE_INDEX[stage] || 1) - 1);
      while (stepIndex < steps.length) {
        if (!mounted.current) return;
        stage = steps[stepIndex];
        setProgress(document.id, { active: stage, failedStepIndex: STAGE_INDEX[stage], completedThrough });
        if (stage === 'extract') {
          const result = await extractDocument(document.id);
          if (result.extraction_status !== 'completed') throw new Error(result.error_message || 'We could not read text from this file.');
        } else if (stage === 'chunks') {
          await generateChunks(document.id, Number(settings.chunkSize), Number(settings.chunkOverlap));
        } else if (stage === 'embeddings') {
          await generateEmbeddings(document.id, Number(settings.embeddingBatchSize));
        } else if (stage === 'index') {
          await indexDocumentVectors(document.id, Number(settings.vectorBatchSize));
        }
        if (!mounted.current) return;
        completedThrough = STAGE_INDEX[stage];
        await refreshDocuments();
        stepIndex += 1;
      }
      clearFailure(document.id);
      setProgress(document.id, { active: null, error: '', failedStepIndex: null });
      if (mounted.current) onIndexed(document);
    } catch (error) {
      const message = shortError(error);
      const failedStepIndex = STAGE_INDEX[stage] ?? 1;
      writeFailure(document.id, { stage, error: message });
      setProgress(document.id, { active: null, error: message, failedStepIndex, completedThrough: Math.max(0, failedStepIndex - 1) });
      await refreshDocuments();
    } finally {
      busyIds.current.delete(document.id);
    }
  }, [onIndexed, refreshDocuments, setProgress, settings]);

  return { progressById, runDocument };
}
