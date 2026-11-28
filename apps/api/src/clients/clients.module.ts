import { Module } from '@nestjs/common';
import { AgentClientService } from './agent-client.service.js';
import { RagClientService } from './rag-client.service.js';

@Module({
  providers: [AgentClientService, RagClientService],
  exports: [AgentClientService, RagClientService],
})
export class ClientsModule {}
