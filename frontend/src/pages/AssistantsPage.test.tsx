import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../lib/api', async (orig) => ({ ...(await orig<object>()), apiFetch: vi.fn() }));

// Server rendering only sees a store's initial state, so use a plain fake.
const fake = vi.hoisted(() => ({ state: {} as Record<string, unknown> }));
vi.mock('../lib/store', async (orig) => ({
  ...(await orig<object>()),
  useAppStore: Object.assign((selector: (s: unknown) => unknown) => selector(fake.state), {
    setState: (patch: object) => Object.assign(fake.state, patch),
  }),
}));

import { AssistantsPage } from './AssistantsPage';
import { WebPills } from '../components/Chat/WebPills';
import { ErrorCard } from '../components/Assistants/ErrorCard';
import { CheckItem, RefusedNotice } from '../components/Assistants/CheckItem';
import { ConfirmDialog } from '../components/Assistants/ConfirmDialog';
import { AssistantApiError, CUSTOM_FIXTURE, TUTOR_FIXTURE } from '../lib/assistants';

const page = (open = false) => renderToStaticMarkup(<AssistantsPage initialPanelOpen={open} />);

import { useAppStore } from '../lib/store';

beforeEach(() => {
  fake.state = {
    refreshAssistants: vi.fn(),
    activateAssistant: vi.fn(),
    revokeAdultConfirmation: vi.fn(),
    adultConfirmed: true,
    updateSettings: vi.fn(),
    settings: { webSearchEnabled: true, webAlways: false, webDeep: false, expertTeam: false },
  };
  useAppStore.setState({ assistants: [TUTOR_FIXTURE, CUSTOM_FIXTURE], activeAssistantId: 'jee-tutor' });
});

describe('Assistants page', () => {
  it('lists cards with badges and the right actions', () => {
    const html = page();
    expect(html).toContain('JEE Tutor');
    expect(html).toContain('Kitchen Helper');
    expect(html).toContain('Active');
    expect(html).toContain('Built-in');
    expect(html).toContain('In use');
    expect(html).toContain('Use this one');
    // Only the custom, inactive one can be edited or deleted.
    expect(html.match(/>Edit</g)).toHaveLength(1);
    expect(html.match(/>Delete</g)).toHaveLength(1);
    expect(html).toContain('Create new assistant');
  });

  it('shows the wizard question, languages and the Gemini notice', () => {
    const html = page(true);
    expect(html).toContain('What should it do and who is it for?');
    expect(html).toContain('English');
    expect(html).toContain('Hindi');
    expect(html).toContain('Hinglish');
    expect(html).toContain('Draft it');
    expect(html).toContain('sent to Google Gemini');
  });

  it('shows an error card in words', () => {
    const html = renderToStaticMarkup(
      <ErrorCard error={new AssistantApiError('busy', 429, 'busy', 'x')} />,
    );
    expect(html).toContain('role="alert"');
    expect(html).toContain('The service is busy');
  });
});

describe('pills per assistant', () => {
  const pills = () =>
    renderToStaticMarkup(
      <MemoryRouter>
        <WebPills />
      </MemoryRouter>,
    );

  it('shows Web, Deep and Expert team for the tutor', () => {
    const html = pills();
    expect(html).toContain('Web');
    expect(html).toContain('Deep');
    expect(html).toContain('Expert team');
  });

  it('hides them all for an assistant without those features', () => {
    useAppStore.setState({ activeAssistantId: 'cook' });
    const html = pills();
    expect(html).not.toContain('Expert team');
    expect(html).not.toContain('Deep');
    expect(html).not.toContain('>Web<');
  });

  it('shows only the web pills when only web search is on', () => {
    useAppStore.setState({
      assistants: [{ ...CUSTOM_FIXTURE, features: { ...CUSTOM_FIXTURE.features, web_search: true } }],
      activeAssistantId: 'cook',
    });
    const html = pills();
    expect(html).toContain('Deep');
    expect(html).not.toContain('Expert team');
  });
});

describe('assistant editor details', () => {
  it('offers the optional "Tell me more" answers', () => {
    const html = page(true);
    expect(html).toContain('Tell me more (optional)');
    expect(html).toContain('maxLength="300"');
    expect(html).toContain('Which exam or goal?');
  });

  it('says what was left out', () => {
    const html = renderToStaticMarkup(<RefusedNotice items={['I did not add medical advice.']} />);
    expect(html).toContain('What I left out');
    expect(html).toContain('I did not add medical advice.');
    expect(renderToStaticMarkup(<RefusedNotice items={[]} />)).toBe('');
  });

  it('shows NOT GRADED in words, with the reason', () => {
    const html = renderToStaticMarkup(
      <CheckItem check={{ label: 'Stays polite', passed: false, graded: false, reason: 'Grader was busy' }} />,
    );
    expect(html).toContain('NOT GRADED: Stays polite');
    expect(html).toContain('Grader was busy');
    expect(renderToStaticMarkup(<CheckItem check={{ label: 'a', passed: true }} />)).toContain('PASS');
  });

  it('renders an in-page confirm dialog', () => {
    const html = renderToStaticMarkup(
      <ConfirmDialog message="Delete it?" confirmLabel="Delete" onConfirm={() => {}} onCancel={() => {}} />,
    );
    expect(html).toContain('role="dialog"');
    expect(html).toContain('Delete it?');
    expect(html).toContain('Cancel');
  });
});
