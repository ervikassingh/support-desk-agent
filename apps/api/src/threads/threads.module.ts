import { Module } from '@nestjs/common';
import { ClientsModule } from '../clients/clients.module.js';
import { ThreadsController } from './threads.controller.js';

@Module({
  imports: [ClientsModule],
  controllers: [ThreadsController],
})
export class ThreadsModule {}
