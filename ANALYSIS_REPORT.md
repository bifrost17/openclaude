# OpenClaude 변경점 분석 보고서

> **분석 대상**: `claude-code-leaked` (원본 유출 소스) vs `openclaude` (Gitlawb/openclaude)
> **분석 일자**: 2026-04-02
> **원본 유출일**: 2026-03-31 (npm 소스맵 노출 사고)

---

## 1. 개요

OpenClaude는 Anthropic의 Claude Code CLI 소스코드가 npm 패키지의 `.map` 파일을 통해 유출된 것을 기반으로,
**Anthropic Claude 모델 전용이던 아키텍처를 OpenAI 호환 API를 통해 200+ 모델에서 사용 가능하도록 수정**한 프로젝트이다.

### 핵심 변경 요약

| 영역 | 변경 유형 | 변경량 |
|------|----------|--------|
| API Shim (OpenAI) | 신규 파일 | ~865줄 |
| API Shim (Codex) | 신규 파일 | ~886줄 |
| Provider Config | 신규 파일 | ~313줄 |
| 모델/인증/프로바이더 설정 | 기존 파일 수정 | 6개 파일 |
| 빌드/스크립트 | 신규 파일 | 6개 스크립트 |
| Python 프로바이더 | 신규 파일 | 4개 파일 |
| 브랜딩/텔레메트리 | 기존 파일 수정 | 5개 이상 파일 |
| 문서 | 신규/수정 | README, PLAYBOOK 등 |

---

## 2. 아키텍처 변경

### 2.1 원본 Claude Code 아키텍처

```
User Input (CLI)
    |
    v
Commands (79+ 명령어)
    |
    v
Tools (41개 도구)
    |
    v
Services / API Client (client.ts)
    |
    v
Anthropic API (직접, Bedrock, Vertex, Foundry)
```

- **프로바이더**: `firstParty | bedrock | vertex | foundry` (4종, 모두 Anthropic 모델)
- **API 형식**: Anthropic Messages API 전용
- **인증**: Anthropic API Key 또는 OAuth

### 2.2 OpenClaude 아키텍처

```
User Input (CLI)
    |
    v
Commands (90+ 명령어)
    |
    v
Tools (48개 도구)
    |
    v
Services / API Client (client.ts)
    |
    +--[CLAUDE_CODE_USE_OPENAI=1]--> OpenAI Shim (openaiShim.ts)
    |                                     |
    |                                     +--> OpenAI / Azure / DeepSeek / Ollama / Groq / Mistral ...
    |                                     |
    |                                     +--> Codex Shim (codexShim.ts) --> ChatGPT Codex API
    |
    +--[CLAUDE_CODE_USE_GEMINI=1]--> Gemini (via OpenAI Shim)
    |
    +--[기존 경로]----------------> Anthropic API (직접, Bedrock, Vertex, Foundry)
```

- **프로바이더**: `firstParty | bedrock | vertex | foundry | openai | gemini` (6종)
- **라우팅**: 환경 변수 기반 프로바이더 선택 (Gemini > OpenAI > Bedrock > Vertex > Foundry > firstParty)
- **Shim 패턴**: Anthropic SDK 형식 <-> OpenAI/Codex API 형식 양방향 변환

---

## 3. 핵심 신규 파일 상세 분석

### 3.1 `src/services/api/openaiShim.ts` (~865줄) - 핵심 변환 레이어

Claude Code의 모든 내부 로직은 Anthropic SDK 형식으로 메시지를 주고받는다.
이 Shim은 해당 형식을 OpenAI Chat Completions API 형식으로 **양방향 변환**한다.

#### 주요 내보내기

```typescript
export function createOpenAIShimClient(options): Anthropic  // duck-typed Anthropic 클라이언트 반환
```

#### 메시지 변환 (`convertMessages`)

