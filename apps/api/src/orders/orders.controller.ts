import { Controller, Get, NotFoundException, Param } from '@nestjs/common';
import { OrdersService } from './orders.service.js';

@Controller('orders')
export class OrdersController {
  constructor(private readonly orders: OrdersService) {}

  @Get(':orderId')
  async get(@Param('orderId') orderId: string) {
    const order = await this.orders.getOrder(orderId);
    if (!order) throw new NotFoundException(`Order ${orderId} not found`);
    return order;
  }

  @Get(':orderId/shipping')
  async shipping(@Param('orderId') orderId: string) {
    const shipping = await this.orders.getShipping(orderId);
    if (!shipping) throw new NotFoundException(`Order ${orderId} not found`);
    return shipping;
  }
}
