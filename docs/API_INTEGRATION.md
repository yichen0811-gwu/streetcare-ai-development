# StreetCare Outreach Companion API

Integration guide for web, mobile, and server-side clients.

## 1. Overview

The StreetCare Outreach Companion API provides a workflow-controlled conversational experience for volunteers documenting an outreach interaction.

The server, rather than the language model, determines:

- Which required question comes next
- Which optional questions may be skipped
- When follow-up fields become visible
- How answers are validated and stored
- When the questionnaire transitions into open conversation

Ollama and Qwen are used for open conversation after the structured workflow. Fixed workflow questions use curated conversational wording for fast local responses.

## 2. Base URLs

Local development:

```text
http://127.0.0.1:8000
```

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

OpenAPI schema:

```text
http://127.0.0.1:8000/openapi.json
```

The current development server binds to `127.0.0.1`. It is accessible only from the same computer. Do not expose it directly to the public internet.

## 3. Authentication

The local prototype does not currently require authentication.

Before production deployment, clients should authenticate with an organization-approved mechanism such as OAuth 2.0, OpenID Connect, or short-lived bearer tokens:

```http
Authorization: Bearer <access-token>
```

Never deploy the current unauthenticated API to a public address.

### Password-protected public demo

When `PUBLIC_DEMO_MODE=1`, the API requires `PUBLIC_DEMO_PASSWORD` at startup. A browser signs in through:

```http
POST /api/v1/demo/login
Content-Type: application/json

{"password":"<demo-password>"}
```

Successful login sets an HttpOnly, SameSite cookie. Clients must retain and send that cookie with later API requests. `GET /api/v1/demo/status` reports whether the current browser is authenticated. In this mode, sessions are stored only in bounded process memory, API documentation is disabled, and API requests are rate limited. This password gate is for temporary demonstrations and is not production authentication.

## 4. Content Type

All request and response bodies use JSON:

```http
Content-Type: application/json
Accept: application/json
```

Dates use `YYYY-MM-DD`. Times should use a 24-hour `HH:MM` value. Each session also stores an IANA time zone such as `America/New_York`.

## 5. Typical Integration Flow

```text
Create session
    ↓
Display response.question.prompt
    ↓
Collect an answer using response.question.type
    ↓
POST the answer with the exact response.question.id
    ↓
Repeat while response.question is not null
    ↓
When phase becomes "conversation", display the summary
    ↓
Use the messages endpoint for open conversation
```

The client must not choose the next question itself. Always render the `question` returned by the server.

## 6. Endpoints

### 6.1 Health Check

```http
GET /api/v1/health
```

Example response:

```json
{
  "status": "ok",
  "ollama_model": "qwen3:4b-instruct"
}
```

An `ollama_model` value of `disabled` means the structured questionnaire still works, but open conversation uses a limited fallback response.

### 6.2 Retrieve Questionnaire Configuration

```http
GET /api/v1/questionnaire
```

Example response:

```json
{
  "version": "2026-08-20",
  "title": "Interaction Log and Help Request",
  "intro": "Thank you for taking the time to document your outreach interaction...",
  "questions": [
    {
      "id": "volunteer_first_name",
      "section": "Volunteer information",
      "prompt": "First, what is your first name? You can share your full name if you prefer.",
      "type": "text",
      "required": true,
      "account_field": "first_name"
    }
  ]
}
```

Clients normally do not need this endpoint to run a session because every session response contains the next question. It is useful for administrative previews and client capability checks.

### 6.3 Create a Session

```http
POST /api/v1/sessions
```

Request body:

```json
{
  "timezone": "America/New_York",
  "account_info": {
    "first_name": "Alex",
    "last_name": "Rivera",
    "email": "alex@example.org",
    "phone": "+1 201 555 0123"
  }
}
```

All `account_info` fields are optional. When provided, corresponding questions are skipped because the values are prefilled from the volunteer's account.

Minimal request:

```json
{
  "timezone": "America/New_York"
}
```

Example response:

```json
{
  "session_id": "618da275-ebb0-42d5-ae8b-af370ddf0b79",
  "phase": "questionnaire",
  "intro": "Thank you for taking the time to document your outreach interaction...",
  "question": {
    "id": "volunteer_first_name",
    "section": "Volunteer information",
    "prompt": "First, what is your first name? You can share your full name if you prefer.",
    "type": "text",
    "required": true,
    "account_field": "first_name"
  },
  "progress": {
    "answered": 0,
    "total": 12
  },
  "summary": null
}
```

Save `session_id` immediately. It is required for all subsequent requests.

### 6.4 Submit the Current Answer

```http
POST /api/v1/sessions/{session_id}/answers
```

Request body:

```json
{
  "question_id": "volunteer_first_name",
  "answer": "Alex Rivera"
}
```