| Anthropic 형식 | OpenAI 형식 |
|---------------|------------|
| `system` (별도 파라미터) | `{ role: 'system', content: '...' }` |
| `{ role: 'user', content: [{ type: 'text' }] }` | `{ role: 'user', content: '...' }` |
| `{ role: 'user', content: [{ type: 'tool_result', tool_use_id }] }` | `{ role: 'tool', tool_call_id, content }` |
| `{ role: 'assistant', content: [{ type: 'tool_use', id, name, input }] }` | `{ role: 'assistant', tool_calls: [{ id, function: { name, arguments } }] }` |
| `{ type: 'image', source: { type: 'base64', data } }` | `{ type: 'image_url', image_url: { url: 'data:...' } }` |
| `{ type: 'thinking', thinking: '...' }` | `{ type: 'text', text: '<thinking>...</thinking>' }` (텍스트로 래핑) |

#### 도구 변환 (`convertTools`)

```
Anthropic Tool:                         OpenAI Tool:
{                                       {
  name: 'BashTool',                       type: 'function',
  description: '...',                     function: {
  input_schema: { ... }                     name: 'BashTool',
}                                           description: '...',
                                            parameters: { ... }  // 모든 프로퍼티 required로 강제
                                          }
                                        }
```

- `ToolSearchTool`은 OpenAI에 불필요하므로 필터링
- Gemini 호환성을 위해 `required` 배열에서 존재하지 않는 프로퍼티 제거

#### 스트리밍 변환 (`openaiStreamToAnthropic`)

OpenAI SSE 이벤트를 Anthropic 스트리밍 이벤트로 실시간 변환하는 async generator:

```
OpenAI SSE:                              Anthropic Event:
data: {"choices":[{"delta":              { type: 'content_block_start',
  {"content":"Hello"}}]}                   content_block: { type: 'text', text: '' } }
                                         { type: 'content_block_delta',
                                           delta: { type: 'text_delta', text: 'Hello' } }
```

| OpenAI finish_reason | Anthropic stop_reason |
|---------------------|----------------------|
| `tool_calls` | `tool_use` |
| `length` | `max_tokens` |
| `stop` / 기타 | `end_turn` |

#### 프로바이더별 처리

- **Azure OpenAI**: URL에 `cognitiveservices.azure.com` 포함 시 자동 감지, 배포 경로 자동 구성
- **Gemini**: `CLAUDE_CODE_USE_GEMINI=1` 시 Gemini 환경변수를 OpenAI 호환 변수로 매핑
- **로컬 모델**: API 키 없이 동작 가능 (Ollama, LM Studio 등)
- **인증**: Azure는 `api-key` 헤더, 기타는 `Authorization: Bearer` 헤더

#### 토큰 제한

- Anthropic `max_tokens` -> OpenAI `max_completion_tokens`로 매핑
- 스트리밍 시 `stream_options: { include_usage: true }` 자동 설정

---

### 3.2 `src/services/api/codexShim.ts` (~886줄) - Codex API 어댑터

OpenAI의 Codex(ChatGPT 백엔드) API를 지원하는 별도 Shim. openaiShim과 유사하지만 **Responses API 형식** 사용.

#### openaiShim vs codexShim 비교

| 항목 | openaiShim | codexShim |
|------|-----------|-----------|
| **API 엔드포인트** | `/chat/completions` | `/responses` |
| **메시지 형식** | OpenAI Chat format | ResponsesInputItem format |
| **Tool 호출** | `tool_calls` 배열 | `function_call` / `function_call_output` |
| **스키마 검증** | 기본 정규화 | **Strict 모드** 강제 (additionalProperties: false, 모든 프로퍼티 required) |
| **SSE 이벤트** | `choices[0].delta` | `response.output_item.added`, `response.output_text.delta` 등 |
| **대상 모델** | GPT-4o, DeepSeek, Ollama 등 | `codexplan` (GPT-5.4), `codexspark` (GPT-5.3) |

#### 스키마 강제 (`enforceStrictSchema`)

Codex의 structured output 요구사항에 맞게 재귀적으로 JSON Schema를 변환:
- `$schema`, `propertyNames` 필드 제거
- `additionalProperties: false` 강제
- 모든 프로퍼티를 `required`에 추가
- 빈 `properties: {}` 객체 제거

---

### 3.3 `src/services/api/providerConfig.ts` (~313줄) - 프로바이더 라우팅

