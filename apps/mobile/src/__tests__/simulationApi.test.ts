import { beforeEach, describe, expect, it, jest } from '@jest/globals';

import { simulationApi, type RunIn } from '@/lib/simulation';

const mockFetch = jest.fn<(url: string, init?: RequestInit) => Promise<Response>>();
jest.mock('@/lib/authFetch', () => ({
  createAuthFetch:
    () =>
    (...args: [string, RequestInit?]) =>
      mockFetch(...args),
}));
jest.mock('@/lib/api', () => ({
  apiBaseUrl: 'http://localhost:8000',
  session: {},
  errorMessage: (_body: unknown, fallback: string) => fallback,
}));

const body: RunIn = {
  kind: 'weight_trajectory',
  base: { type: 'logged_meal', id: 'a' },
  alternative: { type: 'catalogue_meal', id: 'b' },
  date: '2026-12-19',
  weeks: 8,
  times_per_week: 5,
};
const response = (data: unknown, status = 200) =>
  ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
  }) as Response;

beforeEach(() => {
  mockFetch.mockReset();
});

describe('C1 authenticated transport', () => {
  it('posts the exact request and retains the supplied idempotency key on retry', async () => {
    mockFetch
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(response({ run_id: 'run', job_id: 'job' }, 202));
    await expect(simulationApi.create(body, 'same-key')).rejects.toThrow('offline');
    await expect(simulationApi.create(body, 'same-key')).resolves.toEqual({ run_id: 'run', job_id: 'job' });
    for (const [url, init] of mockFetch.mock.calls) {
      expect(url).toBe('http://localhost:8000/api/v1/simulation/runs');
      expect(init).toMatchObject({
        method: 'POST',
        headers: { 'Idempotency-Key': 'same-key', 'Content-Type': 'application/json' },
      });
      expect(JSON.parse(String(init?.body))).toEqual(body);
    }
  });
  it('uses a separate comparison endpoint, not any meal or twin write', async () => {
    mockFetch.mockResolvedValueOnce(response({ comparison_id: 'saved', run_id: 'run', mock: true }, 201));
    await simulationApi.save('run', 'save-key');
    expect(mockFetch).toHaveBeenCalledWith(
      'http://localhost:8000/api/v1/simulation/comparisons',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ run_id: 'run' }),
        headers: expect.objectContaining({ 'Idempotency-Key': 'save-key' }),
      }),
    );
  });
  it('reads eligibility, one run and saved comparisons through the configured server', async () => {
    mockFetch.mockResolvedValue(response({}));
    await simulationApi.eligibility();
    await simulationApi.run('run-1');
    await simulationApi.comparisons();
    expect(mockFetch.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([
      ['http://localhost:8000/api/v1/simulation/eligibility', 'GET'],
      ['http://localhost:8000/api/v1/simulation/runs/run-1', 'GET'],
      ['http://localhost:8000/api/v1/simulation/comparisons', 'GET'],
    ]);
  });
  it('reports missing or disabled C1 routes without creating offline fixture values', async () => {
    mockFetch.mockResolvedValue(response({ code: 'simulation_unavailable', message: 'unavailable' }, 503));
    await expect(simulationApi.eligibility()).rejects.toThrow('Twin Lab API is not available');
  });
});
