import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ServerDownBannerView } from './ServerDownBanner';

const view = (props: Partial<Parameters<typeof ServerDownBannerView>[0]> = {}) =>
  renderToStaticMarkup(
    <ServerDownBannerView
      restarting={false}
      error=""
      canRestart
      developer={false}
      onRestart={() => {}}
      onChangeUrl={() => {}}
      {...props}
    />,
  );

it('offers a restart, not a port setting', () => {
  expect(view()).toContain('Restart Jarvis');
  expect(view()).not.toContain('Change URL');
  expect(view({ developer: true })).toContain('Change URL');
});

it('shows progress and keeps technical text behind Details', () => {
  const busy = view({ restarting: true });
  expect(busy).toContain('Jarvis is restarting');
  expect(busy).not.toContain('Restart Jarvis');
  const failed = view({ error: 'uv exited with 1' });
  expect(failed).toContain('could not restart');
  expect(failed.indexOf('<details')).toBeLessThan(failed.indexOf('uv exited with 1'));
});

it('does not offer to restart a server that is not its own', () => {
  expect(view({ canRestart: false })).not.toContain('Restart Jarvis');
  expect(view({ canRestart: false })).toContain('Change URL');
});
