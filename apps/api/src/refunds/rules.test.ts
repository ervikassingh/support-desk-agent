import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import test from 'node:test';
import {
  approvalId,
  approvalMatches,
  checkEligibility,
  decideIssue,
  type OrderFacts,
} from './rules.js';

const secret = 'dev-approval-secret';
const now = new Date('2026-11-28T00:00:00Z');

function daysBefore(days: number): Date {
  return new Date(now.getTime() - days * 24 * 60 * 60 * 1000);
}

const eligibleOrder: OrderFacts = {
  status: 'delivered',
  total: 49.99,
  deliveredAt: daysBefore(14),
  returnWindowDays: 30,
  refundId: null,
};

test('approval id is the hmac of order and cents', () => {
  const mac = createHmac('sha256', secret).update('ORD-1001:4999').digest('hex');
  assert.equal(approvalId('ORD-1001', 49.99, secret), `APR-${mac}`);
  assert.equal(approvalMatches('ORD-1001', 49.99, `APR-${mac}`, secret), true);
  assert.equal(approvalMatches('ORD-1001', 49.99, 'APR-not-a-real-approval', secret), false);
  assert.equal(approvalMatches('ORD-1001', 10, `APR-${mac}`, secret), false);
  assert.equal(approvalMatches('ORD-1001', 49.99, undefined, secret), false);
});

test('eligibility follows delivery, transit, and an existing refund', () => {
  assert.equal(checkEligibility('ORD-1001', eligibleOrder, now).eligible, true);
  assert.equal(checkEligibility('ORD-1001', eligibleOrder, now).max_amount, 49.99);

  const stale = checkEligibility('ORD-1003', { ...eligibleOrder, deliveredAt: daysBefore(120) }, now);
  assert.equal(stale.eligible, false);
  assert.equal(stale.reason, 'Outside return window');

  const transit = checkEligibility('ORD-1002', { ...eligibleOrder, status: 'in_transit', deliveredAt: null }, now);
  assert.equal(transit.eligible, false);
  assert.match(transit.reason, /in transit/);

  const refunded = checkEligibility('ORD-1004', { ...eligibleOrder, refundId: 'REF-9' }, now);
  assert.equal(refunded.eligible, false);
  assert.equal(refunded.prior_refund_id, 'REF-9');

  assert.match(checkEligibility('ORD-404', null, now).reason, /not found/);
});

test('issue_refund refuses a bad approval, a bad amount, a second refund, and replays the same one', () => {
  const signed = approvalId('ORD-1001', 49.99, secret);
  const base = {
    orderId: 'ORD-1001',
    order: eligibleOrder,
    existing: null,
    amount: 49.99,
    approvalId: signed,
    now,
    secret,
  };

  assert.equal(decideIssue({ ...base, approvalId: undefined }).kind, 'error');
  assert.equal(decideIssue({ ...base, amount: 0, approvalId: approvalId('ORD-1001', 0, secret) }).kind, 'error');
  assert.equal(decideIssue({ ...base, amount: 80, approvalId: approvalId('ORD-1001', 80, secret) }).kind, 'error');
  assert.equal(decideIssue(base).kind, 'create');

  const replay = decideIssue({
    ...base,
    existing: {
      refundId: 'REF-1',
      orderId: 'ORD-1001',
      amount: 49.99,
      approvalId: signed,
      reason: 'customer requested refund',
      status: 'posted',
    },
  });
  assert.equal(replay.kind, 'replay');
  if (replay.kind === 'replay') assert.equal(replay.record.refund_id, 'REF-1');

  const second = decideIssue({
    ...base,
    amount: 10,
    approvalId: approvalId('ORD-1001', 10, secret),
    existing: {
      refundId: 'REF-1',
      orderId: 'ORD-1001',
      amount: 49.99,
      approvalId: signed,
      reason: null,
      status: 'posted',
    },
  });
  assert.deepEqual(second, { kind: 'error', error: 'Order already refunded' });
});
