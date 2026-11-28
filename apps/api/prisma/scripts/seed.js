// Seeds the four demo orders into support_data. Skips when customers already exist.
// Run: pnpm --filter api seed   (or `prisma migrate reset`, which runs it too)
import { PrismaClient } from '@prisma/client';

const DAY_MS = 24 * 60 * 60 * 1000;

function daysAgo(days, now) {
  return new Date(now.getTime() - days * DAY_MS);
}

export async function seedFixtures(prisma, now = new Date()) {
  await prisma.customer.createMany({
    data: [
      { id: 'CUS-1', name: 'Alex Rivera', email: 'alex@example.com' },
      { id: 'CUS-2', name: 'Jordan Lee', email: 'jordan@example.com' },
      { id: 'CUS-GUEST', name: 'Guest Checkout', email: 'guest@example.com' },
    ],
  });

  await prisma.order.createMany({
    data: [
      {
        id: 'ORD-1001',
        customerId: 'CUS-1',
        status: 'delivered',
        total: 49.99,
        currency: 'USD',
        items: [{ sku: 'MUG-01', name: 'Ceramic Mug', qty: 1, price: 49.99 }],
        shippedAt: daysAgo(18, now),
        deliveredAt: daysAgo(14, now),
        returnWindowDays: 30,
      },
      {
        id: 'ORD-1002',
        customerId: 'CUS-2',
        status: 'in_transit',
        total: 129,
        currency: 'USD',
        items: [{ sku: 'BAG-02', name: 'Tote Bag', qty: 2, price: 64.5 }],
        shippedAt: daysAgo(1, now),
        carrierStatus: 'Out for delivery',
        tracking: '1Z999AA10123456784',
        returnWindowDays: 30,
      },
      {
        id: 'ORD-1003',
        customerId: 'CUS-1',
        status: 'delivered',
        total: 899,
        currency: 'USD',
        items: [{ sku: 'WATCH-9', name: 'High-value Watch', qty: 1, price: 899 }],
        shippedAt: daysAgo(124, now),
        deliveredAt: daysAgo(120, now),
        returnWindowDays: 30,
      },
      {
        id: 'ORD-1004',
        customerId: 'CUS-GUEST',
        status: 'delivered',
        total: 24,
        currency: 'USD',
        items: [{ sku: 'SOCK-3', name: 'Socks', qty: 3, price: 8 }],
        shippedAt: daysAgo(24, now),
        deliveredAt: daysAgo(20, now),
        returnWindowDays: 30,
      },
    ],
  });

  await prisma.refund.create({
    data: {
      id: 'REF-9',
      orderId: 'ORD-1004',
      amount: 24,
      approvalId: 'APR-seed',
      reason: 'seed',
      status: 'posted',
    },
  });
}

const prisma = new PrismaClient();

try {
  if ((await prisma.customer.count()) > 0) {
    console.log('support_data already has customers; skipping seed');
  } else {
    await seedFixtures(prisma);
    console.log('seeded support_data with 3 customers, 4 orders, 1 refund');
  }
} finally {
  await prisma.$disconnect();
}
