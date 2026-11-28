import assert from 'node:assert/strict';
import test from 'node:test';
import { fixtureDraft, type FixtureInput } from './fixtures.js';

const now = new Date('2026-11-28T00:00:00Z');
const DAY_MS = 24 * 60 * 60 * 1000;

function input(overrides: Partial<FixtureInput> = {}): FixtureInput {
  return {
    orderId: 'ORD-2001',
    customerId: 'CUS-1',
    status: 'delivered',
    total: 49.99,
    daysSinceDelivery: 14,
    returnWindowDays: 30,
    refunded: false,
    ...overrides,
  };
}

test('a delivered fixture is inside the window by the given number of days', () => {
  const draft = fixtureDraft(input(), now);
  assert.equal(draft.order.deliveredAt?.toISOString(), new Date(now.getTime() - 14 * DAY_MS).toISOString());
  assert.equal(draft.order.shippedAt.toISOString(), new Date(now.getTime() - 18 * DAY_MS).toISOString());
  assert.equal(draft.order.currency, 'USD');
  assert.equal(draft.order.items[0]?.price, 49.99);
  assert.equal(draft.order.tracking, null);
  assert.equal(draft.refund, null);
});

test('an in-transit fixture has no delivery date', () => {
  const draft = fixtureDraft(input({ status: 'in_transit', daysSinceDelivery: 14 }), now);
  assert.equal(draft.order.deliveredAt, null);
  assert.equal(draft.order.carrierStatus, 'Out for delivery');
  assert.equal(draft.order.tracking, '1ZTEST0000000001');
  assert.equal(draft.order.shippedAt.toISOString(), new Date(now.getTime() - DAY_MS).toISOString());
});

test('a refunded fixture posts the full total', () => {
  const draft = fixtureDraft(input({ refunded: true, total: 24 }), now);
  assert.deepEqual(draft.refund, {
    amount: 24,
    approvalId: 'APR-test',
    reason: 'test order',
    status: 'posted',
  });
});
