# Cartify AI Assistant with Google Gemini

Cartify uses the official Google Gen AI Python SDK and Gemini 3.5 Flash-Lite. Gemini interprets each request and selects a validated tool for Cartify data or for general conversation. The old database-mode chatbot is archived in the [100-question report](CARTIFY_ASSISTANT_100_QUESTION_REPORT.md). [Gemini 3.5 Flash-Lite documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)

## Configuration and commands

Add `GEMINI_API_KEY` to the existing Git-ignored `.env`. Set `GEMINI_MODEL` to override the default `gemini-3.5-flash-lite`. Set `CHATBOT_DAILY_AI_LIMIT` to change the deployment-wide limit of 150 turns per day. On Render, configure the key in the Cartify service environment. The build installs new dependencies and applies migrations at startup.

```powershell
python -m pip install -r requirements.txt
cd ecommerce
python manage.py migrate
python manage.py check
python manage.py check_gemini
python manage.py test
python manage.py runserver
```

`google-genai` is the official SDK. Pydantic validates tool arguments. `markdown-it-py` renders Markdown with raw HTML, links, and image embedding disabled. Cartify builds product and account links from verified server data.

## Conversation and data access

- Gemini handles general knowledge, multilingual questions, spelling variations, and follow-up context. Chat history and product context are bounded and redacted before requests. JPEG, PNG, and WebP uploads are verified and re-encoded before transmission.
- Allowlisted ORM functions provide current catalog prices, stock, images, comparisons, product specs, price history, promotions, and approved review excerpts. Products without published reviews display no rating.
- Verified purchasers can submit one review per product. Reviews stay pending until approved in Django admin. Cartify replaced the placeholder ratings and reviews on product pages with the published review data.
- Order, delivery, coupon, and other account details stay in Cartify’s owner-scoped panels. Gemini receives an availability or sign-in indicator and writes the conversational reply. Cart and wishlist changes require a separate confirmation request.
- Missing credentials, quota limits, timeouts, invalid model replies, and unavailable models produce visible errors. Cartify labels replies as Gemini only when the provider generated them. Existing chats remain readable.

## Files changed

- `requirements.txt`, `.env.example`, and the root `README.md` cover dependencies and deployment configuration.
- `shopping_assistant/gemini.py`, `views.py`, `conversation.py`, `history.py`, `formatting.py`, `shop.py`, and `capabilities.py` implement provider-only conversation, privacy, verified tools, and Markdown formatting.
- `shopping_assistant/static/shopping_assistant/widget.js`, `widget.css`, and `templates/shopping_assistant/widget.html` update Markdown, status, and branding.
- `catalog/models.py`, `views.py`, `urls.py`, `admin.py`, `migrations/0006_productreview.py`, and `templates/catalog/product_detail.html` add and display moderated reviews.
- `shopping_assistant/tests.py` covers the Gemini flow and replaces the previous fallback test runner. `management/commands/check_gemini.py` verifies both the model and a real answer.

## Verified results

- Google confirmed access to `models/gemini-3.5-flash-lite`. A direct general-knowledge request returned Tokyo.
- Real Django-to-Gemini requests passed for a general question about Mars, a Hinglish follow-up about Phobos and Deimos, a misspelled budget search that returned Cartify’s ₹4,999 headphones, and a signed-in order question whose status was rendered privately from the test database.
- A live vision request interpreted a synthetic headphone illustration and returned an actual product card from Cartify. The public Render service also passed the general, Hinglish follow-up, and catalog tests.
- All 98 Django tests passed, including mocked coverage for provider failures, product image processing, Markdown safety, moderated reviews, authenticated order access, and confirmation before cart changes.