```typescript
export type ProviderTransport = 'chat_completions' | 'codex_responses'

export type ResolvedProviderRequest = {
  transport: ProviderTransport
  requestedModel: string
  resolvedModel: string
  baseUrl: string
  reasoning?: { effort: ReasoningEffort }
}
```

- `codexplan` -> GPT-5.4 (high reasoning effort)
- `codexspark` -> GPT-5.3-codex-spark
- Codex URL 또는 Codex 모델 alias 감지 시 자동으로 `codex_responses` 트랜스포트 선택

---

## 4. 기존 파일 수정 사항

### 4.1 `src/services/api/client.ts` (+18줄)

**원본**: Anthropic API (직접/Bedrock/Vertex/Foundry) 클라이언트만 생성

**변경**: OpenAI Shim 라우팅 로직 추가 (Bedrock 체크 **이전**에 삽입)

```typescript
// NEW: OpenAI shim 체크 (최우선)
if (isEnvTruthy(process.env.CLAUDE_CODE_USE_OPENAI)) {
  const { createOpenAIShimClient } = await import('./openaiShim.js')
  return createOpenAIShimClient({
    defaultHeaders,
    maxRetries,
    timeout: parseInt(process.env.API_TIMEOUT_MS || String(600 * 1000), 10),
  }) as unknown as Anthropic
}
```

추가 변경:
- `importRuntimeModule` 함수 도입 (선택적 의존성 동적 임포트)
- Foundry/Vertex SDK 임포트를 `importRuntimeModule()`로 교체
- 타입 어노테이션 일부 조정

### 4.2 `src/utils/model/providers.ts`

**원본 타입**:
```typescript
export type APIProvider = 'firstParty' | 'bedrock' | 'vertex' | 'foundry'
```

**변경 타입**:
```typescript
export type APIProvider = 'firstParty' | 'bedrock' | 'vertex' | 'foundry' | 'openai' | 'gemini'
```

**프로바이더 감지 우선순위** (변경 후):
1. `CLAUDE_CODE_USE_GEMINI` -> `'gemini'`
2. `CLAUDE_CODE_USE_OPENAI` -> `'openai'`
3. `CLAUDE_CODE_USE_BEDROCK` -> `'bedrock'`
4. `CLAUDE_CODE_USE_VERTEX` -> `'vertex'`
5. `CLAUDE_CODE_USE_FOUNDRY` -> `'foundry'`
6. (기본값) -> `'firstParty'`

**신규 함수**:
```typescript
export function usesAnthropicAccountFlow(): boolean {
  return getAPIProvider() === 'firstParty'
}
```

### 4.3 `src/utils/model/configs.ts`

모든 11개 Claude 모델 설정에 `openai` 및 `gemini` 매핑 추가:

```typescript
// 예: CLAUDE_OPUS_4_6_CONFIG
{
  firstParty: 'claude-opus-4-6-20250415',
  bedrock: 'us.anthropic.claude-opus-4-6-20250415-v1:0',
  vertex: 'claude-opus-4-6@20250415',
  foundry: 'claude-opus-4-6',
  openai: 'gpt-4o',              // NEW
  gemini: 'gemini-2.5-pro-preview-03-25',  // NEW
}
```

**신규 기본값 매핑**:

```typescript
export const OPENAI_MODEL_DEFAULTS = {
  opus: 'gpt-4o',
  sonnet: 'gpt-4o-mini',
  haiku: 'gpt-4o-mini',
}

export const GEMINI_MODEL_DEFAULTS = {
  opus: 'gemini-2.5-pro-preview-03-25',
  sonnet: 'gemini-2.0-flash',
  haiku: 'gemini-2.0-flash-lite',
}
```

### 4.4 `src/utils/model/model.ts`

모든 모델 선택 함수에 OpenAI/Gemini 분기 추가:

