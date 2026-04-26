# LLM Chat Frontend

A Next.js-based chat interface for AI conversations, recreated from the original HTML version.

## Features

- Real-time chat with streaming responses
- Session management (create, load, delete chats)
- Markdown rendering for assistant messages
- Dark theme with custom styling
- **Multi-provider support**: OpenAI, OpenRouter, and Anthropic
- **API key management**: Secure local storage of API keys
- **Provider switching**: Easy switching between AI providers
- Responsive design

## Getting Started

### Prerequisites

- Node.js 18+
- Backend server running on `http://localhost:8000`

### Installation

1. Install dependencies:
```bash
npm install
```

2. Start the development server:
```bash
npm run dev
```

3. Open [http://localhost:3000](http://localhost:3000) in your browser.

## Configuration

### API Keys Setup

1. Click the ⚙ settings button in the top-right corner
2. Select your preferred AI provider (OpenRouter is set as default)
3. Enter your API keys for the providers you want to use:
   - **OpenAI**: `sk-...`
   - **OpenRouter**: `sk-or-v1-...`
   - **Anthropic**: `sk-ant-...`

### Supported Providers

- **OpenRouter** (Default): Access to multiple models including Claude, GPT-4, and more
- **OpenAI**: Direct access to OpenAI models
- **Anthropic**: Direct access to Claude models

API keys are stored locally in your browser and never sent to our servers.

## API Integration

The frontend expects a backend API at `http://localhost:8000` with the following endpoints:

- `GET /sessions` - List all chat sessions
- `GET /sessions/:id` - Get messages for a specific session
- `POST /chat` - Send a message (with streaming response)
  - Headers: `X-API-Key`, `X-Provider`
  - Body: `{ session_id, message, provider }`
- `DELETE /sessions/:id` - Delete a session

## Tech Stack

- Next.js 16
- React 19
- TypeScript
- Marked (for markdown parsing)
- Custom CSS with CSS variables

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.