The `question_id` must exactly match the current `question.id`. Sending an answer for a different question returns `409 Conflict`.

Example response when a full name is supplied:

```json
{
  "session_id": "618da275-ebb0-42d5-ae8b-af370ddf0b79",
  "phase": "questionnaire",
  "question": {
    "id": "volunteer_email",
    "section": "Volunteer information",
    "prompt": "What email address should be associated with this interaction log?",
    "type": "email",
    "required": true,
    "account_field": "email"
  },
  "progress": {
    "answered": 2,
    "total": 12
  },
  "summary": null,
  "captured_answers": {
    "volunteer_first_name": "Alex",
    "volunteer_last_name": "Rivera"
  }
}
```

The server recognized both first and last name, so it skipped the separate last-name question.

#### Answer Value Types

| Question type | JSON answer value | Example |
|---|---|---|
| `text` | string | `"Alex"` |
| `email` | string | `"alex@example.org"` |
| `tel` | string | `"+1 201 555 0123"` |
| `date` | string | `"2026-08-20"` |
| `time` | string | `"14:30"` |
| `location` | string | `"Journal Square"` |
| `textarea` | string | `"One care package and socks"` |
| `single_select` | string | `"Yes"` |
| `multi_select` | string array | `["Food & Water", "Clothing"]` |

#### Skipping Optional Questions

Only questions with `required: false` should expose a Skip control. Submit an empty string:

```json
{
  "question_id": "additional_notes",
  "answer": ""
}
```

Do not send the literal string `"skip"`; it would be stored as an answer.

#### Conditional Help Request

When `follow_up_needed` is `"Yes"`, the workflow adds:

- `follow_up_types`
- `follow_up_description`
- `follow_up_urgency`

When it is `"No"` or `"Unsure"`, those fields are not requested.

#### Questionnaire Completion Response

After the final applicable answer, `question` becomes `null` and `phase` becomes `conversation`:

```json
{
  "session_id": "618da275-ebb0-42d5-ae8b-af370ddf0b79",
  "phase": "conversation",
  "question": null,
  "progress": {
    "answered": 12,
    "total": 12
  },
  "summary": "Interaction log complete.\nDate and time: ...",
  "captured_answers": {
    "follow_up_needed": "No"
  }
}
```

### 6.5 Retrieve a Session

```http
GET /api/v1/sessions/{session_id}
```

Example response:

```json
{
  "session_id": "618da275-ebb0-42d5-ae8b-af370ddf0b79",
  "phase": "questionnaire",
  "question": {
    "id": "volunteer_email",
    "section": "Volunteer information",
    "prompt": "What email address should be associated with this interaction log?",
    "type": "email",
    "required": true
  },
  "progress": {
    "answered": 2,
    "total": 12
  },
  "answers": {
    "volunteer_first_name": "Alex",
    "volunteer_last_name": "Rivera"
  },
  "messages": [
    {
      "role": "assistant",
      "content": "First, what is your first name?"
    },
    {
      "role": "user",
      "content": "Alex Rivera"
    }
  ],
  "summary": null
}
```

Use this endpoint to restore a session after a page refresh or application restart.

### 6.6 Open Conversation

This endpoint is available only after `phase` becomes `conversation`.

```http
POST /api/v1/sessions/{session_id}/messages
```

Request body:

```json
{
  "message": "I would also like to note that food support may be needed next week."
}
```

Example response:

```json
{
  "reply": "Thank you for adding that context. Is there any other non-identifying information that would help with follow-up?"
}
```

Messages must contain between 1 and 4,000 characters.

## 7. Question Object

Every `question` may contain the following fields:

```typescript
type Question = {
  id: string;
  section: string;
  prompt: string;
  type:
    | "text"
    | "email"
    | "tel"
    | "date"
    | "time"
    | "location"
    | "textarea"
    | "single_select"
    | "multi_select";
  required: boolean;
  options?: string[];
  allow_auto?: boolean;
  store_timezone?: boolean;
  account_field?: string;
};
```

For `single_select` and `multi_select`, clients must use values exactly as they appear in `options`.

## 8. Error Handling

FastAPI errors use this structure:

```json
{
  "detail": "Human-readable error message"
}
```

Common status codes:

| Status | Meaning | Client action |
|---|---|---|
| `200` | Request succeeded | Render the returned state |
| `400` | Invalid session identifier | Verify the ID format |
| `401` | Demo password required or incorrect | Show the password screen and sign in |
| `404` | Session not found | Start a new session or restore the correct ID |
| `409` | Wrong phase or question | Fetch the session and use the returned current question |
| `422` | Invalid or missing answer | Show `detail` and let the user edit the answer |
| `429` | Public demo rate limit reached | Wait for the `Retry-After` interval |
| `503` | Local AI model unavailable | Retry open conversation later; saved answers remain intact |

