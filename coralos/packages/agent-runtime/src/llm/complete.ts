/**
 * LLM pillar — one provider-agnostic `complete()` call.
 */
export type LlmProvider = 'anthropic' | 'openai' | 'venice' | 'gemini'

export function pickProvider(): LlmProvider {
  const p = process.env.LLM_PROVIDER?.toLowerCase()
  if (p === 'openai' || p === 'anthropic' || p === 'venice' || p === 'gemini') return p
  if (process.env.OPENAI_API_KEY) return 'openai'
  if (process.env.VENICE_API_KEY) return 'venice'
  if (process.env.GEMINI_API_KEY) return 'gemini'
  return 'anthropic'
}

const DEFAULT_MODEL: Record<LlmProvider, string> = {
  anthropic: 'claude-haiku-4-5-20251001',
  openai:    'gpt-4o-mini',
  venice:    'llama-3.3-70b',
  gemini:    'gemini-2.0-flash',
}

export interface CompleteOpts {
  system: string
  user: string
  model?: string
  maxTokens?: number
}

export async function complete(opts: CompleteOpts): Promise<string> {
  const provider  = pickProvider()
  const model     = opts.model ?? process.env.LLM_MODEL ?? DEFAULT_MODEL[provider]
  const maxTokens = opts.maxTokens ?? 512
  const trace     = process.env.TRACE === '1'
  if (trace) console.error(`[llm] provider=${provider} model=${model}`)

  const text =
    provider === 'openai'    ? await completeOpenAI(opts, model, maxTokens)
    : provider === 'venice'  ? await completeVenice(opts, model, maxTokens)
    : provider === 'gemini'  ? await completeGemini(opts, model, maxTokens)
    : await completeAnthropic(opts, model, maxTokens)

  if (trace) console.error(`[llm] ← ${text.slice(0, 300)}`)
  return text
}

async function completeAnthropic(opts: CompleteOpts, model: string, maxTokens: number): Promise<string> {
  const key = process.env.ANTHROPIC_API_KEY
  if (!key) throw new Error('ANTHROPIC_API_KEY not set')
  const res = await fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST',
    headers: { 'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
    body: JSON.stringify({
      model, max_tokens: maxTokens, system: opts.system,
      messages: [{ role: 'user', content: opts.user }],
    }),
  })
  if (!res.ok) throw new Error(`Anthropic ${res.status}: ${(await res.text()).slice(0, 200)}`)
  const data = (await res.json()) as { content?: Array<{ type: string; text?: string }> }
  return (data.content ?? []).filter((c) => c.type === 'text').map((c) => c.text ?? '').join('').trim()
}

async function completeOpenAI(opts: CompleteOpts, model: string, maxTokens: number): Promise<string> {
  const key = process.env.OPENAI_API_KEY
  if (!key) throw new Error('OPENAI_API_KEY not set')
  return completeOpenAICompatible(opts, model, maxTokens, {
    url: 'https://api.openai.com/v1/chat/completions', key, label: 'OpenAI',
  })
}

async function completeVenice(opts: CompleteOpts, model: string, maxTokens: number): Promise<string> {
  const key = process.env.VENICE_API_KEY
  if (!key) throw new Error('VENICE_API_KEY not set')
  return completeOpenAICompatible(opts, model, maxTokens, {
    url: 'https://api.venice.ai/api/v1/chat/completions', key, label: 'Venice',
  })
}

/** Google Gemini via its OpenAI-compatible endpoint. */
async function completeGemini(opts: CompleteOpts, model: string, maxTokens: number): Promise<string> {
  const key = process.env.GEMINI_API_KEY
  if (!key) throw new Error('GEMINI_API_KEY not set')
  return completeOpenAICompatible(opts, model, maxTokens, {
    url: 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions',
    key,
    label: 'Gemini',
  })
}

async function completeOpenAICompatible(
  opts: CompleteOpts,
  model: string,
  maxTokens: number,
  endpoint: { url: string; key: string; label: string },
): Promise<string> {
  const res = await fetch(endpoint.url, {
    method: 'POST',
    headers: { Authorization: `Bearer ${endpoint.key}`, 'content-type': 'application/json' },
    body: JSON.stringify({
      model, max_tokens: maxTokens,
      messages: [
        { role: 'system', content: opts.system },
        { role: 'user',   content: opts.user },
      ],
    }),
  })
  if (!res.ok) throw new Error(`${endpoint.label} ${res.status}: ${(await res.text()).slice(0, 200)}`)
  const data = (await res.json()) as { choices?: Array<{ message?: { content?: string } }> }
  return (data.choices?.[0]?.message?.content ?? '').trim()
}

export function parseJsonReply<T = unknown>(text: string): T | null {
  const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/i)?.[1] ?? text
  const start  = fenced.indexOf('{')
  const end    = fenced.lastIndexOf('}')
  if (start < 0 || end <= start) return null
  try { return JSON.parse(fenced.slice(start, end + 1)) as T }
  catch { return null }
}