| 함수 | 변경 내용 |
|------|----------|
| `getSmallFastModel()` | Gemini: `gemini-2.0-flash-lite`, OpenAI: `gpt-4o-mini` |
| `getDefaultOpusModel()` | Gemini: `gemini-2.5-pro`, OpenAI: `gpt-4o` |
| `getDefaultSonnetModel()` | Gemini: `gemini-2.0-flash`, OpenAI: `gpt-4o` |
| `getDefaultHaikuModel()` | Gemini: `gemini-2.0-flash-lite`, OpenAI: `gpt-4o-mini` |
| `getDefaultMainLoopModelSetting()` | 프로바이더별 기본 모델 반환 |
| `getUserSpecifiedModelSetting()` | `GEMINI_MODEL`, `OPENAI_MODEL` 환경변수 확인 |
| `renderDefaultModelSetting()` | `codexplan`, `codexspark` 표시명 추가 |
| `getPublicModelDisplayName()` | GPT-5.4, GPT-5.3 표시명 추가 |

### 4.5 `src/utils/auth.ts`

**3P 서비스 판별 함수 업데이트**:

```typescript
// 원본: Bedrock, Vertex, Foundry만 3P로 인식
// 변경: OpenAI, Gemini도 3P로 인식
export function isUsing3PServices(): boolean {
  return !!(
    isEnvTruthy(process.env.CLAUDE_CODE_USE_BEDROCK) ||
    isEnvTruthy(process.env.CLAUDE_CODE_USE_VERTEX) ||
    isEnvTruthy(process.env.CLAUDE_CODE_USE_FOUNDRY) ||
    isEnvTruthy(process.env.CLAUDE_CODE_USE_OPENAI) ||    // NEW
    isEnvTruthy(process.env.CLAUDE_CODE_USE_GEMINI)        // NEW
  )
}
```

- `isAnthropicAuthEnabled()`: OpenAI/Gemini 사용 시 Anthropic OAuth 비활성화
- API 키 미존재 에러 핸들링에 `isUsing3PServices()` 가드 추가

### 4.6 신규: `src/utils/model/openaiContextWindows.ts`

OpenAI 호환 모델별 컨텍스트 윈도우 크기 매핑:

| 모델 카테고리 | 예시 모델 | 컨텍스트 윈도우 |
|-------------|----------|---------------|
| OpenAI | gpt-5.4, gpt-4o, o3, o4-mini | 모델별 상이 |
| DeepSeek | deepseek-chat, deepseek-reasoner | 64K~128K |
| Groq | llama-3.3-70b, mixtral-8x7b | 32K~128K |
| Mistral | mistral-large, mistral-small | 32K~128K |
| Gemini | gemini-2.0-flash, gemini-2.5-pro | 128K~1M |
| Ollama 로컬 | llama3.3, qwen2.5-coder, phi4 | 8K~128K |

---

## 5. 브랜딩 변경

### 5.1 패키지명

| 항목 | 원본 | OpenClaude |
|------|------|-----------|
| npm 패키지명 | `@anthropic-ai/claude-code` | `@gitlawb/openclaude` |
| CLI 명령어 | `claude` | `openclaude` |
| 버전 | (내부 빌드) | `0.1.6` |

### 5.2 시작 화면

OpenClaude는 커스텀 시작 화면을 추가:
- "OpenClaude" ASCII 아트 로고 (sunset gradient 색상)
- 태그라인: *"Any model. Every tool. Zero limits."*
- 프로바이더/모델/엔드포인트 정보 박스 표시
- 버전: `openclaude v{version}`

### 5.3 커밋 어트리뷰션

```typescript
// 원본: 항상 Co-Authored-By 포함
// OpenClaude: 환경변수로 제어 가능
const defaultCommit = isEnvTruthy(process.env.OPENCLAUDE_DISABLE_CO_AUTHORED_BY)
  ? ''
  : `Co-Authored-By: ${modelName} <noreply@anthropic.com>`
```

PR/커밋 생성 시 어트리뷰션 텍스트도 변경:
```
// 원본
🤖 Generated with [Claude Code](https://claude.ai/claude-code)

// OpenClaude  
🤖 Generated with [OpenClaude](https://github.com/Gitlawb/openclaude)
```

### 5.4 `src/constants/product.ts`

변경 없음 - 내부적으로 "Claude Code" 참조 유지 (하위 호환성 목적으로 추정)

---

## 6. 텔레메트리 비활성화

**가장 중요한 보안/프라이버시 변경사항**

