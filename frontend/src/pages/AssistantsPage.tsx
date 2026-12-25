import { useCallback, useEffect, useMemo, useState } from 'react';
import { Loader2, Plus } from 'lucide-react';
import { useNavigate } from 'react-router';
import { toast } from 'sonner';
import { useAppStore } from '../lib/store';
import {
  LANGUAGE_LABELS,
  MAX_SOUL_CHARS,
  createAssistant,
  deleteAssistant,
  draftAssistant,
  getAssistant,
  reviseAssistant,
  testAssistant,
  undoAssistant,
  updateAssistant,
  canUndoFrom,
} from '../lib/assistants';
import { AssistantCard } from '../components/Assistants/AssistantCard';
import { ErrorCard } from '../components/Assistants/ErrorCard';
import { CheckItem, RefusedNotice } from '../components/Assistants/CheckItem';
import { ConfirmDialog } from '../components/Assistants/ConfirmDialog';
import type {
  AssistantAnswers,
  AssistantDetail,
  AssistantDraft,
  AssistantLanguage,
  AssistantTest,
  AssistantTestResult,
} from '../types';

interface Form {
  name: string;
  description: string;
  soul: string;
  languages: AssistantLanguage[];
  webSearch: boolean;
  starters: string[];
  tests: AssistantTest[];
}

const EMPTY: Form = {
  name: '',
  description: '',
  soul: '',
  languages: ['en'],
  webSearch: false,
  starters: [],
  tests: [],
};

const formOf = (d: AssistantDraft | AssistantDetail): Form => ({
  name: d.name,
  description: d.description,
  soul: d.soul,
  languages: d.languages,
  webSearch: d.features.web_search,
  starters: d.starters ?? [],
  tests: d.tests ?? [],
});

const body = (f: Form) => ({
  name: f.name.trim(),
  description: f.description.trim(),
  soul: f.soul,
  languages: f.languages,
  features: { web_search: f.webSearch },
  starters: f.starters,
  tests: f.tests,
});

const LANGS: AssistantLanguage[] = ['en', 'hi', 'hinglish'];

const fieldStyle: React.CSSProperties = {
  background: 'var(--color-input-bg)',
  border: '1px solid var(--color-input-border)',
  color: 'var(--color-text)',
};

interface PendingConfirm {
  message: string;
  confirmLabel: string;
  onConfirm: () => void;
}

function LanguageFields({
  languages,
  onToggle,
  idPrefix,
}: {
  languages: AssistantLanguage[];
  onToggle: (l: AssistantLanguage) => void;
  idPrefix: string;
}) {
  return (
    <fieldset className="flex flex-wrap gap-4">
      <legend className="text-xs mb-1" style={{ color: 'var(--color-text-secondary)' }}>
        Languages
      </legend>
      {LANGS.map((l) => (
        <label
          key={l}
          htmlFor={`${idPrefix}-${l}`}
          className="flex items-center gap-1.5 text-sm"
          style={{ color: 'var(--color-text)' }}
        >
          <input
            id={`${idPrefix}-${l}`}
            type="checkbox"
            checked={languages.includes(l)}
            onChange={() => onToggle(l)}
          />
          {LANGUAGE_LABELS[l]}
        </label>
      ))}
    </fieldset>
  );
}

