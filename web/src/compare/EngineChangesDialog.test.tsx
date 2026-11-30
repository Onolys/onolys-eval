// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi, type EngineChangelog } from '../api';
import { ComparisonHeader } from './ComparisonHeader';
import { reportFixture } from './testReports';

afterEach(cleanup);

const initial: EngineChangelog['entries'][number] = { version: 1, date: '2026-11-05', lines: [{ tag: 'Engine', text: 'Initial release' }] };
const engine: EngineChangelog['entries'][number] = { version: 2, date: '2026-11-10', lines: [{ tag: 'Engine', text: 'Updated classification' }] };
const protocol: EngineChangelog['entries'][number] = { version: 3, date: '2026-11-15', lines: [{ tag: 'Protocol', text: 'Updated scoring guidance' }] };

function compare(entries: EngineChangelog['entries'], oldestVersion = 1) {
 const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({ installed: 3, entries }));
 const api = createEvalApi('https://eval.test', fetcher);
 const base = reportFixture('overview').meta;
 const combos = base.combos.slice(0, 2).map((combo, index) => ({ ...combo, engine_version: index === 0 ? 3 : oldestVersion }));
 render(<ComparisonHeader api={api} data={{ ...base, combos }} navigate={vi.fn()} legend={[]} />);
 return fetcher;
}

it('loads the selected interval on demand and offers all or one version newest first', async () => {
 const fetcher = compare([initial, engine, protocol]);
 expect(screen.getByText('Engine differs: engine-v1 to engine-v3')).toBeTruthy();
 expect(fetcher).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button', { name: 'Show changes' }));
 const dialog = within(await screen.findByRole('dialog', { name: 'Engine changes' }));
 const select = await dialog.findByRole<HTMLSelectElement>('combobox', { name: 'Version' });
 expect(fetcher).toHaveBeenCalledExactlyOnceWith('https://eval.test/v1/engine/changelog?after=0&upto=3', { signal: expect.any(AbortSignal) });
 expect(dialog.queryByText(/Some engine versions are missing from the changelog/)).toBeNull();
 expect(select.selectedOptions[0].textContent).toBe('All changes');
 expect(dialog.getAllByRole('option').map(option => option.textContent)).toEqual(['All changes', 'engine-v3', 'engine-v2']);
 expect(dialog.getAllByRole('heading', { level: 3 }).map(heading => heading.textContent)).toEqual(['engine-v3', 'engine-v2']);
 expect(dialog.getByText('Engine')).toBeTruthy();
 expect(dialog.getByText('Protocol')).toBeTruthy();
 expect(dialog.getByText(protocol.date)).toBeTruthy();
 expect(dialog.getByText(engine.lines[0].text)).toBeTruthy();
 fireEvent.change(select, { target: { value: '3' } });
 expect(dialog.queryByText(engine.lines[0].text)).toBeNull();
 expect(dialog.getByText(protocol.lines[0].text)).toBeTruthy();
});

it('keeps the changes available when a version is missing from the changelog', async () => {
 compare([initial, engine]);
 fireEvent.click(screen.getByRole('button', { name: 'Show changes' }));
 const dialog = within(await screen.findByRole('dialog', { name: 'Engine changes' }));
 expect(await dialog.findByText(engine.lines[0].text)).toBeTruthy();
 expect(dialog.getByText(/Some engine versions are missing from the changelog/)).toBeTruthy();
});

it('shows the missing history note when only the oldest selected version is missing', async () => {
 compare([engine, protocol]);
 fireEvent.click(screen.getByRole('button', { name: 'Show changes' }));
 const dialog = within(await screen.findByRole('dialog', { name: 'Engine changes' }));
 expect(await dialog.findByText(engine.lines[0].text)).toBeTruthy();
 expect(dialog.getByText(protocol.lines[0].text)).toBeTruthy();
 expect(dialog.getByText(/Some engine versions are missing from the changelog/)).toBeTruthy();
});

it('checks whether history is available for engine version zero', async () => {
 const preview = { ...initial, version: 0 };
 const fetcher = compare([preview, initial, engine, protocol], 0);
 fireEvent.click(screen.getByRole('button', { name: 'Show changes' }));
 const dialog = within(await screen.findByRole('dialog', { name: 'Engine changes' }));
 await dialog.findByRole('combobox', { name: 'Version' });
 expect(fetcher).toHaveBeenCalledExactlyOnceWith('https://eval.test/v1/engine/changelog?after=-1&upto=3', { signal: expect.any(AbortSignal) });
 expect(dialog.queryByText(/Some engine versions are missing from the changelog/)).toBeNull();
 expect(dialog.getAllByRole('option').map(option => option.textContent)).toEqual(['All changes', 'engine-v3', 'engine-v2', 'engine-v1']);
});
