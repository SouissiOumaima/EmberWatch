import { afterEach, describe, expect, it, vi } from 'vitest';

async function liveClient() {
  vi.resetModules();
  vi.stubEnv('VITE_USE_MOCKS', 'false');
  vi.stubEnv('VITE_API_URL', 'http://api.test');
  return import('./client.js');
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('getForecastGrids (backend mode)', () => {
  it('keeps the grids that exist and leaves the others out', async () => {
    const { getForecastGrids } = await liveClient();
    const grid = { bounds: [[0, 0], [1, 1]], probabilities: [[0.5]] };
    const fetchGrid = vi.fn(async (id) => (id === 'a' ? grid : null));
    const grids = await getForecastGrids([{ forecast_id: 'a' }, { forecast_id: 'b' }], fetchGrid);
    expect(grids).toEqual({ a: grid });
    expect(fetchGrid).toHaveBeenCalledTimes(2);
  });

  it('treats a missing or unsupported raster as no layer, other errors as errors', async () => {
    const { fetchForecastGrid } = await liveClient();
    const respond = (status) => vi.fn(async () => ({ status, ok: status < 400, json: async () => ({}) }));
    vi.stubGlobal('fetch', respond(404));
    expect(await fetchForecastGrid('x')).toBeNull();
    vi.stubGlobal('fetch', respond(422));
    expect(await fetchForecastGrid('x')).toBeNull();
    vi.stubGlobal('fetch', respond(500));
    await expect(fetchForecastGrid('x')).rejects.toThrow('500');
  });

  it('asks the backend for /forecasts/{id}/grid', async () => {
    const { fetchForecastGrid } = await liveClient();
    const fetchMock = vi.fn(async () => ({ status: 200, ok: true, json: async () => ({ ok: 1 }) }));
    vi.stubGlobal('fetch', fetchMock);
    expect(await fetchForecastGrid('f1')).toEqual({ ok: 1 });
    expect(fetchMock).toHaveBeenCalledWith('http://api.test/forecasts/f1/grid');
  });
});

describe('getCameras (backend mode)', () => {
  it('reads /cameras', async () => {
    const { getCameras } = await liveClient();
    const fetchMock = vi.fn(async () => ({ ok: true, json: async () => [{ camera_id: 'c' }] }));
    vi.stubGlobal('fetch', fetchMock);
    expect(await getCameras()).toEqual([{ camera_id: 'c' }]);
    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/cameras');
  });
});
