'use client';

import { FormEvent, useEffect, useState } from 'react';

type OrderRow = {
  order_id: string;
  customer_id: string;
  customer_name: string;
  status: string;
  total: number;
  currency: string;
  delivered_at: string | null;
  return_window_days: number;
  already_refunded: boolean;
};

type CustomerRow = {
  customer_id: string;
  name: string;
  email: string;
};

type ScenarioId = 'eligible' | 'in_transit' | 'outside_window' | 'refunded';

type Scenario = {
  id: ScenarioId;
  label: string;
  hint: string;
  status: 'delivered' | 'in_transit';
  total: number;
  daysSinceDelivery: number;
  returnWindowDays: number;
  refunded: boolean;
};

type Draft = {
  scenario: ScenarioId | null;
  orderId: string;
  customerId: string;
  status: 'delivered' | 'in_transit';
  total: string;
  daysSinceDelivery: string;
  returnWindowDays: string;
  refunded: boolean;
};

const apiBase = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:3001';
const DAY_MS = 24 * 60 * 60 * 1000;

const scenarios: Scenario[] = [
  {
    id: 'eligible',
    label: 'Eligible',
    hint: 'Delivered 14 days ago',
    status: 'delivered',
    total: 49.99,
    daysSinceDelivery: 14,
    returnWindowDays: 30,
    refunded: false,
  },
  {
    id: 'in_transit',
    label: 'In transit',
    hint: 'Not delivered yet',
    status: 'in_transit',
    total: 129,
    daysSinceDelivery: 0,
    returnWindowDays: 30,
    refunded: false,
  },
  {
    id: 'outside_window',
    label: 'Past window',
    hint: 'Delivered 120 days ago',
    status: 'delivered',
    total: 899,
    daysSinceDelivery: 120,
    returnWindowDays: 30,
    refunded: false,
  },
  {
    id: 'refunded',
    label: 'Already refunded',
    hint: 'Refund posted for the total',
    status: 'delivered',
    total: 24,
    daysSinceDelivery: 20,
    returnWindowDays: 30,
    refunded: true,
  },
];

const initialDraft: Draft = {
  scenario: 'eligible',
  orderId: '',
  customerId: '',
  status: 'delivered',
  total: '49.99',
  daysSinceDelivery: '14',
  returnWindowDays: '30',
  refunded: false,
};

function nextOrderId(orders: OrderRow[]): string {
  let max = 1000;
  for (const order of orders) {
    const match = /^ORD-(\d+)$/.exec(order.order_id);
    if (match) max = Math.max(max, Number(match[1]));
  }
  return `ORD-${max + 1}`;
}

function preferredCustomer(customers: CustomerRow[]): string {
  return customers.find((customer) => customer.customer_id === 'CUS-1')?.customer_id ?? customers[0]?.customer_id ?? '';
}

function orderState(order: OrderRow): { label: string; pill: string } {
  if (order.already_refunded) return { label: 'Refunded', pill: 'pill pill-neutral' };
  if (order.status === 'in_transit') return { label: 'In transit', pill: 'pill pill-warn' };
  if (!order.delivered_at) return { label: 'Not delivered', pill: 'pill pill-warn' };
  const closes = new Date(order.delivered_at).getTime() + order.return_window_days * DAY_MS;
  if (Date.now() > closes) return { label: 'Outside window', pill: 'pill pill-neutral' };
  return { label: 'Eligible', pill: 'pill pill-ok' };
}

function money(total: number, currency: string): string {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency }).format(total);
}

async function readError(response: Response): Promise<string> {
  const text = await response.text();
  try {
    const body = JSON.parse(text) as { message?: string | string[] };
    if (Array.isArray(body.message)) return body.message.join(', ');
    if (body.message) return body.message;
  } catch {
    /* response was not JSON */
  }
  return text || `Request failed (${response.status})`;
}

