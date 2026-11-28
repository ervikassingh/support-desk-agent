import {
  BadRequestException,
  Body,
  ConflictException,
  Controller,
  Delete,
  Get,
  NotFoundException,
  Param,
  Post,
} from '@nestjs/common';
import { OrdersService } from './orders.service.js';
import type { FixtureInput, FixtureStatus } from './fixtures.js';

type CreateBody = {
  order_id?: string;
  customer_id?: string;
  status?: string;
  total?: number;
  days_since_delivery?: number;
  return_window_days?: number;
  refunded?: boolean;
};

function wholeNumber(value: unknown, name: string, max: number): number {
  const number = typeof value === 'number' ? value : Number(value);
  if (!Number.isInteger(number) || number < 0 || number > max) {
    throw new BadRequestException(`${name} must be a whole number from 0 to ${max}`);
  }
  return number;
}

function parseCreate(body: CreateBody): FixtureInput {
  const orderId = body.order_id?.trim() ?? '';
  if (!/^[A-Za-z0-9_-]{1,40}$/.test(orderId)) {
    throw new BadRequestException('order_id must be 1–40 letters, numbers, underscores, or hyphens');
  }
  const customerId = body.customer_id?.trim() ?? '';
  if (!customerId) throw new BadRequestException('customer_id is required');
  if (body.status !== 'delivered' && body.status !== 'in_transit') {
    throw new BadRequestException('status must be delivered or in_transit');
  }
  const total = typeof body.total === 'number' ? body.total : Number(body.total);
  if (!Number.isFinite(total) || total <= 0 || total > 1_000_000) {
    throw new BadRequestException('total must be greater than 0');
  }
  const status = body.status as FixtureStatus;
  return {
    orderId,
    customerId,
    status,
    total: Math.round(total * 100) / 100,
    daysSinceDelivery:
      status === 'delivered' ? wholeNumber(body.days_since_delivery ?? 0, 'days_since_delivery', 3650) : 0,
    returnWindowDays: wholeNumber(body.return_window_days, 'return_window_days', 3650),
    refunded: body.refunded === true,
  };
}

@Controller('orders')
export class OrdersController {
  constructor(private readonly orders: OrdersService) {}

  @Get()
  list() {
    return this.orders.list();
  }

  @Post()
  async create(@Body() body: CreateBody) {
    const input = parseCreate(body ?? {});
    const result = await this.orders.create(input);
    if ('error' in result) {
      if (result.error === 'duplicate') {
        throw new ConflictException(`Order ${input.orderId} already exists`);
      }
      throw new NotFoundException(`Customer ${input.customerId} not found`);
    }
    return result.order;
  }

  @Get(':orderId')
  async get(@Param('orderId') orderId: string) {
    const order = await this.orders.getOrder(orderId);
    if (!order) throw new NotFoundException(`Order ${orderId} not found`);
    return order;
  }

  @Delete(':orderId')
  async remove(@Param('orderId') orderId: string) {
    const removed = await this.orders.remove(orderId);
    if (!removed) throw new NotFoundException(`Order ${orderId} not found`);
    return { order_id: orderId, deleted: true };
  }

  @Get(':orderId/shipping')
  async shipping(@Param('orderId') orderId: string) {
    const shipping = await this.orders.getShipping(orderId);
    if (!shipping) throw new NotFoundException(`Order ${orderId} not found`);
    return shipping;
  }
}
