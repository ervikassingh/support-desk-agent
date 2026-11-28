import { Module } from '@nestjs/common';
import { ClientsModule } from '../clients/clients.module.js';
import { EvalsController } from './evals.controller.js';
import { EvalsService } from './evals.service.js';

@Module({
  imports: [ClientsModule],
  controllers: [EvalsController],
  providers: [EvalsService],
})
export class EvalsModule {}