```typescript
// src/services/analytics/config.ts
export function isAnalyticsDisabled(): boolean {
  // Open Claude does not send product telemetry.
  return true  // 하드코딩 - 모든 텔레메트리 완전 차단
}
```

이 변경으로 다음이 모두 비활성화:
- **Datadog 이벤트 추적** (datadog.ts)
- **자사(Anthropic) 이벤트 로깅** (firstPartyEventLogger.ts)
- **GrowthBook 분석** (analytics sink)
- **사용량 추적** (모든 analytics pipeline)

---

## 7. 빌드 시스템 변경

### 7.1 `scripts/build.ts` (295줄, 신규)

Bun 번들러 기반 커스텀 빌드 스크립트:

**비활성화된 내부 기능 플래그** (총 25개):
```
VOICE_MODE, PROACTIVE, KAIROS, BRIDGE_MODE, DAEMON,
AGENT_TRIGGERS, MONITOR_TOOL, ABLATION_BASELINE,
DUMP_SYSTEM_PROMPT, CACHED_MICROCOMPACT, COORDINATOR_MODE,
CONTEXT_COLLAPSE, COMMIT_ATTRIBUTION, TEAMMATE_TYPE,
UDS_INBOX, BG_SESSIONS, AWAY_SUMMARY, TRANSCRIPT_CLASSIFIER,
WEB_BROWSER_TOOL, MESSAGE_ACTIONS, BUDDY, CHICAGO_MCP,
COWORKER_TYPE_TELEMETRY, ...
```

비활성화된 주요 기능 설명:

| 기능 | 설명 |
|------|------|
| KAIROS | 자율 프로액티브 어시스턴트 |
| BUDDY | 다마고치 컴패니언 시스템 (18종 캐릭터) |
| VOICE_MODE | 음성 입출력 |
| BRIDGE_MODE | IDE 통합 브릿지 |
| DAEMON | 백그라운드 데몬 프로세스 |
| ULTRAPLAN | 원격 Opus 세션 기반 심층 계획 |
| COORDINATOR_MODE | 멀티 에이전트 오케스트레이션 (Swarm) |

**스텁 처리된 네이티브 의존성**:
- audio-capture, image-processor, sharp 등
- OpenTelemetry exports

**버전 처리**:
- 내부 호환성 체크용: `MACRO.VERSION = '99.0.0'`
- 실제 표시용: `MACRO.DISPLAY_VERSION = package.json의 version`

### 7.2 프로바이더 관리 스크립트 (6개, 신규)

| 스크립트 | 기능 |
|---------|------|
| `provider-bootstrap.ts` | 대화형 프로바이더 프로필 초기화 |
| `provider-discovery.ts` | 로컬 Ollama 모델 자동 감지/벤치마크 |
| `provider-launch.ts` | 프로필 기반 프로바이더 실행 |
| `provider-recommend.ts` | 목표(latency/balanced/coding)별 최적 프로바이더 추천 |
| `system-check.ts` | 런타임 진단 (Node 버전, Bun, 빌드, 프로바이더 연결 확인) |
| `build.ts` | Bun 빌드 오케스트레이터 |

### 7.3 프로필 시스템

`.openclaude-profile.json` (gitignored) 파일로 프로바이더 설정 영구 저장:
```json
{
  "provider": "ollama",
  "model": "llama3.1:8b",
  "baseUrl": "http://localhost:11434/v1",
  "apiKey": ""
}
```

---

## 8. Python 모듈 (신규)

### 8.1 `ollama_provider.py` (154줄)

로컬 Ollama 서버와의 네이티브 통합:

| 함수 | 기능 |
|------|------|
| `check_ollama_running()` | 헬스체크 (비동기) |
| `list_ollama_models()` | 사용 가능 모델 목록 |
| `ollama_chat()` | 비스트리밍 채팅 |
| `ollama_chat_stream()` | SSE 스트리밍 채팅 |
| `anthropic_to_ollama_messages()` | Anthropic 형식 -> Ollama 형식 메시지 변환 |

### 8.2 `smart_router.py` (362줄)

지능형 멀티 프로바이더 라우팅:

