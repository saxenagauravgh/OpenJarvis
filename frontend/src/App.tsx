import { useEffect, useState, useCallback, useRef } from 'react';
import { Routes, Route } from 'react-router';
import { Layout } from './components/Layout';
import { ChatPage } from './pages/ChatPage';
import { DashboardPage } from './pages/DashboardPage';
import { SettingsPage } from './pages/SettingsPage';
import { GetStartedPage } from './pages/GetStartedPage';
import { AgentsPage } from './pages/AgentsPage';
import { AssistantsPage } from './pages/AssistantsPage';
import { PracticePage } from './pages/PracticePage';
import { TestPage } from './pages/TestPage';
import { QuestionBankPage } from './pages/QuestionBankPage';
import { QuestionFilePage } from './pages/QuestionFilePage';
import { WorksheetPage } from './pages/WorksheetPage';
import { WorksheetsPage } from './pages/WorksheetsPage';
import { DataSourcesPage } from './pages/DataSourcesPage';
import { StudyMaterialPage } from './pages/StudyMaterialPage';
import { LogsPage } from './pages/LogsPage';
import { CommandPalette } from './components/CommandPalette';
import { SetupScreen } from './components/SetupScreen';
import { Toaster } from './components/ui/sonner';
import { toast } from 'sonner';
import { startChatBackups } from './lib/chat-backup';
import { setStorageFullListener, useAppStore } from './lib/store';
import { fetchModels, fetchServerInfo, fetchSavings, isTauri } from './lib/api';
import { AgeGate } from './components/AgeGate';
import { GeminiKeyDialog } from './components/GeminiKeyDialog';
import { hasGeminiKey } from './lib/gemini-key';
import { setSpeechSpeed } from './lib/tts';
import { track, hashId } from './lib/analytics';

