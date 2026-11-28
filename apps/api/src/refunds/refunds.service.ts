import { randomUUID } from 'node:crypto';
import { Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { Prisma, type Refund } from '@prisma/client';
import { OrdersService, type OrderWithRefund } from '../orders/orders.service.js';
import { PrismaService } from '../prisma/prisma.service.js';
import {
  checkEligibility,
  decideIssue,
  type ExistingRefund,
  type OrderFacts,
  type RefundRecord,
} from './rules.js';

function facts(order: OrderWithRefund): OrderFacts {
  return {
    status: order.status,
    total: Number(order.total),
    deliveredAt: order.deliveredAt,
    returnWindowDays: order.returnWindowDays,
    refundId: order.refund?.id ?? null,
  };
}

function existingRefund(order: OrderWithRefund): ExistingRefund | null {
  if (!order.refund) return null;
  return {
    refundId: order.refund.id,
    orderId: order.id,
    amount: Number(order.refund.amount),
    approvalId: order.refund.approvalId,
    reason: order.refund.reason,
    status: order.refund.status,
  };
}

function refundJson(row: Refund): RefundRecord {
  return {
    refund_id: row.id,
    order_id: row.orderId,
    amount: Number(row.amount),
    approval_id: row.approvalId,
    reason: row.reason ?? undefined,
    status: row.status,
  };
}

@Injectable()
export class RefundsService {
  private readonly approvalSecret: string;

  constructor(
    private readonly prisma: PrismaService,
    private readonly orders: OrdersService,
    config: ConfigService,
  ) {
    this.approvalSecret = config.getOrThrow<string>('APPROVAL_SECRET').trim();
  }

  async checkEligibility(orderId: string) {
    const order = await this.orders.findWithRefund(orderId);
    return checkEligibility(orderId, order ? facts(order) : null, new Date());
  }

  async findEligibility(orderId: string) {
    const order = await this.orders.findWithRefund(orderId);
    return order ? checkEligibility(orderId, facts(order), new Date()) : null;
  }

  async issueRefund(input: {
    order_id: string;
    amount: number;
    approval_id?: string;
    reason?: string;
  }): Promise<RefundRecord | { error: string }> {
    const loaded = await this.orders.findWithRefund(input.order_id);
    const decision = decideIssue({
      orderId: input.order_id,
      order: loaded ? facts(loaded) : null,
      existing: loaded ? existingRefund(loaded) : null,
      amount: input.amount,
      approvalId: input.approval_id,
      now: new Date(),
      secret: this.approvalSecret,
    });
    if (decision.kind === 'error') return { error: decision.error };
    if (decision.kind === 'replay') return decision.record;

    try {
      const row = await this.prisma.$transaction(async (tx) => {
        const existing = await tx.refund.findUnique({ where: { orderId: input.order_id } });
        if (existing) return existing;
        return tx.refund.create({
          data: {
            id: `REF-${randomUUID().slice(0, 8)}`,
            orderId: input.order_id,
            amount: input.amount,
            approvalId: input.approval_id!,
            reason: input.reason,
            status: 'posted',
          },
        });
      });
      if (row.approvalId !== input.approval_id) return { error: 'Order already refunded' };
      return refundJson(row);
    } catch (error) {
      if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2002') {
        const existing = await this.prisma.refund.findUnique({ where: { orderId: input.order_id } });
        if (existing && existing.approvalId === input.approval_id) return refundJson(existing);
        return { error: 'Order already refunded' };
      }
      throw error;
    }
  }
}
