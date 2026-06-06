import { useState, useRef, useEffect } from 'react';
import { Send, Bot, User } from 'lucide-react';
import { useMutation } from '@tanstack/react-query';
import { sendMessage } from '@/api/ai';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import type { AIMessage } from '@/types';
import { cn, formatRelativeTime } from '@/lib/utils';

// Simple id generator
function uid() {
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

interface Props {
  listingContextId?: number;
}

export function ChatInterface({ listingContextId }: Props) {
  const [messages, setMessages] = useState<AIMessage[]>([
    {
      id: uid(),
      role: 'assistant',
      content: 'Hi! I\'m your AI deal assistant. Ask me about listings, prices, or whether a deal is worth it.',
      timestamp: new Date().toISOString(),
    },
  ]);
  const [input, setInput] = useState('');
  const bottomRef = useRef<HTMLDivElement>(null);

  const mutation = useMutation({
    mutationFn: ({ message }: { message: string }) =>
      sendMessage(message, listingContextId),
    onSuccess: (data) => {
      setMessages((prev) => [
        ...prev,
        {
          id: uid(),
          role: 'assistant',
          content: data.response,
          reasoning: data.reasoning,
          timestamp: new Date().toISOString(),
        },
      ]);
    },
    onError: () => {
      setMessages((prev) => [
        ...prev,
        {
          id: uid(),
          role: 'assistant',
          content: 'Sorry, I encountered an error. Please try again.',
          timestamp: new Date().toISOString(),
        },
      ]);
    },
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleSend = () => {
    const text = input.trim();
    if (!text || mutation.isPending) return;

    setMessages((prev) => [
      ...prev,
      {
        id: uid(),
        role: 'user',
        content: text,
        timestamp: new Date().toISOString(),
      },
    ]);
    setInput('');
    mutation.mutate({ message: text });
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="flex flex-col h-full">
      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={cn('flex gap-3', msg.role === 'user' && 'flex-row-reverse')}
          >
            {/* Avatar */}
            <div
              className={cn(
                'flex-shrink-0 flex items-center justify-center h-8 w-8 rounded-full',
                msg.role === 'assistant' ? 'bg-indigo-600' : 'bg-zinc-700'
              )}
            >
              {msg.role === 'assistant' ? (
                <Bot className="h-4 w-4 text-white" />
              ) : (
                <User className="h-4 w-4 text-white" />
              )}
            </div>

            {/* Bubble */}
            <div className={cn('max-w-[75%] space-y-1', msg.role === 'user' && 'items-end flex flex-col')}>
              <div
                className={cn(
                  'rounded-xl px-4 py-2.5 text-sm',
                  msg.role === 'assistant'
                    ? 'bg-[#1a1d2e] border border-zinc-800 text-zinc-200'
                    : 'bg-indigo-600 text-white'
                )}
              >
                <p className="whitespace-pre-wrap">{msg.content}</p>
              </div>
              {msg.reasoning && (
                <details className="text-xs text-zinc-600">
                  <summary className="cursor-pointer hover:text-zinc-400">View reasoning</summary>
                  <p className="mt-1 text-zinc-500 pl-2 border-l border-zinc-800">{msg.reasoning}</p>
                </details>
              )}
              <p className="text-[10px] text-zinc-600">{formatRelativeTime(msg.timestamp)}</p>
            </div>
          </div>
        ))}

        {mutation.isPending && (
          <div className="flex gap-3">
            <div className="flex items-center justify-center h-8 w-8 rounded-full bg-indigo-600 flex-shrink-0">
              <Bot className="h-4 w-4 text-white" />
            </div>
            <div className="bg-[#1a1d2e] border border-zinc-800 rounded-xl px-4 py-3 flex items-center gap-2">
              <Spinner size="sm" />
              <span className="text-sm text-zinc-400">Thinking...</span>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="border-t border-zinc-800 p-4">
        <div className="flex gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about deals, prices, or listings..."
            rows={1}
            className="flex-1 resize-none rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white placeholder:text-zinc-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 min-h-[38px] max-h-32"
            style={{ height: 'auto' }}
            onInput={(e) => {
              const target = e.target as HTMLTextAreaElement;
              target.style.height = 'auto';
              target.style.height = target.scrollHeight + 'px';
            }}
          />
          <Button
            onClick={handleSend}
            disabled={!input.trim() || mutation.isPending}
            size="icon"
          >
            <Send className="h-4 w-4" />
          </Button>
        </div>
        <p className="text-[10px] text-zinc-600 mt-1.5 text-center">
          Press Enter to send, Shift+Enter for new line
        </p>
      </div>
    </div>
  );
}
