import { HttpException, Injectable, ServiceUnavailableException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';

@Injectable()
export class RagClientService {
  private readonly baseUrl: string;
  private readonly authorization: string;

  constructor(config: ConfigService) {
    this.baseUrl = config.get<string>('RAG_URL') ?? 'http://localhost:8001';
    this.authorization = `Bearer ${config.getOrThrow<string>('RAG_AUTH_TOKEN').trim()}`;
  }

  async request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response;
    try {
      const headers = new Headers(init?.headers);
      headers.set('Authorization', this.authorization);
      response = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
    } catch {
      throw new ServiceUnavailableException('RAG service is unavailable');
    }
    if (!response.ok) {
      const detail = await response.text();
      throw new HttpException(detail || 'RAG request failed', response.status);
    }
    return (await response.json()) as T;
  }
}
