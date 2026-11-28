import { Injectable } from '@nestjs/common';
import { PrismaService } from '../prisma/prisma.service.js';

@Injectable()
export class CustomersService {
  constructor(private readonly prisma: PrismaService) {}

  async list() {
    const customers = await this.prisma.customer.findMany({ orderBy: { id: 'asc' } });
    return customers.map((customer) => ({
      customer_id: customer.id,
      name: customer.name,
      email: customer.email,
    }));
  }

  async getCustomer(customerId: string) {
    const customer = await this.prisma.customer.findUnique({
      where: { id: customerId },
      include: { orders: { select: { id: true }, orderBy: { id: 'asc' } } },
    });
    if (!customer) return null;
    return {
      customer_id: customer.id,
      name: customer.name,
      email: customer.email,
      recent_order_ids: customer.orders.map((order) => order.id),
    };
  }
}