export function AssistantsPage({ initialPanelOpen = false }: { initialPanelOpen?: boolean } = {}) {
  const navigate = useNavigate();
  const assistants = useAppStore((s) => s.assistants);
  const activeId = useAppStore((s) => s.activeAssistantId);
  const refresh = useAppStore((s) => s.refreshAssistants);
  const activate = useAppStore((s) => s.activateAssistant);
  const revokeAdult = useAppStore((s) => s.revokeAdultConfirmation);
  const adultConfirmed = useAppStore((s) => s.adultConfirmed);

  const [listLoading, setListLoading] = useState(true);
  const [panelOpen, setPanelOpen] = useState(initialPanelOpen);
  const [step, setStep] = useState<'ask' | 'review'>('ask');
  const [request, setRequest] = useState('');
  const [form, setForm] = useState<Form>(EMPTY);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null); // serialized form last saved
  const [canUndo, setCanUndo] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [proposal, setProposal] = useState<string | null>(null);
  const [results, setResults] = useState<AssistantTestResult[] | null>(null);
  const [pending, setPending] = useState<string | null>(null); // name of running action
  const [answers, setAnswers] = useState<AssistantAnswers>({});
  const [refused, setRefused] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<PendingConfirm | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [retry, setRetry] = useState<(() => void) | undefined>();

  useEffect(() => {
    let live = true;
    void refresh().finally(() => live && setListLoading(false));
    return () => {
      live = false;
    };
  }, [refresh]);

  const busy = pending !== null;
  const dirty = useMemo(() => saved !== JSON.stringify(body(form)), [saved, form]);
  const set = (patch: Partial<Form>) => setForm((f) => ({ ...f, ...patch }));

  const run = async <T,>(name: string, fn: () => Promise<T>): Promise<T | undefined> => {
    setPending(name);
    setError(null);
    setRetry(undefined);
    try {
      return await fn();
    } catch (err) {
      setError(err);
      setRetry(() => () => void run(name, fn));
      return undefined;
    } finally {
      setPending(null);
    }
  };

  const reset = () => {
    setPanelOpen(false);
    setStep('ask');
    setRequest('');
    setForm(EMPTY);
    setSavedId(null);
    setSaved(null);
    setCanUndo(false);
    setFeedback('');
    setProposal(null);
    setResults(null);
    setAnswers({});
    setRefused([]);
    setNotice(null);
    setError(null);
  };

  /** Run `action`, first asking before throwing away unsaved edits. */
  const guardUnsaved = (action: () => void) => {
    if (panelOpen && step === 'review' && dirty) {
      setConfirm({
        message: 'You have unsaved edits. If you continue they are lost.',
        confirmLabel: 'Discard edits',
        onConfirm: action,
      });
    } else {
      action();
    }
  };

  const startNew = () =>
    guardUnsaved(() => {
      reset();
      setPanelOpen(true);
    });

  const startEdit = (id: string) => guardUnsaved(() => openEdit(id));

  const openEdit = (id: string) => {
    reset();
    setPanelOpen(true);
    void run('load', async () => {
      const detail = await getAssistant(id);
      const f = formOf(detail);
      setForm(f);
      setSavedId(detail.id);
      setSaved(JSON.stringify(body(f)));
      setCanUndo(canUndoFrom(detail));
      setStep('review');
    });
  };

  const toggleLang = (l: AssistantLanguage) =>
    set({
      languages: form.languages.includes(l)
        ? form.languages.filter((x) => x !== l)
        : [...form.languages, l],
    });

  const doDraft = () =>
    run('draft', async () => {
      const { draft } = await draftAssistant(request.trim(), form.languages, answers);
      setForm(formOf(draft));
      setRefused(Array.isArray(draft.refused) ? draft.refused.filter((r) => typeof r === 'string' && r) : []);
      setResults(null);
      setStep('review');
    });

  /** Save the editor; returns the assistant's id, or undefined on failure. */
  const save = async (): Promise<string> => {
    const payload = body(form);
    let detail: AssistantDetail;
    if (savedId) detail = await updateAssistant(savedId, payload);
    else detail = await createAssistant(payload);
    setSavedId(detail.id);
    setSaved(JSON.stringify(payload));
    setCanUndo(canUndoFrom(detail));
    await refresh();
    return detail.id;
  };

  const doSave = () =>
    run('save', async () => {
      const wasActive = !!savedId && savedId === activeId;
      await save();
      setNotice(null);
      toast.success(
        wasActive ? 'Saved. Your edits are in use.' : 'Saved. Press Use this assistant to start with it.',
      );
    });

  /** Test and Suggest changes need the saved version: save first, and say so. */
  const withSavedEdits = (message: string, work: (id: string) => Promise<void>) => {
    const go = () =>
      run('test-or-revise', async () => {
        const needsSave = !savedId || dirty;
        const id = needsSave ? await save() : savedId!;
        if (needsSave) setNotice(message);
        await work(id);
      });
    if ((!savedId || dirty) && savedId && savedId === activeId) {
      setConfirm({
        message: 'This assistant is in use. Your edits work as soon as they are saved.',
        confirmLabel: 'Save and continue',
        onConfirm: () => void go(),
      });
      return;
    }
    return go();
  };

  const doTest = () =>
    withSavedEdits('Saved your edits first so they can be tested.', async (id) => {
      setPending('test');
      const { results } = await testAssistant(id);
      setResults(results);
    });

  const doRevise = () =>
    withSavedEdits('Saved your edits first so changes can be suggested.', async (id) => {
      setPending('revise');
      const { soul } = await reviseAssistant(id, feedback.trim());
      setProposal(soul);
    });

  const doUse = (id: string) =>
    run('activate', async () => {
      await activate(id);
      await refresh();
      toast.success('This assistant is in use now.');
    });

  const doUndo = () =>
    run('undo', async () => {
      if (!savedId) return;
      const detail = await undoAssistant(savedId);
      const f = formOf(detail);
      setForm(f);
      setSaved(JSON.stringify(body(f)));
      setCanUndo(canUndoFrom(detail));
      setResults(null);
      await refresh();
    });

  const doDelete = (id: string, name: string) => {
    setConfirm({
      message: `Delete "${name}"? This cannot be undone.`,
      confirmLabel: 'Delete',
      onConfirm: () =>
        void run('delete', async () => {
          await deleteAssistant(id);
          if (id === savedId) reset();
          await refresh();
        }),
    });
  };

  const onRetryAge = useCallback(() => revokeAdult(), [revokeAdult]);
  const soulTooLong = form.soul.length > MAX_SOUL_CHARS;
  const canSave =
    !busy && !!form.name.trim() && !!form.soul.trim() && !soulTooLong && form.languages.length > 0;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-3xl mx-auto px-4 py-6 flex flex-col gap-6">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold" style={{ color: 'var(--color-text)' }}>
              Assistants
            </h1>
            <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
              Choose who you chat and talk with, or create your own. Nothing changes until you
              press Use this one.
            </p>
          </div>
          <button type="button" className="oj-btn" onClick={startNew} disabled={busy}>
            <Plus size={14} /> Create new assistant
          </button>
        </header>

        {error != null && !panelOpen && (
          <ErrorCard error={error} onRetry={retry} onConfirmAge={onRetryAge} />
        )}

        <section aria-label="Your assistants">
          {listLoading && assistants.length === 0 ? (
            <p role="status" aria-live="polite" className="text-sm flex items-center gap-2" style={{ color: 'var(--color-text-secondary)' }}>
              <Loader2 size={14} className="animate-spin" /> Loading assistants...
            </p>
          ) : assistants.length === 0 ? (
            <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>
              No assistants could be loaded. Check that the app server is running.
            </p>
          ) : (
            <ul className="grid gap-3 sm:grid-cols-2">
              {assistants.map((a) => (
                <AssistantCard
                  key={a.id}
                  assistant={a}
                  active={a.id === activeId}
                  busy={busy}
                  onUse={() => void doUse(a.id)}
                  onEdit={() => startEdit(a.id)}
                  onDelete={() => doDelete(a.id, a.name)}
                />
              ))}
            </ul>
          )}
        </section>

        {panelOpen && (
          <section
            aria-label={savedId ? 'Edit assistant' : 'Create assistant'}
            className="p-4 rounded-xl flex flex-col gap-4"
            style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold" style={{ color: 'var(--color-text)' }}>
                {savedId ? 'Edit assistant' : 'Create new assistant'}
              </h2>
              <button type="button" className="oj-btn" onClick={() => guardUnsaved(reset)} disabled={busy}>
                Close
              </button>
            </div>

            {error != null && <ErrorCard error={error} onRetry={retry} onConfirmAge={onRetryAge} />}
            {pending === 'load' && (
              <p role="status" aria-live="polite" className="text-sm flex items-center gap-2" style={{ color: 'var(--color-text-secondary)' }}>
                <Loader2 size={14} className="animate-spin" /> Loading...
              </p>
            )}

            {step === 'ask' && pending !== 'load' && (
              <div className="flex flex-col gap-3">
                <label htmlFor="asst-request" className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                  What should it do and who is it for?
                </label>
                <textarea
                  id="asst-request"
                  rows={4}
                  maxLength={2000}
                  value={request}
                  onChange={(e) => setRequest(e.target.value)}
                  className="rounded-lg p-2 text-sm"
                  style={fieldStyle}
                />
                <LanguageFields languages={form.languages} onToggle={toggleLang} idPrefix="ask-lang" />
                <details>
                  <summary className="text-sm cursor-pointer" style={{ color: 'var(--color-text-secondary)' }}>
                    Tell me more (optional)
                  </summary>
                  <div className="flex flex-col gap-2 mt-2">
                    {(
                      [
                        ['exam', 'Which exam or goal?'],
                        ['hours_per_day', 'Hours of study per day'],
                        ['weak_topics', 'Topics that are hard for the student'],
                      ] as const
                    ).map(([key, label]) => (
                      <div key={key} className="flex flex-col gap-1">
                        <label htmlFor={`asst-ans-${key}`} className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                          {label}
                        </label>
                        <input
                          id={`asst-ans-${key}`}
                          maxLength={300}
                          value={answers[key] ?? ''}
                          onChange={(e) => setAnswers((a) => ({ ...a, [key]: e.target.value }))}
                          className="rounded-lg p-2 text-sm"
                          style={fieldStyle}
                        />
                      </div>
                    ))}
                  </div>
                </details>
                <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                  Your description is sent to Google Gemini to write the draft.
                </p>
                <div>
                  <button
                    type="button"
                    className="oj-btn"
                    onClick={() => void doDraft()}
                    disabled={busy || !adultConfirmed || !request.trim() || form.languages.length === 0}
                  >
                    {pending === 'draft' ? (
                      <>
                        <Loader2 size={14} className="animate-spin" /> Drafting...
                      </>
                    ) : (
                      'Draft it'
                    )}
                  </button>
                </div>
              </div>
            )}

            {step === 'review' && (
              <div className="flex flex-col gap-4">
                <RefusedNotice items={refused} />
                <div className="flex flex-col gap-1">
                  <label htmlFor="asst-name" className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                    Name
                  </label>
                  <input
                    id="asst-name"
                    maxLength={60}
                    value={form.name}
                    onChange={(e) => set({ name: e.target.value })}
                    className="rounded-lg p-2 text-sm"
                    style={fieldStyle}
                  />
                </div>
                <div className="flex flex-col gap-1">
                  <label htmlFor="asst-desc" className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                    Description
                  </label>
                  <input
                    id="asst-desc"
                    maxLength={300}
                    value={form.description}
                    onChange={(e) => set({ description: e.target.value })}
                    className="rounded-lg p-2 text-sm"
                    style={fieldStyle}
                  />
                </div>
                {form.starters.length > 0 && (
                  <div>
                    <p className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                      Starter questions
                    </p>
                    <ul className="list-disc pl-5 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                      {form.starters.map((s) => (
                        <li key={s}>{s}</li>
                      ))}
                    </ul>
                  </div>
                )}
                <div className="flex flex-col gap-1">
                  <label htmlFor="asst-soul" className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                    Instructions (how it behaves)
                  </label>
                  <textarea
                    id="asst-soul"
                    rows={12}
                    value={form.soul}
                    onChange={(e) => set({ soul: e.target.value })}
                    aria-describedby="asst-soul-count"
                    className="rounded-lg p-2 text-sm font-mono"
                    style={fieldStyle}
                  />
                  <span
                    id="asst-soul-count"
                    className="text-xs"
                    style={{ color: soulTooLong ? 'var(--color-error)' : 'var(--color-text-tertiary)' }}
                  >
                    {form.soul.length} / {MAX_SOUL_CHARS} characters
                    {soulTooLong ? ' (too long, shorten it to save)' : ''}
                  </span>
                </div>
                <LanguageFields languages={form.languages} onToggle={toggleLang} idPrefix="edit-lang" />
                <label className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-text)' }}>
                  <input
                    type="checkbox"
                    checked={form.webSearch}
                    onChange={(e) => set({ webSearch: e.target.checked })}
                  />
                  Allow web search (sends questions to free search engines)
                </label>

                <div className="flex flex-wrap gap-2">
                  <button type="button" className="oj-btn" disabled={!canSave} onClick={() => void doSave()}>
                    {pending === 'save'
                      ? 'Saving...'
                      : dirty || !savedId
                        ? savedId && savedId === activeId
                          ? 'Save and use'
                          : 'Save'
                        : 'Saved'}
                  </button>
                  <button type="button" className="oj-btn" disabled={!canSave} onClick={() => void doTest()}>
                    {pending === 'test' ? (
                      <>
                        <Loader2 size={14} className="animate-spin" /> Testing...
                      </>
                    ) : (
                      'Test it'
                    )}
                  </button>
                  {savedId && (
                    <button
                      type="button"
                      className="oj-btn"
                      disabled={busy || dirty || savedId === activeId}
                      onClick={() => void doUse(savedId)}
                      title={dirty ? 'Save your changes first' : undefined}
                    >
                      {savedId === activeId ? 'In use' : 'Use this assistant'}
                    </button>
                  )}
                  {savedId && canUndo && (
                    <button type="button" className="oj-btn" disabled={busy} onClick={() => void doUndo()}>
                      Undo last change
                    </button>
                  )}
                </div>
                {savedId && savedId === activeId && (
                  <div className="flex flex-wrap items-center gap-2 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                    What next?
                    <button type="button" className="oj-btn" onClick={() => navigate('/')}>
                      Chat with it
                    </button>
                    <button type="button" className="oj-btn" onClick={() => navigate('/study')}>
                      Give it books to read
                    </button>
                  </div>
                )}

                <div role="status" aria-live="polite">
                  {notice && (
                    <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                      {notice}
                    </p>
                  )}
                  {pending === 'test-or-revise' || pending === 'test' || pending === 'revise' ? (
                    <span className="sr-only">Working...</span>
                  ) : null}
                </div>

                {results && (
                  <div className="flex flex-col gap-3" aria-label="Test results" aria-live="polite">
                    <h3 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
                      Test results
                    </h3>
                    {results.map((r, i) => (
                      <div
                        key={i}
                        className="p-3 rounded-lg text-sm"
                        style={{ border: '1px solid var(--color-border)', background: 'var(--color-bg)' }}
                      >
                        <p className="font-medium" style={{ color: 'var(--color-text)' }}>
                          Question: {r.prompt}
                        </p>
                        <p className="whitespace-pre-wrap my-1" style={{ color: 'var(--color-text-secondary)' }}>
                          {r.answer}
                        </p>
                        <ul className="text-xs">
                          {r.checks.map((c, j) => (
                            <CheckItem key={j} check={c} />
                          ))}
                        </ul>
                        <p
                          className="text-xs font-semibold mt-1"
                          style={{ color: r.passed ? 'var(--color-success)' : 'var(--color-error)' }}
                        >
                          {r.passed ? 'Passed' : 'Failed'}
                        </p>
                      </div>
                    ))}
                  </div>
                )}

                <div className="flex flex-col gap-2">
                  <label htmlFor="asst-feedback" className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                    Ask for changes
                  </label>
                  <textarea
                    id="asst-feedback"
                    rows={2}
                    maxLength={1000}
                    value={feedback}
                    onChange={(e) => setFeedback(e.target.value)}
                    placeholder="For example: be shorter, and always give one example."
                    className="rounded-lg p-2 text-sm"
                    style={fieldStyle}
                  />
                  <div>
                    <button
                      type="button"
                      className="oj-btn"
                      disabled={busy || !feedback.trim() || !canSave}
                      onClick={() => void doRevise()}
                    >
                      {pending === 'revise' ? 'Revising...' : 'Suggest changes'}
                    </button>
                  </div>
                  {proposal !== null && (
                    <div
                      className="p-3 rounded-lg"
                      style={{ border: '1px solid var(--color-accent)', background: 'var(--color-bg)' }}
                    >
                      <p className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                        Proposed instructions
                      </p>
                      <pre
                        className="text-xs whitespace-pre-wrap my-2"
                        style={{ color: 'var(--color-text-secondary)' }}
                      >
                        {proposal}
                      </pre>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          className="oj-btn"
                          onClick={() => {
                            set({ soul: proposal });
                            setProposal(null);
                            setFeedback('');
                            setResults(null);
                          }}
                        >
                          Accept
                        </button>
                        <button type="button" className="oj-btn" onClick={() => setProposal(null)}>
                          Reject
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}
          </section>
        )}
      </div>
      {confirm && (
        <ConfirmDialog
          message={confirm.message}
          confirmLabel={confirm.confirmLabel}
          onCancel={() => setConfirm(null)}
          onConfirm={() => {
            const action = confirm.onConfirm;
            setConfirm(null);
            action();
          }}
        />
      )}
    </div>
  );
}
