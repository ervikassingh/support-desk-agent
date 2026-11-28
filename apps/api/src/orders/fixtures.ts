const DAY_MS = 24 * 60 * 60 * 1000;

export type FixtureStatus = 'delivered' | 'in_transit';

export type FixtureInput = {
  orderId: string;
  customerId: string;
  status: FixtureStatus;
  total: number;
  daysSinceDelivery: number;
  returnWindowDays: number;
  refunded: boolean;
};

export type FixtureDraft = {
  order: {
    id: string;
    customerId: string;
    status: FixtureStatus;
    total: number;
    currency: 'USD';
    items: { sku: string; name: string; qty: number; price: number }[];
    shippedAt: Date;
    deliveredAt: Date | null;
    carrierStatus: string | null;
    tracking: string | null;
    returnWindowDays: number;
  };
  refund: { amount: number; approvalId: string; reason: string; status: 'posted' } | null;
};

export function fixtureDraft(input: FixtureInput, now: Date): FixtureDraft {
  const inTransit = input.status === 'in_transit';
  const deliveredAt = inTransit
    ? null
    : new Date(now.getTime() - input.daysSinceDelivery * DAY_MS);
  const shippedAt = inTransit
    ? new Date(now.getTime() - DAY_MS)
    : new Date(deliveredAt!.getTime() - 4 * DAY_MS);

  return {
    order: {
      id: input.orderId,
      customerId: input.customerId,
      status: input.status,
      total: input.total,
      currency: 'USD',
      items: [{ sku: 'TEST-01', name: 'Test item', qty: 1, price: input.total }],
      shippedAt,
      deliveredAt,
      carrierStatus: inTransit ? 'Out for delivery' : null,
      tracking: inTransit ? '1ZTEST0000000001' : null,
      returnWindowDays: input.returnWindowDays,
    },
    refund: input.refunded
      ? {
          amount: input.total,
          approvalId: 'APR-test',
          reason: 'test order',
          status: 'posted',
        }
      : null,
  };
}