export function OrdersPanel() {
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [draft, setDraft] = useState<Draft>(initialDraft);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pending, setPending] = useState<null | 'save' | 'delete'>(null);

  async function load() {
    const [orderResponse, customerResponse] = await Promise.all([
      fetch(`${apiBase}/orders`),
      fetch(`${apiBase}/customers`),
    ]);
    if (!orderResponse.ok) throw new Error(await readError(orderResponse));
    if (!customerResponse.ok) throw new Error(await readError(customerResponse));
    const orderRows = (await orderResponse.json()) as OrderRow[];
    const customerRows = (await customerResponse.json()) as CustomerRow[];
    setOrders(orderRows);
    setCustomers(customerRows);
    setLoadError(null);
    return { orderRows, customerRows };
  }

  useEffect(() => {
    let cancelled = false;
    void load()
      .then(({ orderRows, customerRows }) => {
        if (cancelled) return;
        setDraft((current) => ({
          ...current,
          orderId: current.orderId || nextOrderId(orderRows),
          customerId: current.customerId || preferredCustomer(customerRows),
        }));
      })
      .catch((error: unknown) => {
        if (!cancelled) setLoadError(error instanceof Error ? error.message : 'Could not load orders');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function applyScenario(scenario: Scenario) {
    setDraft((current) => ({
      ...current,
      scenario: scenario.id,
      status: scenario.status,
      total: String(scenario.total),
      daysSinceDelivery: String(scenario.daysSinceDelivery),
      returnWindowDays: String(scenario.returnWindowDays),
      refunded: scenario.refunded,
    }));
    setMessage(null);
  }

  function edit<K extends keyof Draft>(key: K, value: Draft[K]) {
    setDraft((current) => ({ ...current, scenario: null, [key]: value }));
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setPending('save');
    setMessage(null);
    try {
      const response = await fetch(`${apiBase}/orders`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          order_id: draft.orderId.trim(),
          customer_id: draft.customerId,
          status: draft.status,
          total: Number(draft.total),
          days_since_delivery: Number(draft.daysSinceDelivery),
          return_window_days: Number(draft.returnWindowDays),
          refunded: draft.refunded,
        }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const created = (await response.json()) as OrderRow;
      const { orderRows } = await load();
      setDraft((current) => ({ ...current, orderId: nextOrderId(orderRows) }));
      setMessage({ text: `Saved ${created.order_id}. Chat can look it up now.`, error: false });
    } catch (error) {
      setMessage({
        text: error instanceof Error ? error.message : 'Could not save the order',
        error: true,
      });
    } finally {
      setPending(null);
    }
  }

  async function onDelete(orderId: string) {
    if (pending) return;
    if (!window.confirm(`Delete ${orderId}? This also removes its refund.`)) return;
    setPending('delete');
    setMessage(null);
    try {
      const response = await fetch(`${apiBase}/orders/${encodeURIComponent(orderId)}`, { method: 'DELETE' });
      if (!response.ok) throw new Error(await readError(response));
      await load();
      setMessage({ text: `Deleted ${orderId}.`, error: false });
    } catch (error) {
      setMessage({
        text: error instanceof Error ? error.message : 'Could not delete the order',
        error: true,
      });
    } finally {
      setPending(null);
    }
  }

  const inTransit = draft.status === 'in_transit';

  return (
    <>
      <section className="panel" aria-label="Add an order">
        <form className="order-form" onSubmit={onSubmit}>
          <div className="span-2">
            <div className="scenario-grid" role="group" aria-label="Test cases">
              {scenarios.map((scenario) => (
                <button
                  key={scenario.id}
                  type="button"
                  className="decision-option"
                  aria-pressed={draft.scenario === scenario.id}
                  onClick={() => applyScenario(scenario)}
                >
                  <strong>{scenario.label}</strong>
                  <span>{scenario.hint}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <label htmlFor="order-id">Order id</label>
            <input
              id="order-id"
              value={draft.orderId}
              onChange={(event) => edit('orderId', event.target.value)}
              required
              autoComplete="off"
            />
          </div>
          <div className="field">
            <label htmlFor="order-customer">Customer</label>
            <select
              id="order-customer"
              value={draft.customerId}
              onChange={(event) => edit('customerId', event.target.value)}
              required
              disabled={customers.length === 0}
            >
              {customers.length === 0 ? <option value="">No customers yet</option> : null}
              {customers.map((customer) => (
                <option key={customer.customer_id} value={customer.customer_id}>
                  {customer.name} ({customer.customer_id})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="order-status">Status</label>
            <select
              id="order-status"
              value={draft.status}
              onChange={(event) => edit('status', event.target.value as Draft['status'])}
            >
              <option value="delivered">Delivered</option>
              <option value="in_transit">In transit</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="order-total">Total (USD)</label>
            <input
              id="order-total"
              type="number"
              inputMode="decimal"
              min="0.01"
              step="0.01"
              value={draft.total}
              onChange={(event) => edit('total', event.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="order-days">Days since delivery</label>
            <input
              id="order-days"
              type="number"
              inputMode="numeric"
              min="0"
              step="1"
              value={draft.daysSinceDelivery}
              onChange={(event) => edit('daysSinceDelivery', event.target.value)}
              disabled={inTransit}
              required={!inTransit}
            />
            <p className="field-help">
              {inTransit ? 'Ignored until the order is delivered.' : 'Counted back from today.'}
            </p>
          </div>
          <div className="field">
            <label htmlFor="order-window">Return window (days)</label>
            <input
              id="order-window"
              type="number"
              inputMode="numeric"
              min="0"
              step="1"
              value={draft.returnWindowDays}
              onChange={(event) => edit('returnWindowDays', event.target.value)}
              required
            />
          </div>
          {draft.refunded ? (
            <p className="field-help span-2">Saving also posts a refund for the full total.</p>
          ) : null}
          <div className="actions span-2">
            <button className="btn btn-accent" type="submit" disabled={pending !== null || customers.length === 0}>
              {pending === 'save' ? 'Saving…' : 'Save order'}
            </button>
          </div>
          {message ? (
            <p className={message.error ? 'doc-error span-2' : 'field-help span-2'}>{message.text}</p>
          ) : null}
        </form>
      </section>

      <section className="panel" aria-label="Orders" style={{ marginTop: '1rem' }}>
        {loadError ? (
          <p className="doc-error" style={{ padding: '1rem' }}>
            {loadError}
          </p>
        ) : null}
        {orders.length === 0 && !loadError ? (
          <p className="field-help" style={{ padding: '1rem' }}>
            No orders yet.
          </p>
        ) : (
          <ul className="doc-list">
            {orders.map((order) => {
              const state = orderState(order);
              return (
                <li key={order.order_id} className="doc-row order-row">
                  <div>
                    <h2>{order.order_id}</h2>
                    <p className="doc-meta">
                      {order.customer_name} · {order.customer_id} · {money(order.total, order.currency)} ·{' '}
                      {order.return_window_days}-day window
                    </p>
                  </div>
                  <div className="order-row-actions">
                    <span className={state.pill}>
                      <span className="pill-dot" aria-hidden="true" />
                      {state.label}
                    </span>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => void onDelete(order.order_id)}
                      disabled={pending !== null}
                    >
                      Delete
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </>
  );
}
