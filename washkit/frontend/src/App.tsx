import React, { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { CardPanel } from './CardPanel';

export const API_BASE: string =
  ((import.meta as any).env?.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8233';

type Store = {
  id: number;
  name: string;
  level: string;
  city: string;
  address: string;
  bays: number;
};

type VehicleType = {
  id: number;
  code: string;
  name: string;
  price_cents: number;
  deduct_times: number;
};

type Booking = {
  id: number;
  store_id: number;
  vehicle_type_id: number;
  start_at: string;
  end_at: string;
  status: string;
  price_cents: number;
  payment_method: string;
  card_id?: number | null;
};

const SLOTS = Array.from({ length: 12 }, (_, index) => `${String(8 + index).padStart(2, '0')}:00`);

export function formatYuan(cents: number): string {
  return `¥${(cents / 100).toFixed(2)}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    let detail = '';
    try {
      detail = JSON.stringify(await response.json());
    } catch {
      detail = response.statusText;
    }
    throw new Error(`${response.status} ${detail}`);
  }
  return (await response.json()) as T;
}

function tomorrow(): string {
  const date = new Date(Date.now() + 24 * 60 * 60 * 1000);
  return date.toISOString().slice(0, 10);
}

const styles = `
  body { margin: 0; background: #f3f7f5; color: #173129; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; }
  main { max-width: 1080px; margin: 0 auto; padding: 24px; }
  h1 { font-size: 26px; margin: 0 0 4px; letter-spacing: 1px; }
  .subtitle { color: #5d756c; margin: 0 0 18px; }
  .panel { background: #ffffff; border-radius: 14px; padding: 18px; margin-bottom: 16px; box-shadow: 0 2px 10px rgba(23, 49, 41, 0.06); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; align-items: end; }
  label { display: block; font-size: 12px; color: #5d756c; margin-bottom: 4px; }
  select, input { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #c9d9d1; border-radius: 8px; font-size: 14px; background: #fbfdfc; }
  button { padding: 9px 16px; border: 0; border-radius: 8px; background: #1b7f5f; color: #fff; font-size: 14px; cursor: pointer; }
  button.secondary { background: #e6f0eb; color: #1b5e4a; }
  button:disabled { opacity: 0.55; cursor: default; }
  .price { margin-top: 12px; font-size: 15px; }
  .price strong { color: #0f6b4f; }
  .status { margin: 10px 0 0; color: #8a4b12; font-size: 13px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #e7efeb; }
  th { color: #5d756c; font-weight: 500; }
  .tag { display: inline-block; padding: 2px 8px; border-radius: 999px; background: #e6f0eb; color: #1b5e4a; font-size: 12px; }
`;

export function App() {
  const [stores, setStores] = useState<Store[]>([]);
  const [vehicleTypes, setVehicleTypes] = useState<VehicleType[]>([]);
  const [storeId, setStoreId] = useState<number | null>(null);
  const [vehicleTypeId, setVehicleTypeId] = useState<number | null>(null);
  const [date, setDate] = useState<string>(tomorrow);
  const [slot, setSlot] = useState<string>('10:00');
  const [userId, setUserId] = useState<number>(451);
  const [price, setPrice] = useState<{ price_cents: number } | null>(null);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [message, setMessage] = useState<string>('');
  const [busy, setBusy] = useState<boolean>(false);
  const [refresh, setRefresh] = useState<number>(0);
  const [paymentMethod, setPaymentMethod] = useState<'single' | 'card'>('single');
  const [cardId, setCardId] = useState<string>('1901');

  useEffect(() => {
    let alive = true;
    Promise.all([
      request<Store[]>('/api/stores'),
      request<VehicleType[]>('/api/vehicle-types'),
    ])
      .then(([storeRows, typeRows]) => {
        if (!alive) return;
        setStores(storeRows);
        setVehicleTypes(typeRows);
        if (storeRows.length > 0) setStoreId(storeRows[0].id);
        if (typeRows.length > 0) setVehicleTypeId(typeRows[0].id);
      })
      .catch((error) => {
        if (alive) setMessage(`加载门店失败：${String(error)}`);
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (storeId === null || vehicleTypeId === null) {
      setPrice(null);
      return;
    }
    let alive = true;
    request<{ price_cents: number }>(`/api/stores/${storeId}/price?vehicle_type_id=${vehicleTypeId}`)
      .then((quote) => {
        if (alive) setPrice(quote);
      })
      .catch((error) => {
        if (alive) {
          setPrice(null);
          setMessage(`报价失败：${String(error)}`);
        }
      });
    return () => {
      alive = false;
    };
  }, [storeId, vehicleTypeId]);

  useEffect(() => {
    let alive = true;
    request<{ items: Booking[] }>(`/api/bookings?user_id=${userId}&limit=20`)
      .then((result) => {
        if (alive) setBookings(result.items);
      })
      .catch(() => {
        if (alive) setBookings([]);
      });
    return () => {
      alive = false;
    };
  }, [userId, refresh]);

  const selectedStore = useMemo(() => stores.find((item) => item.id === storeId) ?? null, [stores, storeId]);
  const selectedType = useMemo(
    () => vehicleTypes.find((item) => item.id === vehicleTypeId) ?? null,
    [vehicleTypes, vehicleTypeId],
  );

  async function submitBooking() {
    if (storeId === null || vehicleTypeId === null) return;
    setBusy(true);
    setMessage('');
    try {
      const payload: Record<string, unknown> = {
        store_id: storeId,
        vehicle_type_id: vehicleTypeId,
        user_id: userId,
        start_at: `${date}T${slot}:00+08:00`,
        payment_method: paymentMethod,
      };
      if (paymentMethod === 'card') {
        payload.card_id = Number(cardId);
      }
      const created = await request<Booking>('/api/bookings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      setMessage(
        paymentMethod === 'card'
          ? `预约成功（次卡扣次）：#${created.id}`
          : `预约成功：#${created.id}，单次应付 ${formatYuan(created.price_cents)}`,
      );
      setRefresh((value) => value + 1);
    } catch (error) {
      setMessage(`预约失败：${String(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function cancelBooking(bookingId: number) {
    setBusy(true);
    try {
      await request(`/api/bookings/${bookingId}/cancel`, { method: 'POST' });
      setMessage(`已取消预约 #${bookingId}`);
      setRefresh((value) => value + 1);
    } catch (error) {
      setMessage(`取消失败：${String(error)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <style>{styles}</style>
      <h1>WashKit 洗车预约</h1>
      <p className="subtitle">门店 · 车型 · 单次预约（v1 初始工程）</p>

      <section className="panel">
        <div className="grid">
          <div>
            <label htmlFor="store">门店</label>
            <select id="store" value={storeId ?? ''} onChange={(event) => setStoreId(Number(event.target.value))}>
              {stores.map((store) => (
                <option key={store.id} value={store.id}>
                  {store.name}（{store.level} 级 · {store.bays} 工位）
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="vehicle">车型</label>
            <select
              id="vehicle"
              value={vehicleTypeId ?? ''}
              onChange={(event) => setVehicleTypeId(Number(event.target.value))}
            >
              {vehicleTypes.map((type) => (
                <option key={type.id} value={type.id}>
                  {type.name}（单次 {formatYuan(type.price_cents)}）
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="date">日期</label>
            <input id="date" type="date" value={date} onChange={(event) => setDate(event.target.value)} />
          </div>
          <div>
            <label htmlFor="slot">时段</label>
            <select id="slot" value={slot} onChange={(event) => setSlot(event.target.value)}>
              {SLOTS.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="user">用户 ID</label>
            <input
              id="user"
              type="number"
              value={userId}
              onChange={(event) => setUserId(Number(event.target.value))}
            />
          </div>
          <div>
            <label htmlFor="payment-method">支付方式</label>
            <select
              id="payment-method"
              value={paymentMethod}
              onChange={(event) => setPaymentMethod(event.target.value as 'single' | 'card')}
            >
              <option value="single">单次在线支付</option>
              <option value="card">次卡扣次</option>
            </select>
          </div>
          {paymentMethod === 'card' ? (
            <div>
              <label htmlFor="card-id">次卡编号</label>
              <input
                id="card-id"
                type="number"
                value={cardId}
                onChange={(event) => setCardId(event.target.value)}
              />
            </div>
          ) : null}
          <div>
            <button type="button" onClick={submitBooking} disabled={busy || storeId === null || vehicleTypeId === null}>
              预约
            </button>
          </div>
        </div>
        <div className="price" data-testid="price">
          单次价格：
          {price ? <strong>{formatYuan(price.price_cents)}</strong> : '—'}
          {selectedStore && selectedType ? (
            <span>
              {' '}
              · {selectedStore.name} · {selectedType.name}
            </span>
          ) : null}
        </div>
        {message ? (
          <p className="status" role="status">
            {message}
          </p>
        ) : null}
      </section>

      <CardPanel apiBase={API_BASE} />

      <section className="panel">
        <h2 style={{ fontSize: 17, marginTop: 0 }}>我的预约</h2>
        {bookings.length === 0 ? (
          <p className="subtitle" style={{ margin: 0 }}>
            暂无预约
          </p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>编号</th>
                <th>门店</th>
                <th>开始时间（UTC）</th>
                <th>状态</th>
                <th>金额</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {bookings.map((booking) => (
                <tr key={booking.id}>
                  <td>#{booking.id}</td>
                  <td>{booking.store_id}</td>
                  <td>{booking.start_at}</td>
                  <td>
                    <span className="tag">{booking.status}</span>
                  </td>
                  <td>{formatYuan(booking.price_cents)}</td>
                  <td>
                    {booking.status === 'booked' ? (
                      <button
                        type="button"
                        className="secondary"
                        disabled={busy}
                        onClick={() => cancelBooking(booking.id)}
                      >
                        取消
                      </button>
                    ) : (
                      '—'
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}

export function mount(): void {
  const element = document.getElementById('root');
  if (element) {
    createRoot(element).render(<App />);
  }
}
