import { Controller, Get, NotFoundException, Param } from '@nestjs/common';
import { RefundsService } from './refunds.service.js';

@Controller('orders/:orderId')
export class RefundsController {
  constructor(private readonly refunds: RefundsService) {}

  @Get('refund-eligibility')
  async eligibility(@Param('orderId') orderId: string) {
    const eligibility = await this.refunds.findEligibility(orderId);
    if (!eligibility) throw new NotFoundException(`Order ${orderId} not found`);
    return eligibility;
  }
}
