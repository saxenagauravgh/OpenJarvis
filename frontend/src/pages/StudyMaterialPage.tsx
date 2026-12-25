import { useCallback, useEffect, useState } from 'react';
import { ResearchTopic } from '../components/Study/ResearchTopic';
import { StudyFolder } from '../components/Study/StudyFolder';
import { Suggestions } from '../components/Study/Suggestions';
import { CARD, FIELD, SOFT, TEXT } from '../components/Study/styles';
import { StudyDocuments } from '../components/StudyDocuments';
import { UploadForm } from '../components/UploadForm';
import { DEFAULT_ASSISTANT_ID } from '../lib/assistants';
import { useResearch } from '../lib/research';
import { useAppStore } from '../lib/store';

/** What an assistant can look things up in: files, a folder and web notes. */
export function StudyMaterialPage() {
  const assistants = useAppStore((s) => s.assistants);
  const active = useAppStore((s) => s.activeAssistantId);
  const [chosen, setChosen] = useState(active);
  const [version, setVersion] = useState(0);
  const changed = useCallback(() => setVersion((n) => n + 1), []);

  // The chosen one may have been deleted, or the list may not be here yet.
  const assistant = assistants.some((a) => a.id === chosen) ? chosen : DEFAULT_ASSISTANT_ID;
  const tutor = assistant === DEFAULT_ASSISTANT_ID;
  const openResearch = useResearch((s) => s.open);
  useEffect(() => openResearch(assistant), [assistant, openResearch]);

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-2xl mx-auto">
        <header className="mb-6">
          <h1 className="text-lg font-semibold" style={TEXT}>
            Study Material
          </h1>
          <p className="text-sm mt-2" style={SOFT}>
            Add notes, books and question papers. Jarvis looks in them when you ask a question,
            and tells you the page. They are kept on this computer; the parts that match your
            question are sent to Google with it.
          </p>
          {assistants.length > 1 && (
            <label className="mt-4 flex items-center gap-2 text-sm" style={SOFT}>
              For
              <select
                value={assistant}
                onChange={(event) => setChosen(event.target.value)}
                className="min-w-0 rounded-lg px-2 py-1.5 text-sm cursor-pointer"
                style={FIELD}
              >
                {assistants.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </header>
        <div className="rounded-xl p-5" style={CARD}>
          <UploadForm key={assistant} simple assistant={assistant} onDone={changed} />
        </div>
        <StudyFolder key={`folder ${assistant}`} assistant={assistant} onChange={changed} />
        <ResearchTopic onSaved={changed} />
        <Suggestions key={`ideas ${assistant}`} assistant={assistant} version={version} />
        <StudyDocuments
          key={`files ${assistant}`}
          version={version}
          assistant={assistant}
          subjects={tutor}
        />
      </div>
    </div>
  );
}