```python
class SmartRouter:
    def initialize()       # 시작 시 모든 프로바이더 벤치마크
    def select_provider()  # 전략(latency/cost/balanced) 기반 최적 프로바이더 선택
    def route()            # 라우팅 결정 + 모델 매핑 반환
    def record_result()    # 실제 요청 시간 기록 (지수이동평균)
    def status()           # 프로바이더 헬스 리포트
```

- 기본 프로바이더: OpenAI, Gemini, Ollama
- 장애 복구: 비정상 프로바이더 마킹 후 60초 후 재확인
- 실시간 학습: 실제 요청 타이밍으로 프로바이더 점수 갱신

---

## 9. CI/CD (신규)

### `.github/workflows/pr-checks.yml`

```yaml
- Checkout -> Node 22 setup -> Bun 1.3.11 setup
- bun install --frozen-lockfile
- bun run smoke          # 시작 테스트
- bun run test:provider  # 프로바이더 테스트
- npm run test:provider-recommendation  # 추천 로직 테스트
```

---

## 10. 환경변수 요약

### 신규 추가된 환경변수

| 변수 | 용도 | 기본값 |
|------|------|--------|
| `CLAUDE_CODE_USE_OPENAI` | OpenAI 프로바이더 활성화 | - |
| `CLAUDE_CODE_USE_GEMINI` | Gemini 프로바이더 활성화 | - |
| `OPENAI_API_KEY` | OpenAI API 키 | - |
| `OPENAI_BASE_URL` | 커스텀 엔드포인트 | `https://api.openai.com/v1` |
| `OPENAI_MODEL` | 기본 모델 오버라이드 | `gpt-4o` |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | Gemini API 키 | - |
| `GEMINI_BASE_URL` | Gemini 엔드포인트 | - |
| `GEMINI_MODEL` | Gemini 모델 오버라이드 | `gemini-2.0-flash` |
| `CODEX_API_KEY` | Codex 인증 | - |
| `CODEX_AUTH_JSON_PATH` | Codex 인증 파일 경로 | `~/.codex/auth.json` |
| `CODEX_ACCOUNT_ID` / `CHATGPT_ACCOUNT_ID` | Codex 계정 ID | - |
| `OPENCLAUDE_DISABLE_CO_AUTHORED_BY` | 커밋 어트리뷰션 비활성화 | - |
| `API_TIMEOUT_MS` | API 타임아웃 | `600000` (10분) |

---

## 11. 동작하는 기능 / 제한사항

### 정상 동작 (48개 도구 모두 지원)

- Bash, PowerShell, File Read/Write/Edit, Glob, Grep
- WebFetch, WebSearch
- Agent, Task Create/Update/List, Team Create
- MCP (Model Context Protocol), LSP (Language Server Protocol)
- 슬래시 커맨드, 메모리 시스템
- 이미지 지원 (base64 & URL)
- 스트리밍
- 서브 에이전트

### 제한사항 (Anthropic 전용 기능)

| 기능 | 상태 | 이유 |
|------|------|------|
| Thinking Mode (확장 사고) | 미지원 | Anthropic 전용 API |
| Prompt Caching | 미지원 | Anthropic 전용 헤더 |
| Beta Features | 미지원 | Anthropic 내부 플래그 |
| BUDDY (다마고치) | 빌드에서 제거 | 기능 플래그 비활성화 |
| KAIROS (프로액티브) | 빌드에서 제거 | 기능 플래그 비활성화 |
| Voice Mode | 빌드에서 제거 | 네이티브 의존성 스텁 |
| ULTRAPLAN (원격 계획) | 빌드에서 제거 | Anthropic 인프라 의존 |
| Max Output Token | 32K 고정 | OpenAI 기본값 |

---

## 12. 지원 프로바이더 및 모델 품질

