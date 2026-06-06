import client from './client';

interface AIResponse {
  response: string;
  reasoning?: string;
}

export async function sendMessage(
  message: string,
  listing_context_id?: number
): Promise<AIResponse> {
  const { data } = await client.post<AIResponse>('/api/v1/ai/chat', {
    message,
    listing_context_id,
  });
  return data;
}
