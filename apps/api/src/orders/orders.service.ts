import { Injectable } from '@nestjs/common';
import type { Prisma } from '@prisma/client';
import { PrismaService } from '../prisma/prisma.service.js';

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