export default function App() {
  const [setupDone, setSetupDone] = useState(!isTauri());
  const handleSetupReady = useCallback(() => {
    setSetupDone(true);
    // Only fire once per install — guard against setup screen re-appearing
    // on reinstalls or dev reloads.
    if (!localStorage.getItem('oj-setup-completed')) {
      localStorage.setItem('oj-setup-completed', '1');
      track('setup_completed', { preset: 'default' });
    }
  }, []);
  const prevModelRef = useRef<string>('');
  const setModels = useAppStore((s) => s.setModels);
  const setModelsLoading = useAppStore((s) => s.setModelsLoading);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const setServerInfo = useAppStore((s) => s.setServerInfo);
  const setSavings = useAppStore((s) => s.setSavings);
  const settings = useAppStore((s) => s.settings);
  const commandPaletteOpen = useAppStore((s) => s.commandPaletteOpen);
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const adultConfirmed = useAppStore((s) => s.adultConfirmed);
  const confirmAdult = useAppStore((s) => s.confirmAdult);
  const developerMode = settings.developerMode;
  const keyDialogOpen = useAppStore((s) => s.keyDialogOpen);
  const setKeyDialogOpen = useAppStore((s) => s.setKeyDialogOpen);

  // Ask for the key once per launch if none is saved, instead of quietly
  // answering with the weak offline model.
  useEffect(() => {
    if (!setupDone || !adultConfirmed) return;
    let cancelled = false;
    void hasGeminiKey().then((found) => {
      if (!cancelled && !found) setKeyDialogOpen(true);
    });
    return () => { cancelled = true; };
  }, [setupDone, adultConfirmed, setKeyDialogOpen]);

  // Apply theme class to <html>
  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove('dark', 'light', 'hud');
    if (settings.theme === 'dark') root.classList.add('dark');
    else if (settings.theme === 'light') root.classList.add('light');
    // HUD is a dark theme with extra styling layered on top.
    else if (settings.theme === 'hud') root.classList.add('dark', 'hud');
  }, [settings.theme]);

  // Text size scales the whole interface (sizes are in rem).
  useEffect(() => {
    const sizes = { small: '14px', default: '', large: '18px' };
    document.documentElement.style.fontSize = sizes[settings.fontSize] ?? '';
  }, [settings.fontSize]);

  useEffect(() => {
    setSpeechSpeed(settings.voiceSpeed);
  }, [settings.voiceSpeed]);

  // A copy of the chats is kept outside the browser storage.
  useEffect(() => {
    if (!setupDone) return;
    setStorageFullListener(() =>
      toast.error('Jarvis has run out of room for chats. Delete some old ones to save new ones.', {
        duration: Infinity,
      }),
    );
    return startChatBackups();
  }, [setupDone]);

  // Sync overlay conversations into the main app
  const importOverlay = useAppStore((s) => s.importOverlayConversation);
  useEffect(() => {
    if (!isTauri()) return;
    importOverlay();
    const interval = setInterval(importOverlay, 5000);
    return () => clearInterval(interval);
  }, [importOverlay]);

  // Wait for desktop setup so a startup request cannot clear the models
  // SetupScreen loaded before handing off to chat.
  useEffect(() => {
    if (!setupDone) return;
    let cancelled = false;
    setModelsLoading(true);
    fetchModels()
      .then((m) => {
        if (!cancelled) setModels(m);
      })
      // Preserve models already loaded by setup if this refresh fails.
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setModelsLoading(false);
      });
    return () => { cancelled = true; };
  }, [setupDone, setModels, setModelsLoading]);

  // Fetch server info
  useEffect(() => {
    if (!setupDone) return;
    fetchServerInfo().then(setServerInfo).catch(() => {});
  }, [setupDone, setServerInfo]);

  // The server owns the assistant list and which one is active.
  const refreshAssistants = useAppStore((s) => s.refreshAssistants);
  useEffect(() => {
    if (!setupDone) return;
    void refreshAssistants();
  }, [setupDone, refreshAssistants]);

  // Poll savings
  useEffect(() => {
    const refresh = () =>
      fetchSavings()
        .then(setSavings)
        .catch(() => {});
    refresh();
    const interval = setInterval(refresh, 30000);
    return () => clearInterval(interval);
  }, [setSavings]);

  // Fire model_changed when the user switches models. First mount is
  // not a "change" — only emit when both prev and current are real and
  // differ.
  useEffect(() => {
    const prev = prevModelRef.current;
    const curr = selectedModel || '';
    prevModelRef.current = curr;
    if (!prev || !curr || prev === curr) return;
    void (async () => {
      const [fromHash, toHash] = await Promise.all([
        hashId(prev),
        hashId(curr),
      ]);
      track('model_changed', {
        from_model_hash: fromHash,
        to_model_hash: toHash,
      });
    })();
  }, [selectedModel]);

  // app_opened — one-shot per app launch, fires after analytics has had
  // a chance to initialize. platform + version are super-properties
  // registered in analytics.ts initAnalytics, so no per-call props needed.
  useEffect(() => {
    const t = setTimeout(() => {
      track('app_opened', {});
    }, 500);
    return () => clearTimeout(t);
  }, []);

  const toggleSystemPanel = useAppStore((s) => s.toggleSystemPanel);

  // Global keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (developerMode && (e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault();
        setCommandPaletteOpen(!commandPaletteOpen);
      }
      if (developerMode && (e.metaKey || e.ctrlKey) && e.key === 'i') {
        e.preventDefault();
        toggleSystemPanel();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [commandPaletteOpen, developerMode, setCommandPaletteOpen, toggleSystemPanel]);


  // Nothing else is shown until the user confirms they are an adult.
  if (!adultConfirmed) {
    return <AgeGate onConfirm={confirmAdult} />;
  }

  if (!setupDone) {
    return <SetupScreen onReady={handleSetupReady} />;
  }

  return (
    <>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<ChatPage />} />
          <Route path="dashboard" element={<DashboardPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="get-started" element={<GetStartedPage />} />
          <Route path="study" element={<StudyMaterialPage />} />
          <Route path="data-sources" element={<DataSourcesPage />} />
          <Route path="practice" element={<PracticePage />} />
          <Route path="worksheets" element={<WorksheetsPage />} />
          <Route path="worksheets/bank" element={<QuestionBankPage />} />
          <Route path="worksheets/bank/:file" element={<QuestionFilePage />} />
          <Route path="worksheets/tests/:number" element={<TestPage />} />
          <Route path="worksheets/:number" element={<WorksheetPage />} />
          <Route path="assistants" element={<AssistantsPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="logs" element={<LogsPage />} />
        </Route>
      </Routes>
      <Toaster position="bottom-right" />
      {commandPaletteOpen && <CommandPalette />}
      {keyDialogOpen && <GeminiKeyDialog />}
    </>
  );
}
