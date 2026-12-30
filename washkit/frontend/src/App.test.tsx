import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { App } from './App';

function jsonResponse(value: unknown): Response {
  return new Response(JSON.stringify(value), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

let fetchMock: any;

function installFetch() {
  fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? 'GET').toUpperCase();
    if (url.endsWith('/api/bookings') && method === 'POST') {
      const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, any>;
      return jsonResponse({
        id: 9001,
        user_id: body.user_id,
        store_id: body.store_id,
        vehicle_type_id: body.vehicle_type_id,
        start_at: body.start_at,
        end_at: body.start_at,
        status: 'booked',
        payment_method: body.payment_method,
        price_cents: body.payment_method === 'card' ? 0 : 3500,
        card_id: body.card_id ?? null,
      });
    }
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

describe('WashKit 工作台', () => {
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

  it('submits a card payment with the selected card id', async () => {
    render(<App />);
    await screen.findByRole('heading', { name: /WashKit/ });
    await waitFor(() => {
      expect(screen.getByTestId('price').textContent).toContain('¥35.00');
    });
    fireEvent.change(screen.getByLabelText('用户 ID'), { target: { value: '401' } });
    fireEvent.change(screen.getByLabelText('支付方式'), { target: { value: 'card' } });
    fireEvent.change(screen.getByLabelText('次卡编号'), { target: { value: '1901' } });
    fireEvent.click(screen.getByRole('button', { name: '预约' }));
    expect(await screen.findByText(/预约成功（次卡扣次）/)).toBeTruthy();
    const postCall = fetchMock.mock.calls.find(
      ([url, init]: [string, RequestInit | undefined]) =>
        String(url).endsWith('/api/bookings') && (init?.method ?? 'GET').toUpperCase() === 'POST',
    );
    expect(postCall).toBeTruthy();
    const payload = JSON.parse(String((postCall![1] as RequestInit).body));
    expect(payload.payment_method).toBe('card');
    expect(payload.card_id).toBe(1901);
    expect(payload.user_id).toBe(401);
  });
});
