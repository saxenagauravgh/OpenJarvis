import { useState } from 'react';
import { authHeaders, getBase, isLocalAuthFailure, LOCAL_LOCKED_MESSAGE } from '../lib/api';
import { useAppStore } from '../lib/store';

const ACCEPTED_EXTENSIONS = '.txt,.md,.pdf,.docx,.csv,.png,.jpg,.jpeg,.webp';

/**
 * *simple*: for students, files first and in plain words.
 * *assistant*: whose Study Material it is for; the tutor's when left out.
 */
export function UploadForm({
  onDone,
  simple = false,
  assistant = '',
}: {
  onDone?: () => void;
  simple?: boolean;
  assistant?: string;
}) {
  const [tab, setTab] = useState<'paste' | 'upload'>(simple ? 'upload' : 'paste');
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState('');
  const [error, setError] = useState('');
  const [warning, setWarning] = useState('');

  const handlePaste = async () => {
    if (!content.trim()) return;
    setBusy(true);
    setError('');
    setResult('');
    setWarning('');
    try {
      const res = await fetch(`${getBase()}/v1/connectors/upload/ingest`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ title: title.trim(), content, assistant }),
      });
      if (!res.ok) {
        if (isLocalAuthFailure(res.status)) throw new Error(LOCAL_LOCKED_MESSAGE);
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || `Upload failed: ${res.status}`);
      }
      const data = await res.json();
      setResult(
        simple
          ? 'Added. You can ask about it now.'
          : `Added ${data.chunks_added} chunk${data.chunks_added !== 1 ? 's' : ''} to knowledge base`,
      );
      setTitle('');
      setContent('');
      onDone?.();
    } catch (err: any) {
      setError(err.message || 'Upload failed');
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async () => {
    if (files.length === 0) return;
    setBusy(true);
    setError('');
    setResult('');
    setWarning('');
    try {
      const formData = new FormData();
      for (const f of files) formData.append('files', f);
      if (title.trim()) formData.append('title', title.trim());
      formData.append('assistant', assistant);
      // Scans are only sent to Google to be read for a confirmed adult.
      formData.append('adultConfirmed', String(useAppStore.getState().adultConfirmed));

      const res = await fetch(`${getBase()}/v1/connectors/upload/ingest/files`, {
        method: 'POST',
        headers: authHeaders(),
        body: formData,
      });
      if (!res.ok) {
        if (isLocalAuthFailure(res.status)) throw new Error(LOCAL_LOCKED_MESSAGE);
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || `Upload failed: ${res.status}`);
      }
      const data = await res.json();
      const count = `${files.length} file${files.length !== 1 ? 's' : ''}`;
      setResult(
        simple
          ? `Added ${count}. You can ask about ${files.length !== 1 ? 'them' : 'it'} now.`
          : `Added ${data.chunks_added} chunk${data.chunks_added !== 1 ? 's' : ''} from ${count}`,
      );
      setWarning(typeof data.warning === 'string' ? data.warning : '');
      setFiles([]);
      setTitle('');
      onDone?.();
    } catch (err: any) {
      setError(err.message || 'Upload failed');
    } finally {
      setBusy(false);
    }
  };

  const tabStyle = (active: boolean): React.CSSProperties => ({
    flex: 1, padding: '6px 0', textAlign: 'center',
    fontSize: 12, fontWeight: 600, cursor: 'pointer',
    background: active ? 'var(--color-accent-purple)' : 'transparent',
    color: active ? 'white' : 'var(--color-text-secondary)',
    border: 'none', borderRadius: 4,
  });

  const inputStyle: React.CSSProperties = {
    width: '100%', padding: '7px 10px',
    background: 'var(--color-bg)',
    border: '1px solid var(--color-border)',
    borderRadius: 4, color: 'var(--color-text)',
    fontSize: 12, marginBottom: 6,
    boxSizing: 'border-box' as const,
  };

  return (
    <div>
      {/* Tab bar */}
      <div style={{ display: 'flex', gap: 4, marginBottom: 10,
        background: 'var(--color-bg)', borderRadius: 6, padding: 2 }}>
        <button style={tabStyle(tab === 'paste')} onClick={() => setTab('paste')}>
          Paste Text
        </button>
        <button style={tabStyle(tab === 'upload')} onClick={() => setTab('upload')}>
          Upload Files
        </button>
      </div>

      {/* Title input (shared) */}
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="Title (optional)"
        style={inputStyle}
      />

      {tab === 'paste' && (
        <>
          <textarea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="Paste your text here..."
            rows={6}
            style={{
              ...inputStyle,
              resize: 'vertical',
              fontFamily: 'inherit',
              minHeight: 100,
            }}
          />
          <button
            onClick={handlePaste}
            disabled={busy || !content.trim()}
            style={{
              width: '100%', padding: 8,
              background: busy || !content.trim() ? 'var(--color-disabled-bg)' : 'var(--color-accent-purple)',
              color: busy || !content.trim() ? 'var(--color-text-tertiary)' : 'var(--color-on-accent)',
              border: 'none',
              borderRadius: 6, fontSize: 12, cursor: 'pointer',
            }}
          >
            {busy ? 'Adding...' : simple ? 'Add to Study Material' : 'Add to Knowledge Base'}
          </button>
        </>
      )}

      {tab === 'upload' && (
        <>
          <input
            type="file"
            multiple
            accept={ACCEPTED_EXTENSIONS}
            onChange={(e) => {
              const selected = Array.from(e.target.files || []);
              setFiles(selected);
            }}
            style={{ ...inputStyle, padding: 6 }}
          />
          <div style={{ fontSize: 11, color: 'var(--color-text-tertiary)', marginBottom: 6 }}>
            Scanned pages and photos may be sent to Google to be read.
          </div>
          {files.length > 0 && (
            <div style={{ fontSize: 11, color: 'var(--color-text-secondary)', marginBottom: 6 }}>
              {files.map((f) => f.name).join(', ')}
            </div>
          )}
          <button
            onClick={handleUpload}
            disabled={busy || files.length === 0}
            style={{
              width: '100%', padding: 8,
              background: busy || files.length === 0 ? 'var(--color-disabled-bg)' : 'var(--color-accent-purple)',
              color: busy || files.length === 0 ? 'var(--color-text-tertiary)' : 'var(--color-on-accent)',
              border: 'none',
              borderRadius: 6, fontSize: 12, cursor: 'pointer',
            }}
          >
            {busy ? (simple ? 'Reading your files...' : 'Uploading...') : simple ? 'Add to Study Material' : 'Upload & Index'}
          </button>
        </>
      )}

      {result && (
        <div style={{ fontSize: 12, color: 'var(--color-success)', marginTop: 8 }}>
          {result}
        </div>
      )}
      {warning && (
        <div role="alert" style={{ fontSize: 12, color: 'var(--color-warning)', marginTop: 8 }}>
          {warning}
        </div>
      )}
      {error && (
        <div style={{ fontSize: 12, color: 'var(--color-error)', marginTop: 8 }}>
          {error}
        </div>
      )}
    </div>
  );
}
