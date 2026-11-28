import { Controller, Get, NotFoundException, Param } from '@nestjs/common';
import { CustomersService } from './customers.service.js';

@Controller('customers')
export class CustomersController {
  constructor(private readonly customers: CustomersService) {}

  @Get()
  list() {
    return this.customers.list();
  }

  @Get(':customerId')
  async get(@Param('customerId') customerId: string) {
    const customer = await this.customers.getCustomer(customerId);
    if (!customer) throw new NotFoundException(`Customer ${customerId} not found`);
    return customer;
  }
}
