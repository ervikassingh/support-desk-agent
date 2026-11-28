import { Module } from '@nestjs/common';
import { ClientsModule } from '../clients/clients.module.js';
import { ChatController } from './chat.controller.js';
import { ChatService } from './chat.service.js';

@Module({
  imports: [ClientsModule],
  controllers: [ChatController],
  providers: [ChatService],
})
export class ChatModule {}
