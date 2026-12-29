import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { App } from './App';

function jsonResponse(value: unknown): Response {
  return new Response(JSON.stringify(value), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

function installFetch() {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith('/api/stores')) {
      return jsonResponse([
        { id: 1, name: '澄光洗车·云栖店', level: 'A', city: '上海', address: '合成地址 1 号', bays: 3 },
      ]);
    }
    if (url.endsWith('/api/vehicle-types')) {
      return jsonResponse([{ id: 1, code: 'sedan', name: '轿车', price_cents: 3500, deduct_times: 1 }]);
    }
    if (url.includes('/api/stores/1/price')) {
      return jsonResponse({ store_id: 1, vehicle_type_id: 1, price_cents: 3500, currency: 'CNY' });
    }
    if (url.includes('/api/bookings?')) {
      return jsonResponse({ total: 0, limit: 20, offset: 0, items: [] });
    }
    return jsonResponse({});
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

beforeEach(() => {
  installFetch();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('WashKit 初始工作台', () => {
  it('renders the heading, selectors and price quote', async () => {
    render(<App />);
    expect(await screen.findByRole('heading', { name: /WashKit/ })).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByTestId('price').textContent).toContain('¥35.00');
    });
    const store = screen.getByLabelText('门店') as HTMLSelectElement;
    expect(store.options.length).toBe(1);
    expect(store.options[0].textContent).toContain('澄光洗车·云栖店');
  });

  it('shows the empty reservation state', async () => {
    render(<App />);
    expect(await screen.findByText('暂无预约')).toBeTruthy();
  });
});