Do not automatically retry `400`, `404`, `409`, or `422` responses. A `503` may be retried with a short delay.

## 9. Timeouts and Session Lifetime

- Sessions do not currently expire.
- Session files remain on disk until manually removed.
- Public demo sessions exist only in memory and may be evicted or lost whenever the process restarts.
- The structured questionnaire normally responds in milliseconds because fixed questions do not call the model.
- An open-conversation model request may take several seconds on an 8 GB M1 Mac.
- The Ollama HTTP request timeout is 120 seconds.
- Ollama is configured to remain loaded for 30 minutes after use.
- The 30-minute model keep-alive is not a session expiration time.

Recommended client timeouts:

| Request | Suggested timeout |
|---|---|
| Health, questionnaire, create session, submit answer, retrieve session | 10 seconds |
| Open conversation | 130 seconds |

## 10. cURL Example

Create a session:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "timezone": "America/New_York"
  }'
```

Submit an answer:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/sessions/SESSION_ID/answers \
  -H "Content-Type: application/json" \
  -d '{
    "question_id": "volunteer_first_name",
    "answer": "Alex Rivera"
  }'
```

## 11. Browser JavaScript Example

```javascript
const API_BASE_URL = "http://127.0.0.1:8000";

async function request(path, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json"
      },
      signal: controller.signal,
      ...options
    });

    const body = await response.json();
    if (!response.ok) {
      throw new Error(body.detail || `Request failed: ${response.status}`);
    }
    return body;
  } finally {
    clearTimeout(timeout);
  }
}

const session = await request("/api/v1/sessions", {
  method: "POST",
  body: JSON.stringify({
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone
  })
});

let state = session;

async function answerCurrentQuestion(answer) {
  state = await request(`/api/v1/sessions/${state.session_id}/answers`, {
    method: "POST",
    body: JSON.stringify({
      question_id: state.question.id,
      answer
    })
  });

  if (state.phase === "conversation") {
    console.log(state.summary);
  } else {
    console.log(state.question.prompt);
  }
}
```

## 12. Python Example

```python
import httpx

BASE_URL = "http://127.0.0.1:8000"

with httpx.Client(base_url=BASE_URL, timeout=10.0) as client:
    response = client.post(
        "/api/v1/sessions",
        json={"timezone": "America/New_York"},
    )
    response.raise_for_status()
    state = response.json()

    response = client.post(
        f"/api/v1/sessions/{state['session_id']}/answers",
        json={
            "question_id": state["question"]["id"],
            "answer": "Alex Rivera",
        },
    )
    response.raise_for_status()
    state = response.json()
    print(state["question"])
```

## 13. Voice Integration

The current browser interface uses the Web Speech Recognition API. Voice recognition is a client-side feature and is not exposed as a StreetCare API endpoint.

Depending on the browser, audio may be processed by the browser vendor and should not be considered fully local. Do not use the current browser speech recognizer for sensitive production data.

A future fully local voice API should follow this design:

```http
POST /api/v1/transcriptions
Content-Type: multipart/form-data
```

```text
Browser or app records audio
    ↓
Audio is uploaded to StreetCare FastAPI
    ↓
Local faster-whisper transcribes audio
    ↓
Editable transcript is returned to the client
    ↓
Client submits the approved text as a normal answer
```

## 14. Local Data Storage

The prototype stores each session as a JSON file under the local `data/` directory. The API and Ollama model run locally.

With `PUBLIC_DEMO_MODE=1`, session files are not created. Up to `DEMO_MAX_SESSIONS` sessions are retained in process memory and older sessions are evicted.

This storage layer is for development only. It currently has no encryption, retention policy, database transactions, administrator permissions, or audit log.

## 15. Connecting from Another Device

`127.0.0.1` cannot be reached from a phone or another computer. Development testing on a trusted local network would require binding to `0.0.0.0` and connecting to the Mac's LAN IP.

Do not do this until authentication, CORS restrictions, and HTTPS are configured. Never expose the Ollama port `11434` directly. External clients should communicate only with the StreetCare API.

## 16. Production Requirements

Before connecting a production website or mobile application, add:

- HTTPS
- Authentication and authorization
- Restricted CORS origins
- PostgreSQL
- Encryption for sensitive fields
- Data retention and deletion policies
- Audit logging
- Rate limiting
- Request correlation IDs
- Secret management
- Human escalation configuration
- Monitoring and backups
- Organization privacy and compliance review

The production architecture should keep Ollama behind the API:

```text
Web or mobile client
    ↓ HTTPS + authentication
StreetCare API
    ├── PostgreSQL
    ├── Questionnaire workflow
    └── Private Ollama connection
```

Clients must never connect directly to Ollama.
