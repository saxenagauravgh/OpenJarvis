import { useCallback, useEffect, useMemo, useState } from 'react';
import { Loader2, Plus } from 'lucide-react';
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
} from '../lib/assistants';
import { AssistantCard } from '../components/Assistants/AssistantCard';
import { ErrorCard } from '../components/Assistants/ErrorCard';
import type {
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

export function AssistantsPage({ initialPanelOpen = false }: { initialPanelOpen?: boolean } = {}) {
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
    setError(null);
  };

  const startNew = () => {
    reset();
    setPanelOpen(true);
  };

  const startEdit = (id: string) => {
    reset();
    setPanelOpen(true);
    void run('load', async () => {
      const detail = await getAssistant(id);
      const f = formOf(detail);
      setForm(f);
      setSavedId(detail.id);
      setSaved(JSON.stringify(body(f)));
      setCanUndo((detail.history?.length ?? 0) > 1);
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
      const { draft } = await draftAssistant(request.trim(), form.languages);
      setForm(formOf(draft));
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
    setCanUndo((detail.history?.length ?? 0) > 1 || !!savedId);
    await refresh();
    return detail.id;
  };

  const doSave = () =>
    run('save', async () => {
      await save();
      toast.success('Saved. It is not active yet.');
    });

  const doTest = () =>
    run('test', async () => {
      const id = !savedId || dirty ? await save() : savedId;
      const { results } = await testAssistant(id);
      setResults(results);
    });

  const doRevise = () =>
    run('revise', async () => {
      const id = !savedId || dirty ? await save() : savedId;
      const { soul } = await reviseAssistant(id, feedback.trim());
      setProposal(soul);
    });

  const doUse = (id: string) =>
    run('activate', async () => {
      await activate(id);
      await refresh();
      toast.success('Assistant is now active.');
    });

  const doUndo = () =>
    run('undo', async () => {
      if (!savedId) return;
      const detail = await undoAssistant(savedId);
      const f = formOf(detail);
      setForm(f);
      setSaved(JSON.stringify(body(f)));
      setCanUndo((detail.history?.length ?? 0) > 1);
      setResults(null);
      await refresh();
    });

  const doDelete = (id: string, name: string) => {
    if (!window.confirm(`Delete "${name}"? This cannot be undone.`)) return;
    void run('delete', async () => {
      await deleteAssistant(id);
      if (id === savedId) reset();
      await refresh();
    });
  };

  const onRetryAge = useCallback(() => revokeAdult(), [revokeAdult]);
  const soulTooLong = form.soul.length > MAX_SOUL_CHARS;
  const canSave = !busy && !!form.name.trim() && !!form.soul.trim() && !soulTooLong;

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
            <p className="text-sm flex items-center gap-2" style={{ color: 'var(--color-text-secondary)' }}>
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
              <button type="button" className="oj-btn" onClick={reset} disabled={busy}>
                Close
              </button>
            </div>

            {error != null && <ErrorCard error={error} onRetry={retry} onConfirmAge={onRetryAge} />}
            {pending === 'load' && (
              <p className="text-sm flex items-center gap-2" style={{ color: 'var(--color-text-secondary)' }}>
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
                <fieldset className="flex flex-wrap gap-4">
                  <legend className="text-xs mb-1" style={{ color: 'var(--color-text-secondary)' }}>
                    Languages
                  </legend>
                  {LANGS.map((l) => (
                    <label key={l} className="flex items-center gap-1.5 text-sm" style={{ color: 'var(--color-text)' }}>
                      <input type="checkbox" checked={form.languages.includes(l)} onChange={() => toggleLang(l)} />
                      {LANGUAGE_LABELS[l]}
                    </label>
                  ))}
                </fieldset>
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
                    {pending === 'save' ? 'Saving...' : dirty || !savedId ? 'Save (stays inactive)' : 'Saved'}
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

                {results && (
                  <div className="flex flex-col gap-3" aria-label="Test results">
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
                          Prompt: {r.prompt}
                        </p>
                        <p className="whitespace-pre-wrap my-1" style={{ color: 'var(--color-text-secondary)' }}>
                          {r.answer}
                        </p>
                        <ul className="text-xs">
                          {r.checks.map((c, j) => (
                            <li key={j} style={{ color: c.passed ? 'var(--color-success)' : 'var(--color-error)' }}>
                              {c.passed ? 'PASS' : 'FAIL'}: {c.label}
                            </li>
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
    </div>
  );
}
