import { Module, UseGuards } from '@nestjs/common';
import { McpModule } from '@nestjs/mcp';
import { CustomersModule } from '../customers/customers.module.js';
import { OrdersModule } from '../orders/orders.module.js';
import { RefundsModule } from '../refunds/refunds.module.js';
import { McpBearerGuard } from '../auth/mcp-bearer.guard.js';
import { SupportTools } from './support.tools.js';

@Module({
  imports: [
    CustomersModule,
    OrdersModule,
    RefundsModule,
    McpModule.forRoot({
      name: 'support-desk',
      version: '0.1.0',
      decorators: [UseGuards(McpBearerGuard)],
      http: { allowedHosts: ['localhost', '127.0.0.1'] },
    }),
  ],
  providers: [SupportTools],
})
export class SupportMcpModule {}
