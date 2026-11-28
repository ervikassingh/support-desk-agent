import { randomUUID } from 'node:crypto';
import { Injectable } from '@nestjs/common';
import { Prisma } from '@prisma/client';
import { PrismaService } from '../prisma/prisma.service.js';
import { fixtureDraft, type FixtureInput } from './fixtures.js';

export type OrderWithRefund = Prisma.OrderGetPayload<{ include: { refund: true } }>;

function orderJson(order: OrderWithRefund) {
  return {
    order_id: order.id,
    customer_id: order.customerId,
    status: order.status,
    total: Number(order.total),
    currency: order.currency,
    items: order.items,
    shipped_at: order.shippedAt?.toISOString() ?? null,
    delivered_at: order.deliveredAt?.toISOString() ?? null,
    carrier_status: order.carrierStatus ?? undefined,
    tracking: order.tracking ?? undefined,
    return_window_days: order.returnWindowDays,
    already_refunded: order.refund != null,
    prior_refund_id: order.refund?.id,
  };
}

@Injectable()
export class OrdersService {
  constructor(private readonly prisma: PrismaService) {}

  findWithRefund(orderId: string): Promise<OrderWithRefund | null> {
    return this.prisma.order.findUnique({ where: { id: orderId }, include: { refund: true } });
  }

  async getOrder(orderId: string) {
    const order = await this.findWithRefund(orderId);
    return order ? orderJson(order) : null;
  }

  async list() {
    const orders = await this.prisma.order.findMany({
      include: { refund: true, customer: true },
      orderBy: { id: 'asc' },
    });
    return orders.map((order) => ({
      ...orderJson(order),
      customer_name: order.customer.name,
    }));
  }

  async create(input: FixtureInput) {
    const draft = fixtureDraft(input, new Date());
    try {
      const created = await this.prisma.$transaction(async (tx) => {
        const customer = await tx.customer.findUnique({ where: { id: input.customerId } });
        if (!customer) return null;
        const order = await tx.order.create({
          data: {
            ...draft.order,
            items: draft.order.items as Prisma.InputJsonValue,
          },
        });
        if (draft.refund) {
          await tx.refund.create({
            data: {
              id: `REF-${randomUUID().slice(0, 8)}`,
              orderId: order.id,
              amount: draft.refund.amount,
              approvalId: draft.refund.approvalId,
              reason: draft.refund.reason,
              status: draft.refund.status,
            },
          });
        }
        return tx.order.findUniqueOrThrow({ where: { id: order.id }, include: { refund: true } });
      });
      if (!created) return { error: 'missing_customer' as const };
      return { order: orderJson(created) };
    } catch (error) {
      if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2002') {
        return { error: 'duplicate' as const };
      }
      if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2003') {
        return { error: 'missing_customer' as const };
      }
      throw error;
    }
  }

  async remove(orderId: string): Promise<boolean> {
    const existing = await this.prisma.order.findUnique({ where: { id: orderId } });
    if (!existing) return false;
    await this.prisma.$transaction([
      this.prisma.refund.deleteMany({ where: { orderId } }),
      this.prisma.order.delete({ where: { id: orderId } }),
    ]);
    return true;
  }

  async getShipping(orderId: string) {
    const order = await this.getOrder(orderId);
    if (!order) return null;
    return {
      order_id: order.order_id,
      status: order.status,
      carrier_status: order.carrier_status,
      tracking: order.tracking,
      shipped_at: order.shipped_at,
      delivered_at: order.delivered_at,
    };
  }
}
