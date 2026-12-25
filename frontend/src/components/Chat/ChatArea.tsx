import { Fragment, useRef, useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router';
import { MessageBubble } from './MessageBubble';
import { InputArea } from './InputArea';
import { StreamingDots } from './StreamingDots';
import { selectActiveAssistant, useAppStore } from '../../lib/store';
import { AssistantSwitcher } from '../Assistants/AssistantSwitcher';
import { assistantName } from '../../lib/assistants';
import { shouldAutoplayFinishedReply, useTtsStore } from '../../lib/tts';
import { stripThinkTags } from '../../lib/message-text';
import { isSpeakableReply } from '../../lib/chat/history';
import {
  continueTutorMessage,
  retryTutorMessage,
  sendTutorMessage,
} from '../../lib/chat/sendTutorMessage';
import { followUps, type FollowUp } from '../../lib/chat/follow-ups';
import { dueToday } from '../../lib/practice';
import { FollowUps } from './FollowUps';
import { toast } from 'sonner';
import { Sparkles, PanelRightOpen, PanelRightClose, Database, MessageSquare, X, FileDown, PencilLine } from 'lucide-react';
import { saveAsPdf } from '../../lib/export-pdf';
import { announceSaved, canSaveFiles, saveAnswers } from '../../lib/save-file';
import { listConnectors } from '../../lib/connectors-api';

function getGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

export function ChatArea() {
  const activeId = useAppStore((s) => s.activeId);
  const messages = useAppStore((s) => s.messages);
  const streamState = useAppStore((s) => s.streamState);
  const systemPanelOpen = useAppStore((s) => s.systemPanelOpen);
  const developerMode = useAppStore((s) => s.settings.developerMode);
  const toggleSystemPanel = useAppStore((s) => s.toggleSystemPanel);
  const activeAssistant = useAppStore(selectActiveAssistant);
  const switchNotes = useAppStore((s) => (s.activeId ? s.assistantSwitchNotes[s.activeId] : undefined));
  const isTutor = !activeAssistant || activeAssistant.builtin;
  const navigate = useNavigate();
  const listRef = useRef<HTMLDivElement>(null);
  const shouldAutoScroll = useRef(true);
  const wasStreaming = useRef(false);
  const lastScrollTop = useRef(0);
  const isCurrentChatStreaming = streamState.isStreaming && streamState.conversationId === activeId;

  // Autoplay: speak a reply once it is finished, never while it streams -- a
  // partial sentence would be synthesized and then cut off by the next chunk.
  // autoSpokenId fences the message so re-renders cannot repeat it.
  const voiceOutputEnabled = useAppStore((s) => s.settings.voiceOutputEnabled);
  const voiceAutoplay = useAppStore((s) => s.settings.voiceAutoplay);
  // Conversation mode always speaks replies, whatever the autoplay settings.
  const conversationMode = useAppStore((s) => s.conversationMode);
  const speakReplies = (voiceOutputEnabled && voiceAutoplay) || conversationMode;
  // Probe the backend as soon as voice output is switched on. Without this the
  // first reply could never autoplay: `available` is only set by ensureHealth,
  // which until now ran solely from the per-message read-aloud button -- and
  // that button does not exist until a reply is already on screen.
  useEffect(() => {
    if (!voiceOutputEnabled && !conversationMode) return;
    useTtsStore.getState().ensureHealth();
  }, [voiceOutputEnabled, conversationMode]);

  // Speak on the falling edge of a stream -- the moment a reply finishes -- and
  // never merely because a finished reply happens to be on screen. Opening the
  // app or switching conversations would otherwise read stale history aloud,
  // and browsers block that anyway: playback with no preceding user gesture is
  // rejected outright, so the failure would be silent in both senses.
  const streamingConversationRef = useRef<string | null>(null);
  // Start speaking as soon as the answer begins to arrive, not when it ends.
  const liveSpeechRef = useRef<{
    id: string;
    update: (content: string) => void;
    end: (content?: string) => void;
  } | null>(null);
  const ttsAvailableNow = useTtsStore((s) => s.available);
  useEffect(() => {
    const last = messages[messages.length - 1];
    const live = liveSpeechRef.current;
    if (live && (!isCurrentChatStreaming || last?.id !== live.id)) {
      // The reply is complete (or was left behind): speak what remains.
      const finished = messages.find((m) => m.id === live.id);
      live.end(finished ? stripThinkTags(finished.content) : undefined);
      liveSpeechRef.current = null;
    }
    if (!speakReplies || !isCurrentChatStreaming || !streamState.content) return;
    // Live voice replies are already spoken by the live session.
    if (!last || last.role !== 'assistant' || last.live) return;
    const content = stripThinkTags(streamState.content);
    if (liveSpeechRef.current) {
      liveSpeechRef.current.update(content);
      return;
    }
    const tts = useTtsStore.getState();
    if (ttsAvailableNow !== true) {
      void tts.ensureHealth();
      return;
    }
    if (tts.autoSpokenId === last.id) return;
    tts.markAutoSpoken(last.id);
    liveSpeechRef.current = { id: last.id, ...tts.speakLive(last.id) };
    liveSpeechRef.current.update(content);
  }, [messages, streamState.content, isCurrentChatStreaming, speakReplies, ttsAvailableNow]);

  useEffect(() => {
    const last = messages[messages.length - 1];
    const tts = useTtsStore.getState();
    const justFinished = shouldAutoplayFinishedReply(
      streamingConversationRef.current,
      activeId,
      streamState.isStreaming,
      last,
      tts.autoSpokenId,
    );
    streamingConversationRef.current = isCurrentChatStreaming ? activeId : null;

    if (!justFinished) return;
    if (!speakReplies) return;

    if (!last || last.role !== 'assistant' || last.live || activeId === null) return;

    // Model loading may still be in flight when a fast reply completes. Wait
    // for the probe, then confirm that this is still the active finished reply.
    const completedConversationId = activeId;
    const completedMessageId = last.id;
    void tts.ensureHealth().then(() => {
      const app = useAppStore.getState();
      const currentTts = useTtsStore.getState();
      const currentLast = app.messages[app.messages.length - 1];
      if (app.activeId !== completedConversationId || app.streamState.isStreaming) return;
      const stillSpeaking =
        (app.settings.voiceOutputEnabled && app.settings.voiceAutoplay) || app.conversationMode;
      if (!stillSpeaking) return;
      if (currentLast?.id !== completedMessageId || currentTts.available !== true) return;
      if (currentTts.autoSpokenId === completedMessageId) return;
      // Failed, blocked and empty replies are never read out as answers.
      // Nor is a reply the user interrupted.
      if (!isSpeakableReply(currentLast) || currentLast.stopped) return;

      const text = stripThinkTags(currentLast.content);
      currentTts.markAutoSpoken(completedMessageId);
      void currentTts.speak(completedMessageId, text);
    });
  }, [activeId, messages, streamState.isStreaming, isCurrentChatStreaming, speakReplies]);
  const currentStreamContent = isCurrentChatStreaming ? streamState.content : '';

  // Check if any data sources are connected
  const [hasConnectedSources, setHasConnectedSources] = useState<boolean | null>(null);
  const [bannerDismissed, setBannerDismissed] = useState(false);

  useEffect(() => {
    listConnectors()
      .then((list) => setHasConnectedSources(list.some((c) => c.connected)))
      .catch(() => setHasConnectedSources(null));
  }, []);

  useEffect(() => {
    // Sending a message always pins the view to the bottom, even if the
    // user had scrolled up to read earlier messages.
    if (isCurrentChatStreaming && !wasStreaming.current) {
      shouldAutoScroll.current = true;
    }
    wasStreaming.current = isCurrentChatStreaming;
    if (shouldAutoScroll.current && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, currentStreamContent, isCurrentChatStreaming]);

  const handleScroll = () => {
    if (!listRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = listRef.current;
    const distance = scrollHeight - scrollTop - clientHeight;
    const scrolledUp = scrollTop < lastScrollTop.current;
    lastScrollTop.current = scrollTop;
    if (scrolledUp && distance >= 1) {
      // Any upward scroll away from the bottom stops autoscroll immediately,
      // so streaming content never fights the user (no jitter). Sub-1px
      // upward movement (elastic bounce settling at the bottom) is ignored.
      shouldAutoScroll.current = false;
    } else if (!scrolledUp) {
      // Re-engage when scrolled back to the bottom. < 2 rather than < 1:
      // at fractional zoom levels the at-bottom residual can reach 1px,
      // which would otherwise leave autoscroll permanently disengaged.
      shouldAutoScroll.current = distance < 2;
    }
  };

  const handleRetry = useCallback(async (messageId: string) => {
    const { activeId: conversationId, selectedModel } = useAppStore.getState();
    if (!conversationId) return;
    if (!selectedModel) {
      toast.error('Pick a model first (⌘K)');
      return;
    }
    const result = await retryTutorMessage(conversationId, messageId, selectedModel);
    if (result.status === 'images-missing') {
      toast.error(
        'The images for this question are no longer available. Attach them again and send it.',
      );
    }
  }, []);

  const handleContinue = useCallback(() => {
    const { activeId: conversationId, selectedModel } = useAppStore.getState();
    if (!conversationId) return;
    if (!selectedModel) {
      toast.error('Pick a model first (⌘K)');
      return;
    }
    void continueTutorMessage(conversationId, selectedModel);
  }, []);

  const handleFollowUp = useCallback((item: FollowUp) => {
    const { activeId: conversationId, selectedModel, setComposerDraft } = useAppStore.getState();
    if (item.draft) {
      setComposerDraft(item.draft);
      return;
    }
    if (!conversationId || !item.send) return;
    if (!selectedModel) {
      toast.error('Pick a model first (⌘K)');
      return;
    }
    void sendTutorMessage({
      conversationId,
      model: selectedModel,
      content: item.send,
      hint: item.hint,
    });
  }, []);

  const isEmpty = messages.length === 0 && !isCurrentChatStreaming;

  // Questions waiting in the mistake book, for the button on the start screen.
  const [due, setDue] = useState(0);
  useEffect(() => {
    if (!isEmpty || !isTutor) return;
    let shown = true;
    void dueToday().then((count) => shown && setDue(count));
    return () => {
      shown = false;
    };
  }, [isEmpty, isTutor]);

  const PanelIcon = systemPanelOpen ? PanelRightClose : PanelRightOpen;

  return (
    <div className="flex flex-col h-full">
      {/* Toggle bar */}
      <div className="flex items-center justify-between gap-2 px-3 py-1.5 shrink-0">
        <AssistantSwitcher />
        <div className="flex items-center gap-1">
        {!isEmpty && !isCurrentChatStreaming && (
          <button
            type="button"
            onClick={() => {
              const answers = messages.flatMap((m, i) =>
                m.role === 'assistant'
                  ? [{ messageId: m.id, question: messages[i - 1]?.role === 'user' ? messages[i - 1].content : undefined }]
                  : [],
              );
              const title = messages[0]?.content.slice(0, 60) || 'Tutor notes';
              if (canSaveFiles()) {
                void announceSaved(saveAnswers(title, answers));
                return;
              }
              void saveAsPdf(title, answers).catch(() =>
                toast.error('Could not open the print dialog.'),
              );
            }}
            className="p-1.5 rounded-md transition-colors cursor-pointer"
            style={{ color: 'var(--color-text-tertiary)' }}
            title="Save this chat as PDF"
            aria-label="Save chat as PDF"
          >
            <FileDown size={16} />
          </button>
        )}
        {developerMode && (
        <button
          onClick={toggleSystemPanel}
          className="p-1.5 rounded-md transition-colors cursor-pointer"
          style={{ color: 'var(--color-text-tertiary)' }}
          title={`${systemPanelOpen ? 'Hide' : 'Show'} system panel (${navigator.platform.includes('Mac') ? '⌘' : 'Ctrl'}+I)`}
        >
          <PanelIcon size={16} />
        </button>
        )}
        </div>
      </div>

      {/* Data sources banner */}
      {developerMode && hasConnectedSources === false && !bannerDismissed && (
        <div
          className="mx-4 mb-2 flex items-center gap-3 px-4 py-3 rounded-lg text-sm shrink-0"
          style={{
            background: 'var(--color-accent-subtle)',
            border: '1px solid var(--color-border)',
          }}
        >
          <Database size={16} style={{ color: 'var(--color-accent)', flexShrink: 0 }} />
          <span style={{ color: 'var(--color-text-secondary)', flex: 1 }}>
            Connect your data sources (Gmail, iMessage, Slack, etc.) to get personalized answers.
          </span>
          <button
            onClick={() => navigate('/data-sources')}
            className="px-3 py-1 rounded text-xs font-medium cursor-pointer"
            style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)', border: 'none' }}
          >
            Connect
          </button>
          <button
            onClick={() => setBannerDismissed(true)}
            className="p-1 rounded cursor-pointer"
            style={{ color: 'var(--color-text-tertiary)', background: 'transparent', border: 'none' }}
          >
            <X size={14} />
          </button>
        </div>
      )}
      <div
        ref={listRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto"
      >
        {isEmpty ? (
          <div className="flex flex-col items-center justify-center h-full px-4">
            <div
              className="w-12 h-12 rounded-2xl flex items-center justify-center mb-4"
              style={{ background: 'var(--color-accent-subtle)', color: 'var(--color-accent)' }}
            >
              <Sparkles size={24} />
            </div>
            <h2 className="text-xl font-semibold mb-2" style={{ color: 'var(--color-text)' }}>
              {getGreeting()}
            </h2>
            <p className="text-sm text-center max-w-sm mb-6" style={{ color: 'var(--color-text-secondary)' }}>
              {isTutor
                ? 'Your JEE Physics, Chemistry and Maths tutor, for adults (18+). Type a question or attach a photo of one.'
                : `${assistantName(activeAssistant)}: ${activeAssistant?.description || 'your assistant'} (adults, 18+). Type a message to start.`}
            </p>

            {/* Quick action hints */}
            <div className="flex flex-wrap justify-center gap-3">
              <button
                onClick={() => navigate(developerMode ? '/data-sources' : '/study')}
                className="flex items-center gap-2 px-4 py-2.5 rounded-lg text-xs cursor-pointer transition-colors"
                style={{
                  background: 'var(--color-bg-secondary)',
                  border: '1px solid var(--color-border)',
                  color: 'var(--color-text-secondary)',
                }}
                onMouseEnter={(e) => (e.currentTarget.style.borderColor = 'var(--color-accent)')}
                onMouseLeave={(e) => (e.currentTarget.style.borderColor = 'var(--color-border)')}
              >
                <Database size={14} style={{ color: 'var(--color-accent)' }} />
                {developerMode ? 'Connect Data Sources' : 'Add study material'}
              </button>
              {isTutor && (
              <button
                onClick={() => navigate('/practice')}
                className="flex items-center gap-2 px-4 py-2.5 rounded-lg text-xs cursor-pointer transition-colors"
                style={{
                  background: 'var(--color-bg-secondary)',
                  border: '1px solid var(--color-border)',
                  color: 'var(--color-text-secondary)',
                }}
                onMouseEnter={(e) => (e.currentTarget.style.borderColor = 'var(--color-accent)')}
                onMouseLeave={(e) => (e.currentTarget.style.borderColor = 'var(--color-border)')}
              >
                <PencilLine size={14} style={{ color: 'var(--color-accent)' }} />
                {due ? `Practice: ${due} to review today` : 'Practise questions'}
              </button>
              )}
              {developerMode && (
              <button
                onClick={() => { navigate('/data-sources'); setTimeout(() => window.dispatchEvent(new CustomEvent('switch-tab', { detail: 'messaging' })), 100); }}
                className="flex items-center gap-2 px-4 py-2.5 rounded-lg text-xs cursor-pointer transition-colors"
                style={{
                  background: 'var(--color-bg-secondary)',
                  border: '1px solid var(--color-border)',
                  color: 'var(--color-text-secondary)',
                }}
                onMouseEnter={(e) => (e.currentTarget.style.borderColor = 'var(--color-accent)')}
                onMouseLeave={(e) => (e.currentTarget.style.borderColor = 'var(--color-border)')}
              >
                <MessageSquare size={14} style={{ color: 'var(--color-accent)' }} />
                Set Up Messaging Channels
              </button>
              )}
            </div>
          </div>
        ) : (
          <div className="max-w-[var(--chat-max-width)] mx-auto px-4 py-6">
            {messages.map((msg, i) => {
              const isLastAssistant =
                i === messages.length - 1 && msg.role === 'assistant';
              // Only the latest reply can be retried or continued.
              const canAct = isLastAssistant && !streamState.isStreaming && !msg.isResearch;
              return (
                <Fragment key={msg.id}>
                  <MessageBubble
                    message={msg}
                    isLive={isLastAssistant && isCurrentChatStreaming}
                    onRetry={canAct ? handleRetry : undefined}
                    onContinue={canAct ? handleContinue : undefined}
                  />
                  {canAct && isTutor && !conversationMode && (
                    <FollowUps items={followUps(messages[i - 1], msg)} onChoose={handleFollowUp} />
                  )}
                  {switchNotes
                    ?.filter((n) => n.afterMessageId === msg.id)
                    .map((n, k) => (
                      <p
                        key={k}
                        role="status"
                        data-testid="assistant-switch-note"
                        className="text-center text-xs my-3"
                        style={{ color: 'var(--color-text-tertiary)' }}
                      >
                        Now chatting with {n.name}
                      </p>
                    ))}
                </Fragment>
              );
            })}
            {(() => {
              if (!isCurrentChatStreaming || streamState.content !== '') return null;
              // For research messages the ResearchTimeline handles its own
              // pre-content loading state — suppress the generic dots.
              const last = messages[messages.length - 1];
              if (last?.role === 'assistant' && last.isResearch) return null;
              return (
                <div className="flex justify-start mb-4">
                  <StreamingDots phase={streamState.phase} />
                </div>
              );
            })()}
          </div>
        )}
      </div>
      <InputArea />
    </div>
  );
}
