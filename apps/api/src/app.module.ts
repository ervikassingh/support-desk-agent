import { Module } from '@nestjs/common';
import { ConfigModule } from '@nestjs/config';
import { ApprovalsModule } from './approvals/approvals.module.js';
import { ChatModule } from './chat/chat.module.js';
import { CustomersModule } from './customers/customers.module.js';
import { validateEnv } from './config/env.js';
import { DocumentsModule } from './documents/documents.module.js';
import { EvalsModule } from './evals/evals.module.js';
import { HealthController } from './health.controller.js';
import { SupportMcpModule } from './mcp/mcp.module.js';
import { OrdersModule } from './orders/orders.module.js';
import { PrismaModule } from './prisma/prisma.module.js';
import { RefundsModule } from './refunds/refunds.module.js';
import { ThreadsModule } from './threads/threads.module.js';

@Module({
  imports: [
    ConfigModule.forRoot({
      isGlobal: true,
      envFilePath: ['.env', '../../.env'],
      validate: validateEnv,
    }),
    PrismaModule,
    ThreadsModule,
    ChatModule,
    ApprovalsModule,
    DocumentsModule,
    EvalsModule,
    CustomersModule,
    OrdersModule,
    RefundsModule,
    SupportMcpModule,
  ],
  controllers: [HealthController],
})
export class AppModule {}
