import { Injectable, Logger, type OnModuleDestroy, type OnModuleInit } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { PrismaClient } from '@prisma/client';

@Injectable()
export class PrismaService extends PrismaClient implements OnModuleInit, OnModuleDestroy {
  private readonly logger = new Logger(PrismaService.name);

  constructor(config: ConfigService) {
    super({ datasourceUrl: config.getOrThrow<string>('ORDERS_DATABASE_URL') });
  }

  async onModuleInit(): Promise<void> {
    await this.$connect();
    this.logger.log('support_data database connected');
  }

  async onModuleDestroy(): Promise<void> {
    await this.$disconnect();
  }
}
