import { CanActivate, ExecutionContext, Injectable, UnauthorizedException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { timingSafeEqual } from 'node:crypto';

@Injectable()
export class McpBearerGuard implements CanActivate {
  private readonly expected: string;

  constructor(config: ConfigService) {
    this.expected = config.getOrThrow<string>('MCP_AUTH_TOKEN').trim();
  }

  canActivate(context: ExecutionContext): boolean {
    const request = context.switchToHttp().getRequest<{ headers: Record<string, string | undefined> }>();
    const header = request.headers.authorization ?? '';
    const token = header.startsWith('Bearer ') ? header.slice('Bearer '.length).trim() : '';
    const actual = Buffer.from(token);
    const wanted = Buffer.from(this.expected);
    if (!this.expected || actual.length !== wanted.length || !timingSafeEqual(actual, wanted)) {
      throw new UnauthorizedException();
    }
    return true;
  }
}
