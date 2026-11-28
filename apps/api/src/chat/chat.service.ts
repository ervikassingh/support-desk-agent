import { BadRequestException, Injectable } from '@nestjs/common';
import { AgentClientService } from '../clients/agent-client.service.js';

@Injectable()
export class ChatService {
  constructor(private readonly agent: AgentClientService) {}

  async handleChat(body: { message?: string; threadId?: string | null }) {
    if (!body.message?.trim()) {
      throw new BadRequestException('message is required');
    }

    // Auth/session stubs can wrap this later. Chat still proxies to the agent.
    // Order tools are the /mcp endpoint, not this route.
    return this.agent.chat({
      message: body.message.trim(),
      threadId: body.threadId,
    });
  }
}
