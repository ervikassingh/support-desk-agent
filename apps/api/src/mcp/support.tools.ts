import { Injectable } from '@nestjs/common';
import { Tool } from '@nestjs/mcp';
import * as z from 'zod';
import { CustomersService } from '../customers/customers.service.js';
import { OrdersService } from '../orders/orders.service.js';
import { RefundsService } from '../refunds/refunds.service.js';

@Injectable()
export class SupportTools {
  constructor(
    private readonly customers: CustomersService,
    private readonly orders: OrdersService,
    private readonly refunds: RefundsService,
  ) {}

  @Tool({
    name: 'get_order',
    description: '[read] Order by id: items, totals, status, customer',
    inputSchema: z.object({ order_id: z.string() }),
  })
  async getOrder({ order_id }: { order_id: string }) {
    const order = await this.orders.getOrder(order_id);
    return order ?? { error: `Order ${order_id} not found` };
  }

  @Tool({
    name: 'get_shipping_status',
    description: '[read] Carrier status and timestamps',
    inputSchema: z.object({ order_id: z.string() }),
  })
  async getShippingStatus({ order_id }: { order_id: string }) {
    const shipping = await this.orders.getShipping(order_id);
    return shipping ?? { error: `Order ${order_id} not found` };
  }

  @Tool({
    name: 'check_refund_eligibility',
    description: '[read] Window, prior refunds, item eligibility, max amount',
    inputSchema: z.object({ order_id: z.string() }),
  })
  checkEligibility({ order_id }: { order_id: string }) {
    return this.refunds.checkEligibility(order_id);
  }

  @Tool({
    name: 'get_customer',
    description: '[read] Customer record and recent orders',
    inputSchema: z.object({ customer_id: z.string() }),
  })
  async getCustomer({ customer_id }: { customer_id: string }) {
    const customer = await this.customers.getCustomer(customer_id);
    return customer ?? { error: `Customer ${customer_id} not found` };
  }

  @Tool({
    name: 'issue_refund',
    description: '[write,scoped] Posts the approved amount. Rejects calls with no approval_id.',
    inputSchema: z.object({
      order_id: z.string(),
      amount: z.number(),
      approval_id: z.string().optional(),
      reason: z.string().optional(),
    }),
  })
  issueRefund(input: { order_id: string; amount: number; approval_id?: string; reason?: string }) {
    return this.refunds.issueRefund(input);
  }

  @Tool({
    name: 'escalate_to_human',
    description: '[write] Hands the thread to a person with a short summary',
    inputSchema: z.object({
      thread_id: z.string(),
      summary: z.string(),
    }),
  })
  escalate({ thread_id, summary }: { thread_id: string; summary: string }) {
    return {
      escalated: true,
      thread_id,
      summary,
      queue: 'human-support-stub',
    };
  }
}
