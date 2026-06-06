import { ChatInterface } from '@/components/ai/ChatInterface';
import { Bot } from 'lucide-react';

export default function AIAssistant() {
  return (
    <div className="flex flex-col h-[calc(100vh-8rem)]">
      {/* Header */}
      <div className="mb-4">
        <div className="flex items-center gap-3">
          <div className="flex items-center justify-center h-10 w-10 rounded-xl bg-indigo-600">
            <Bot className="h-5 w-5 text-white" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-white">AI Assistant</h1>
            <p className="text-sm text-zinc-400">Ask me about deals, prices, and marketplace insights</p>
          </div>
        </div>
      </div>

      {/* Suggestions */}
      <div className="flex gap-2 flex-wrap mb-4">
        {[
          'What makes a good deal?',
          'How do I spot scams?',
          'Best time to buy electronics?',
          'Compare marketplace fees',
        ].map((suggestion) => (
          <button
            key={suggestion}
            className="rounded-full border border-zinc-700 px-3 py-1 text-xs text-zinc-400 hover:border-indigo-500 hover:text-indigo-300 transition-colors"
          >
            {suggestion}
          </button>
        ))}
      </div>

      {/* Chat */}
      <div className="flex-1 rounded-xl border border-zinc-800 bg-[#1a1d2e] overflow-hidden">
        <ChatInterface />
      </div>
    </div>
  );
}