| 프로바이더 | 모델 예시 | Tool Calling | 코드 품질 | 속도 |
|-----------|----------|-------------|----------|------|
| OpenAI | GPT-4o | 우수 | 우수 | 빠름 |
| OpenAI | GPT-4o-mini | 양호 | 양호 | 매우 빠름 |
| Codex | codexplan (GPT-5.4) | 우수 | 우수 | 보통 |
| DeepSeek | deepseek-chat | 양호 | 양호 | 보통 |
| Gemini | gemini-2.0-flash | 양호 | 양호 | 빠름 |
| Ollama | llama3.1:8b | 제한적 | 보통 | 로컬 |
| Ollama | qwen2.5-coder:14b | 양호 | 양호 | 로컬 |
| Groq | llama-3.3-70b | 양호 | 양호 | 매우 빠름 |
| Mistral | mistral-large | 양호 | 양호 | 빠름 |

---

## 13. 코드 변경량 통계

### 수정된 파일 (6개)

| 파일 | 원본 줄수 | 변경 줄수 | 변경 내용 |
|------|----------|----------|----------|
| `services/api/client.ts` | 389 | 407 (+18) | OpenAI shim 라우팅 |
| `utils/model/providers.ts` | ~50 | ~80 (+30) | openai/gemini 타입 추가 |
| `utils/model/configs.ts` | ~200 | ~260 (+60) | 모델 매핑 추가 |
| `utils/model/model.ts` | ~300 | ~400 (+100) | 프로바이더별 모델 선택 |
| `utils/auth.ts` | ~1740 | ~1750 (+10) | 3P 서비스 판별 확장 |
| `services/analytics/config.ts` | ~20 | ~22 (+2) | 텔레메트리 비활성화 |

### 신규 파일 (TypeScript, 15+ 파일)

| 파일 | 줄수 | 역할 |
|------|------|------|
| `services/api/openaiShim.ts` | ~865 | OpenAI API 변환 shim |
| `services/api/codexShim.ts` | ~886 | Codex API 변환 shim |
| `services/api/providerConfig.ts` | ~313 | 프로바이더 라우팅 설정 |
| `utils/model/openaiContextWindows.ts` | ~200 | 컨텍스트 윈도우 매핑 |
| `utils/model/providers.test.ts` | ~50 | 프로바이더 테스트 |
| `components/StartupScreen.ts` | ~100 | 커스텀 시작 화면 |
| `utils/attribution.ts` (수정) | ~400 | 어트리뷰션 변경 |
| `scripts/build.ts` | ~295 | 빌드 스크립트 |
| `scripts/provider-bootstrap.ts` | ~162 | 프로바이더 초기화 |
| `scripts/provider-discovery.ts` | ~94 | Ollama 탐지 |
| `scripts/provider-launch.ts` | ~235 | 프로바이더 실행 |
| `scripts/provider-recommend.ts` | ~271 | 프로바이더 추천 |
| `scripts/system-check.ts` | ~404 | 시스템 진단 |
| `ollama_provider.py` | ~154 | Python Ollama 프로바이더 |
| `smart_router.py` | ~362 | Python 스마트 라우터 |
| `bin/openclaude` | ~32 | CLI 엔트리포인트 |

### 총 변경량 추정

- **신규 코드**: ~4,400줄 이상
- **수정 코드**: ~220줄
- **총 소스코드 대비 변경 비율**: 약 0.12% (38,520줄 중)

---

## 14. 결론

OpenClaude의 핵심 전략은 **최소 침습적 수정(Minimally Invasive Modification)**이다.

1. **Shim 패턴**: 기존 코드를 거의 건드리지 않고, API 경계에 변환 레이어를 삽입
2. **환경변수 기반 라우팅**: 기존 코드 흐름에 조건 분기 하나만 추가
3. **Duck Typing**: OpenAI shim이 Anthropic SDK 클라이언트를 흉내내어 나머지 코드는 변경 불필요
4. **기능 플래그 비활성화**: Anthropic 인프라 의존 기능은 빌드 시점에 제거

이를 통해 **전체 소스의 0.12% 수정만으로 200+ LLM 모델 지원**을 달성했으며,
48개 도구, 90+ 명령어, MCP/LSP 통합 등 Claude Code의 핵심 기능을 그대로 유지하고 있다.

---

*이 보고서는 분석 목적으로만 작성되었습니다. OpenClaude는 Anthropic의 승인 없이 유출된 소스코드를 기반으로 하며, DMCA 대상이 될 수 있습니다.*
