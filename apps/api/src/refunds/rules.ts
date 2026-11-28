import { createHmac, timingSafeEqual } from 'node:crypto';

const DAY_MS = 24 * 60 * 60 * 1000;

export type Eligibility = {
  eligible: boolean;
  reason: string;
  max_amount: number;
  prior_refund_id?: string;
  order_id?: string;
};

export type OrderFacts = {
  status: string;
  total: number;
  deliveredAt: Date | null;
  returnWindowDays: number;
  refundId: string | null;
};

export type RefundRecord = {
  refund_id: string;
  order_id: string;
  amount: number;
  approval_id: string;
  reason?: string;
  status: string;
};

export type ExistingRefund = {
  refundId: string;
  orderId: string;
  amount: number;
  approvalId: string;
  reason: string | null;
  status: string;
};

export type IssueDecision =
  | { kind: 'error'; error: string }
  | { kind: 'replay'; record: RefundRecord }
  | { kind: 'create' };

export function approvalId(orderId: string, amount: number, secret: string): string {
  const cents = Math.round(amount * 100);
  const mac = createHmac('sha256', secret).update(`${orderId}:${cents}`).digest('hex');
  return `APR-${mac}`;
}

export function approvalMatches(
  orderId: string,
  amount: number,
  given: string | undefined,
  secret: string,
): boolean {
  if (!given?.trim() || !secret) return false;
  const expected = Buffer.from(approvalId(orderId, amount, secret));
  const actual = Buffer.from(given.trim());
  if (expected.length !== actual.length) return false;
  return timingSafeEqual(expected, actual);
}

export function checkEligibility(orderId: string, order: OrderFacts | null, now: Date): Eligibility {
  if (!order) {
    return { eligible: false, reason: `Order ${orderId} not found`, max_amount: 0 };
  }
  if (order.refundId) {
    return {
      eligible: false,
      reason: 'Order already refunded',
      max_amount: 0,
      prior_refund_id: order.refundId,
    };
  }
  if (order.status === 'in_transit') {
    return {
      eligible: false,
      reason: 'Order still in transit; wait until delivered',
      max_amount: 0,
    };
  }
  const opensAt = order.deliveredAt?.getTime();
  const closesAt = opensAt == null ? null : opensAt + order.returnWindowDays * DAY_MS;
  if (closesAt == null || now.getTime() > closesAt) {
    return { eligible: false, reason: 'Outside return window', max_amount: 0 };
  }
  return {
    eligible: true,
    reason: 'Within return window and not previously refunded',
    max_amount: order.total,
    order_id: orderId,
  };
}

const REFUSED =
  'issue_refund refused: approval_id is missing or does not match this order and amount.';

export function decideIssue(input: {
  orderId: string;
  order: OrderFacts | null;
  existing: ExistingRefund | null;
  amount: number;
  approvalId: string | undefined;
  now: Date;
  secret: string;
}): IssueDecision {
  if (!approvalMatches(input.orderId, input.amount, input.approvalId, input.secret)) {
    return { kind: 'error', error: REFUSED };
  }
  if (input.existing) {
    if (input.existing.approvalId === input.approvalId) {
      return {
        kind: 'replay',
        record: {
          refund_id: input.existing.refundId,
          order_id: input.existing.orderId,
          amount: input.existing.amount,
          approval_id: input.existing.approvalId,
          reason: input.existing.reason ?? undefined,
          status: input.existing.status,
        },
      };
    }
    return { kind: 'error', error: 'Order already refunded' };
  }
  const eligibility = checkEligibility(input.orderId, input.order, input.now);
  if (!eligibility.eligible) {
    return { kind: 'error', error: eligibility.reason };
  }
  if (input.amount <= 0 || input.amount > eligibility.max_amount) {
    return {
      kind: 'error',
      error: `Amount ${input.amount} outside eligible max ${eligibility.max_amount}`,
    };
  }
  return { kind: 'create' };
}
