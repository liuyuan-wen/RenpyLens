// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { PluginActions, PluginSections } from './plugin-contributions';

const fixture = vi.hoisted(() => ({
  game: undefined as { cache_id: string } | undefined,
  actions: [] as object[], sections: [] as object[], plugins: [] as object[],
  call: vi.fn(), flush: vi.fn(), open: vi.fn(),
}));
vi.mock('../state', () => ({
  useApplication: () => ({ data: { game: fixture.game, settings: { target_lang: 'English' }, runtime: { contributions: { actions: fixture.actions, sections: fixture.sections } } } }),
  useSettings: () => ({ flush: fixture.flush }), useText: () => (key: string) => key,
}));
vi.mock('../api', () => ({ call: fixture.call, native: { pluginWindow: fixture.open } }));
vi.mock('./plugin-navigation', () => ({ usePlugins: () => ({ data: fixture.plugins }) }));
vi.mock('./plugins', () => ({ PluginPanel: ({ context }: { context: object }) => <output>{JSON.stringify(context)}</output> }));

let query: QueryClient;
beforeEach(() => {
  query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  window.matchMedia = vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  fixture.flush.mockResolvedValue(true);
  fixture.call.mockImplementation(async (method: string) => method === 'plugins.command'
    ? { id: 'task-1', state: 'running' } : { id: 'task-1', state: 'completed', result: { done: true } });
});
afterEach(() => {
  cleanup(); query.clear(); vi.resetAllMocks();
  fixture.game = undefined; fixture.actions = []; fixture.sections = []; fixture.plugins = [];
});
function command(scope: string, inputs: object[] = []) {
  fixture.plugins = [{ id: 'author.tool', commands: [{ id: 'run', scope, inputs }], ui: {} }];
  fixture.actions = [{ id: 'plugin:author.tool:run', plugin_id: 'author.tool', generation: 1, name: 'Run tool', placement: 'home', command_id: 'run' }];
}
const view = (sources?: string[]) => <QueryClientProvider client={query}><PluginActions placement="home" context={{ sources }} /></QueryClientProvider>;

test('application commands run without a game and flush settings before starting their own task', async () => {
  command('application'); render(view());
  fireEvent.click(screen.getByRole('button', { name: 'Run tool' }));
  await waitFor(() => expect(fixture.call).toHaveBeenCalledWith('plugins.command', {
    plugin_id: 'author.tool', command_id: 'run', inputs: {}, context: { game_id: undefined, target_lang: 'English', sources: undefined },
  }));
  expect(fixture.flush.mock.invocationCallOrder[0]).toBeLessThan(fixture.call.mock.invocationCallOrder[0]);
  await waitFor(() => expect(fixture.call).toHaveBeenCalledWith('plugins.task', { plugin_id: 'author.tool', task_id: 'task-1' }));
});

test('game and text commands only appear with the required context', () => {
  command('game'); const page = render(view());
  expect(screen.queryByRole('button')).toBeNull();
  fixture.game = { cache_id: 'first' }; page.rerender(view());
  expect(screen.getByRole('button', { name: 'Run tool' })).toBeTruthy();
  command('text'); page.rerender(view());
  expect(screen.queryByRole('button')).toBeNull();
  page.rerender(view(['Selected text']));
  expect(screen.getByRole('button', { name: 'Run tool' })).toBeTruthy();
});

test('opening inputs captures the game and selected texts before focus changes', async () => {
  command('text', [{ id: 'prefix', type: 'text', label: 'Prefix', default: 'New' }]);
  fixture.game = { cache_id: 'first' };
  const page = render(view(['Original text']));
  fireEvent.click(screen.getByRole('button', { name: 'Run tool' }));
  const dialog = await screen.findByRole('dialog');
  fixture.game = { cache_id: 'second' }; page.rerender(view(['Other text']));
  fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'Edited' } });
  fireEvent.click(within(dialog).getByRole('button', { name: 'common.confirm' }));
  await waitFor(() => expect(fixture.call).toHaveBeenCalledWith('plugins.command', {
    plugin_id: 'author.tool', command_id: 'run', inputs: { prefix: 'Edited' },
    context: { game_id: 'first', target_lang: 'English', sources: ['Original text'] },
  }));
});

test('cancel targets the displayed task without cancelling another plugin or Workbench', async () => {
  command('application');
  fixture.call.mockImplementation(async (method: string) => method === 'plugins.task'
    ? { id: 'task-1', state: 'running', progress: 1, total: 4, message: 'Working' } : { id: 'task-1' });
  render(view()); fireEvent.click(screen.getByRole('button', { name: 'Run tool' }));
  fireEvent.click(await screen.findByRole('button', { name: 'common.cancel' }));
  await waitFor(() => expect(fixture.call).toHaveBeenCalledWith('plugins.cancel_task', { plugin_id: 'author.tool', task_id: 'task-1' }));
});

test('sections pass their explicit game context to the shared panel renderer', () => {
  fixture.plugins = [{ id: 'author.panel', ui: { panels: [{ id: 'details' }] } }];
  fixture.sections = [{ id: 'details', plugin_id: 'author.panel', panel_id: 'details', placement: 'library.details', generation: 1 }];
  render(<QueryClientProvider client={query}><PluginSections placement="library.details" context={{ game_id: 'target' }} /></QueryClientProvider>);
  expect(screen.getByRole('status').textContent).toBe('{"game_id":"target"}');
});
