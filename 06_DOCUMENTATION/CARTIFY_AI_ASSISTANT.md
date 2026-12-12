# Cartify AI Assistant implementation report

Cartify AI Assistant is a Django shopping assistant with a floating storefront widget. It uses Gemini for conversation and validated function calls, while Cartify supplies product, price, stock, coupon, and order data. The assistant also works in a labelled database mode when Gemini is unavailable.

## Start Cartify locally

From the project root, activate your Python environment and install the dependencies. The new direct packages are `google-genai>=3.7,<4`, the official Google Gen AI SDK, and `pydantic>=2.12,<3` for tool argument validation. [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/)

```powershell
python -m pip install -r requirements.txt
cd ecommerce
python manage.py migrate
python manage.py check
python manage.py runserver
```

Open [Cartify on localhost](http://127.0.0.1:8000/) and select **Ask Cartify**. The database mode works immediately. Restart Django after adding the following to the existing, Git-ignored `.env` at the project root. Create the key in Google AI Studio and keep it limited to the server-side environment. [Gemini API key setup](https://ai.google.dev/gemini-api/docs/api-key)

```dotenv
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
CHATBOT_DAILY_AI_LIMIT=150
```

Gemini 3.5 Flash-Lite is the default. It supports multimodal input, and the model name is configurable. The daily limit is the number of assistant turns that can use Gemini across a deployment. Each eligible turn uses at most two planning calls and one final streaming call. Real account order and coupon lookups can go straight to Django. [Gemini Flash-Lite documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)

For a Render release, set these environment variables on the Cartify service and deploy the new code. The existing startup command runs migrations before Gunicorn starts. The new startup uses four threads by default so one streaming reply leaves capacity for other requests. `GUNICORN_THREADS` can override that setting.

## Completed features

| Area | Implementation |
| --- | --- |
| Shopping | Natural-language catalog search, rupee budgets, featured and personalised suggestions, image-assisted lookups, comparisons, specifications, effective prices, recorded prices, promotions, and stock. |
| Account assistance | Owner-scoped order history and tracking, delivery estimates, coupon eligibility and expiry, cart and wishlist totals, rewards balances, missions, and verified checkout and support information. |
| Confirmation | Adding items, removing cart lines, and updating quantities require explicit confirmation. Cartify rechecks cart state, stock, and price. Repeating a successful confirmation returns the existing result. |
| Widget | Floating launcher, animated panel, minimise, full-screen layout, typing status, streamed replies, suggested prompts, timestamps, copy, regenerate, ratings for replies, product image attachments, voice input, read-aloud, and the website theme. |
| History | Signed-in users can continue and delete saved conversations. Guest conversations stay separate in their browser and become inaccessible 24 hours after the last message. |
| Analytics | The Django admin’s **Cartify AI Assistant** section shows conversation and message counts, seven-day activity, common question topics, frequent search results, feedback, Gemini outcomes, tokens, estimated cost, and average duration. Add or edit the **AI assistant setting** to enable or disable the widget and endpoints. |
| Resilience | Database search, account lookups and supported FAQ answers remain available when a key is missing, the daily budget is exhausted, or Gemini returns an error. Questions about the assistant’s name, capabilities, and technology are answered directly without searching the catalog. |

## Architecture and privacy

```mermaid
flowchart LR
    W[Cartify storefront widget] -->|CSRF-protected requests| D[Django assistant views]
    D --> H[(Scoped history and usage)]
    D -->|Redacted context and tool definitions| G[Gemini Flash-Lite]
    G -->|Proposed function calls| V[Allowlist and parameter validation]
    V --> O[Django ORM and Cartify services]
    D -->|Live cards and streamed reply| W
    W -->|Explicit product confirmation| A[Cartify cart or wishlist]
```

Gemini receives a short window of recent conversation, product context when available, and the current question. Cartify strips common contact details and secrets from text. Private account lookups return their results directly to the shopper. The server uploads only downscaled, re-encoded photos to Gemini and keeps the attachment bytes out of chat history. The widget inserts model text as plain DOM text. The assistant never grants Gemini direct database access.

The database stores chat sessions, messages, feedback, usage counters, and time-limited confirmation records. Confirmation records are tied to the chat owner and browser. Per-browser or per-account limits, per-network limits, provider timeouts, short output budgets, and a deployment-wide daily budget limit API usage. Expired guest chats are cleaned in small batches when new chats start. Administrators can also run the cleanup command periodically.

```powershell
python manage.py prune_assistant_history
```

Analytics group common requests by topic and count product cards returned by searches. They omit raw prompts and customer details. Token-based cost estimates cover Gemini 3.5 Flash-Lite at standard published rates, including thinking tokens when reported. Actual billing depends on Google’s billing tier and discounts. [Gemini API pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)

## Verification

- Applied the assistant migrations to the backed-up local SQLite project. Django’s system check and migration drift check passed.
- The [100-question functional report](CARTIFY_ASSISTANT_100_QUESTION_REPORT.md) records the expected behavior, actual responses, and unsupported features for all 100 cases.
- Automated tests cover effective-price budgets, English and Hindi/Hinglish queries, comparison, price history, order and coupon isolation, guest expiry, feedback, deletion, regeneration, admin access, quota limits, validation, CSRF, stock changes, and idempotent confirmation.
- Mocked the official SDK’s function-call responses and streaming chunks to verify tool execution, product cards, fallback on timeout, token accounting, and prompt redaction.
- Exercised the widget in desktop Chrome and a 390 px mobile viewport, including the storefront’s dark theme. Product cards, cart and wishlist confirmations, compare, feedback, history, regeneration, fullscreen, and minimise worked in browser tests.
- Live authenticated Gemini requests and model-side image recognition require a Gemini API key. Cartify displays its labelled database mode whenever Gemini is unavailable.

```powershell
python manage.py test
python manage.py test shopping_assistant
python manage.py makemigrations --check --dry-run
```

To regenerate the reference report in PowerShell, set the output path and run the fixture-based suite from `ecommerce`.

```powershell
$env:CARTIFY_ASSISTANT_TEST_REPORT = Join-Path (Get-Location).Path '..\06_DOCUMENTATION\CARTIFY_ASSISTANT_100_QUESTION_REPORT.md'
python manage.py test shopping_assistant.test_reference_questions --noinput
Remove-Item Env:CARTIFY_ASSISTANT_TEST_REPORT
```

## Current limits

- The catalog has no stored customer product ratings. Cards display “Customer rating unavailable” and use verified inventory and pricing.
- Gemini can converse in English, Hindi, Hinglish, and other model-supported languages. The deterministic database fallback has additional English and Hindi/Hinglish phrases. Voice features depend on browser, microphone permissions, and installed voices.
- Catalog suggestions depend on the available inventory. For example, a request for smartphones produces an empty result when the catalog has none. Very broad searches inspect at most 180 candidates per lookup. A product type or budget narrows the search.
- Price history reflects recorded regular-price observations. Live offers and flash sales affect today’s displayed price separately. Delivery estimates appear where the existing tracking record provides one.
- Image attachments belong to the active turn. Send a new attachment to request fresh image analysis after the turn ends. The latest eligible text reply can be regenerated.

## Files

| File | Purpose |
| --- | --- |
| `.env.example` | Documents the key, model, and daily AI budget environment variables. |
| `requirements.txt` | Adds the official SDK and Pydantic. |
| `README.md`, `06_DOCUMENTATION/CARTIFY_AI_ASSISTANT.md` | Links and explains setup, architecture, verification, and limitations. |
| `start-render.sh` | Configures concurrent request handling on Render. |
| `ecommerce/core/settings.py`, `settings_render.py`, `urls.py` | Registers the app, installs widget context and routes, and sets environment and trusted-proxy defaults. |
| `ecommerce/templates/base.html` | Loads the widget across existing storefront pages. |
| `ecommerce/shopping_assistant/__init__.py`, `apps.py`, `context_processors.py` | Defines the app and exposes its enabled status to templates. |
| `ecommerce/shopping_assistant/models.py`, `migrations/__init__.py`, `migrations/0001_initial.py` | Defines and migrates the assistant database tables. |
| `ecommerce/shopping_assistant/shop.py`, `conversation.py`, `gemini.py` | Implements controlled tools, privacy handling, deterministic fallback, and Gemini requests. |
| `ecommerce/shopping_assistant/history.py`, `views.py`, `urls.py` | Provides rate limits, chat ownership, turn persistence, confirmation, and the streaming API. |
| `ecommerce/shopping_assistant/admin.py`, `templates/shopping_assistant/admin_dashboard.html` | Implements analytics and the admin enable switch. |
| `ecommerce/shopping_assistant/templates/shopping_assistant/widget.html`, `static/shopping_assistant/widget.css`, `static/shopping_assistant/widget.js` | Implements the storefront chat interface. |
| `ecommerce/shopping_assistant/management/__init__.py`, `management/commands/__init__.py`, `management/commands/prune_assistant_history.py` | Registers the guest history and rate-counter cleanup command. |
| `ecommerce/shopping_assistant/tests.py` | Exercises data, access control, confirmations, history, and model failure behavior. |
| `ecommerce/shopping_assistant/capabilities.py`, `migrations/0002_alter_chataction_kind.py` | Adds verified storefront and account tools and confirmation types for cart edits. |
| `ecommerce/shopping_assistant/test_reference_questions.py`, `test_data/reference_questions.json` | Runs the 100 supplied examples through the chat endpoint and generates a case-by-case report. |

## Viva explanation

The browser sends the shopping question to Django. Gemini can interpret the question and request a named function such as `search_products`. Django validates the arguments, queries the existing product models, and returns structured results. Gemini writes a short explanation, while Django renders product cards from the verified rows. Asking to add a product creates a pending request. Clicking Confirm calls Cartify’s existing cart or wishlist helper. This design keeps authentication, stock, pricing, and the final action inside the application even if the AI service is unavailable.
