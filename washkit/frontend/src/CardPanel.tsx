import React, { useState } from 'react';

const DEFAULT_API: string =
  ((import.meta as any).env?.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8233';

type CardInfo = {
  id: number;
  card_no: string;
  user_id: number;
  home_store_id: number;
  paid_cents: number;
  total_times: number;
  remaining_times: number;
  status: string;
  expires_at: string;
  expired: boolean;
  expiring_soon: boolean;
  days_to_expiry: number;
};

type LedgerRow = {
  id: number;
  booking_id: number | null;
  entry_type: string;
  delta_times: number;
  balance_after: number;
  value_cents: number;
  created_at: string;
};

function formatYuan(cents: number): string {
  return `¥${(cents / 100).toFixed(2)}`;
}

const panelStyle: React.CSSProperties = {
  background: '#ffffff',
  borderRadius: 14,
  padding: 18,
  marginBottom: 16,
  boxShadow: '0 2px 10px rgba(23, 49, 41, 0.06)',
};

const inputStyle: React.CSSProperties = {
  padding: '8px 10px',
  border: '1px solid #c9d9d1',
  borderRadius: 8,
  fontSize: 14,
};

export function CardPanel({ apiBase = DEFAULT_API }: { apiBase?: string }) {
  const [cardId, setCardId] = useState<string>('1901');
  const [card, setCard] = useState<CardInfo | null>(null);
  const [ledger, setLedger] = useState<LedgerRow[]>([]);
  const [message, setMessage] = useState<string>('');
  const [busy, setBusy] = useState<boolean>(false);

  async function loadCard(id: string = cardId) {
    setBusy(true);
    setMessage('');
    try {
      const response = await fetch(`${apiBase}/api/cards/${Number(id)}`);
      if (!response.ok) {
        throw new Error(`${response.status} ${await response.text()}`);
      }
      const info = (await response.json()) as CardInfo;
      setCard(info);
      const ledgerResponse = await fetch(`${apiBase}/api/cards/${Number(id)}/ledger`);
      if (ledgerResponse.ok) {
        setLedger((await ledgerResponse.json()) as LedgerRow[]);
      } else {
        setLedger([]);
      }
    } catch (error) {
      setCard(null);
      setLedger([]);
      setMessage(`查询失败：${String(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function refund() {
    if (!card) return;
    setBusy(true);
    setMessage('');
    try {
      const key = `ui-${card.id}-${Date.now()}`;
      const response = await fetch(`${apiBase}/api/cards/${card.id}/refund`, {
        method: 'POST',
        headers: { 'Idempotency-Key': key },
      });
      if (!response.ok) {
        throw new Error(`${response.status} ${await response.text()}`);
      }
      const data = (await response.json()) as { amount_cents: number };
      setMessage(`退款成功：${formatYuan(data.amount_cents)}`);
      await loadCard(String(card.id));
    } catch (error) {
      setMessage(`退款失败：${String(error)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section style={panelStyle}>
      <h2 style={{ fontSize: 17, marginTop: 0 }}>次卡查询与退款</h2>
      <div style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div>
          <label htmlFor="card-query" style={{ display: 'block', fontSize: 12, color: '#5d756c', marginBottom: 4 }}>
            查询次卡编号
          </label>
          <input
            id="card-query"
            type="number"
            value={cardId}
            onChange={(event) => setCardId(event.target.value)}
            style={inputStyle}
          />
        </div>
        <button
          type="button"
          onClick={() => loadCard()}
          disabled={busy}
          style={{ padding: '9px 16px', border: 0, borderRadius: 8, background: '#1b7f5f', color: '#fff', fontSize: 14 }}
        >
          查询次卡
        </button>
      </div>
      {message ? (
        <p role="status" style={{ color: '#8a4b12', fontSize: 13, margin: '10px 0 0' }}>
          {message}
        </p>
      ) : null}
      {card ? (
        <div style={{ marginTop: 12, fontSize: 13 }}>
          <div data-testid="card-remaining">
            剩余 {card.remaining_times} 次 / 共 {card.total_times} 次 · {card.status}
          </div>
          <div style={{ marginTop: 4 }}>
            原店 {card.home_store_id} · 到期 {card.expires_at}{' '}
            {card.expired ? '（已过期）' : card.expiring_soon ? `（${card.days_to_expiry} 天内到期）` : ''}
          </div>
          <div style={{ marginTop: 8 }}>
            <button
              type="button"
              onClick={refund}
              disabled={busy || card.remaining_times <= 0 || card.status !== 'active'}
              style={{ padding: '9px 16px', border: 0, borderRadius: 8, background: '#e6f0eb', color: '#1b5e4a', fontSize: 14 }}
            >
              退款（按剩余次数）
            </button>
          </div>
          {ledger.length > 0 ? (
            <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 10 }}>
              <thead>
                <tr>
                  <th>类型</th>
                  <th>变动次数</th>
                  <th>余额</th>
                  <th>金额</th>
                </tr>
              </thead>
              <tbody>
                {ledger.slice(-5).map((row) => (
                  <tr key={row.id}>
                    <td>{row.entry_type}</td>
                    <td>{row.delta_times}</td>
                    <td>{row.balance_after}</td>
                    <td>{formatYuan(row.value_cents)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
