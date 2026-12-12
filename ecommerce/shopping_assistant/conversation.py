import re
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.utils.translation import get_language
from PIL import Image, ImageOps, UnidentifiedImageError

from cart.cart import Cart
from catalog.models import Product

from .capabilities import (
    AccountArgs, ActivityArgs, GuidanceArgs, PromotionArgs, account_help, active_promotions,
    shopping_activity, storefront_guidance,
)
from .models import ChatAction
from .shop import (
    BUDGET, ORDER_REF, ActionArgs, CompareArgs, FAQArgs, OrderArgs, ProductArgs,
    RecommendationArgs, SearchArgs, compare_products, customer_order,
    get_product_details, price_history, propose_action, recommendations, search_products,
    support_answer, terms,
)


MAX_TEXT = 1200
MAX_UPLOAD = 4 * 1024 * 1024
EMAIL = re.compile(r'\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b', re.I)
PHONE = re.compile(r'(?<!\w)(?:\+91[-\s]?)?\d(?:[-\s]?\d){9,17}(?!\w)')
SECRET = re.compile(r'(?i)\b(?:password|passcode|cvv|otp|api[_ -]?key|pin)\s*(?:is|=|:|#)\s*[^\s,;]+')
PRIVATE_REF = re.compile(r'\b(?:LUCKY-[A-Z0-9]{4,}|ORD\d{4,})\b', re.I)
PROMO_CODE = re.compile(r'(?i)\b(?:coupon|discount|promo) code\s*(?:is|=|:|#)\s*[a-z0-9_-]+')
ORDER_INTENT = re.compile(r'\b(?:where is (?:my )?order|track (?:my )?order|order status|my (?:latest |last |recent )?order|mera order|order kahan)\b|मेरा ऑर्डर|ऑर्डर की स्थिति|ऑर्डर कहाँ', re.I)
COUPON_INTENT = re.compile(r'\b(?:my|any|available|have|batao)\b.{0,32}\b(?:coupons?|promo codes?)\b|\b(?:coupons?|promo codes?)\b.{0,24}\b(?:available|hai|for me)\b|कूपन|^coupons?[?.! ]*$', re.I)
HINDI = re.compile(r'[\u0900-\u097f]')
HINGLISH = re.compile(r'\b(?:mujhe|chahiye|dikhao|batao|kahan|mera|accha|andar|kya|tumhara|aapka)\b', re.I)
IDENTITY = re.compile(
    r'(?:who are you|(?:what(?: is|[’\']s) |tell me )?your name|what (?:should|can) i call you|'
    r'(?:tumhara|aapka) naam kya hai|(?:आपका|तुम्हारा) नाम क्या है)'
)
TECHNOLOGY = re.compile(
    r'(?:(?:what|which) (?:technology|technologies|tech(?: stack)?|stack) '
    r'(?:use|(?:do|does) (?:you|cartify|(?:this|the) (?:website|app|chatbot|project)) use|'
    r'(?:is|are|was|were) used(?: (?:here|in (?:cartify|(?:this|the) (?:website|app|chatbot|project))))?)|'
    r'(?:what(?: is|[’\']s) )?your (?:tech stack|technology)|'
    r'(?:what(?: is|[’\']s) |tell me about )?(?:the )?(?:cartify(?:[’\']s)?|this (?:project|website|chatbot)(?:[’\']s)?) (?:tech stack|technology)|'
    r'what (?:is|was) (?:cartify|(?:this|the) (?:site|website|app|chatbot|project)) built with|'
    r'(?:kaunsi|konsi|kaun si) technology use (?:hoti|karte) hai|कौन सी तकनीक इस्तेमाल होती है)'
)
MODEL_QUESTION = re.compile(r'(?:what|which) (?:ai |gemini )?model (?:do you use|are you using|powers (?:you|this chatbot))')
SHOPPING_CUE = re.compile(
    r'\b(?:cartify|buy|find|sell|shop|have|recommend|browse|catalog|products?|price|cost|available|stock|'
    r'discount|deal|gift|budget|within|under|specs|specifications)\b|₹', re.I,
)
GENERAL_QUESTION = re.compile(r'^(?:what (?:is|are)|which is|why (?:is|are|does)|who (?:is|are|was)|'
                              r'where is|when (?:is|was|did)|how (?:do|does|is))\b', re.I)
COMPARE_INTENT = re.compile(r'\b(?:compare|versus|vs|difference|better|more storage)\b|\bwhich of (?:these|those)\b|तुलना')
HISTORY_INTENT = re.compile(r'price history|lowest recorded|price (?:gone|decreas|drop|increas)|good time to buy|कीमत घटी')
QUANTITY_REQUEST = re.compile(r'\b(?:increase|decrease|change|update|set)\b.{0,60}\bquantity\b|\bquantity\b.{0,25}\b(?:to|of)\s*\d+')

GUIDE_INTENTS = (
    ('marketplaces', r'\b(?:compare|cheaper|price|cost|buy)\b.*\b(?:amazon|flipkart)\b|'
                     r'\b(?:external (?:seller|prices?)|other (?:retailer|seller|store)s?)\b|where can i get .+lowest price'),
    ('alerts', r'\b(?:notify|alert|remind)\b.*\bprice\b|\bprice.drop alert\b'),
    ('ratings', r'\b(?:highest|top|best)\b.*\b(?:rating|rated|reviews?)\b'),
    ('cancel', r'\bcancel\b.*\border\b'),
    ('damaged', r'\b(?:damaged|broken|defective)\b.*\b(?:product|parcel|item|delivery)\b'),
    ('refund', r'\brefund\b'),
    ('returns', r'\b(?:return policy|returns|exchange)\b|\breturn\b.*\b(?:product|item)\b|वापसी'),
    ('password', r'\b(?:reset|forgot|recover)\b.*\bpassword\b'),
    ('google_auth', r'\b(?:sign[ -]?in|log[ -]?in|login|continue)\b.*\bgoogle\b'),
    ('signup', r'\b(?:sign[ -]?up|register|create an account|make an account)\b'),
    ('phone', r'\b(?:change|update|edit)\b.*\b(?:mobile|phone) number\b'),
    ('address', r'\b(?:change|update|edit)\b.*\b(?:delivery |shipping )?address\b'),
    ('support', r'\b(?:customer (?:care|support)|contact (?:support|us))\b'),
    ('language', r'\b(?:change|set|switch|select)\b.*\blanguage\b'),
    ('dark_mode', r'\b(?:dark mode|dark theme|night mode)\b'),
    ('privacy', r'\b(?:personal (?:information|data)|privacy)\b'),
    ('login', r'\b(?:cannot|unable to|can[’\']t|trouble)\b.*\b(?:log[ -]?in|sign[ -]?in)\b'),
    ('apply_coupon', r'\b(?:how (?:do|can) i|where (?:do|can) i)\b.*\b(?:apply|enter|use)\b.*\bcoupon\b'),
    ('spin', r'\bspin\s*(?:&|and)\s*win\b'),
    ('discount', r'\b(?:get|earn|find)\b.*\b(?:additional|extra) discount\b'),
    ('checkout', r'\b(?:how (?:do|can) i (?:place|make) an order|how (?:do|can) i check out)\b'),
    ('upi', r'\bupi\b|\b(?:gpay|google pay|phonepe)\b'),
    ('payment', r'\b(?:payment methods?|cash on delivery|online payment|cod)\b'),
)


def redact(text):
    for pattern in (EMAIL, SECRET, PHONE, ORDER_REF, PRIVATE_REF, PROMO_CODE):
        text = pattern.sub('[private detail]', text)
    return text


def response_language(text):
    if HINDI.search(text):
        return 'hi'
    if HINGLISH.search(text):
        return 'hinglish'
    return (get_language() or 'en').split('-')[0]


def localized(turn, english, hindi, hinglish):
    return {'hi': hindi, 'hinglish': hinglish}.get(response_language(turn.text), english)


def assistant_faq(turn):
    """Answer known questions about the assistant without a catalog or Gemini call."""
    text = ' '.join(turn.text.casefold().strip(' ?.!,।').split())
    if IDENTITY.fullmatch(text):
        return localized(turn, 'I’m Cartify AI Assistant, your shopping helper.',
                         'मैं Cartify AI Assistant हूँ। मैं खरीदारी में आपकी मदद कर सकता हूँ।',
                         'Main Cartify AI Assistant hoon, aapka shopping helper.')
    if TECHNOLOGY.fullmatch(text):
        return localized(
            turn,
            'Cartify uses Python and Django on the server, with HTML, CSS and JavaScript in the browser. '
            'The assistant is set up to use Gemini through the Google Gen AI SDK. Cartify uses SQLite locally and '
            'PostgreSQL on Render.',
            'Cartify के सर्वर पर Python और Django हैं, और ब्राउज़र में HTML, CSS और JavaScript। '
            'असिस्टेंट Gemini से जुड़ने के लिए Google Gen AI SDK इस्तेमाल करता है। '
            'स्थानीय डेटाबेस SQLite है और Render पर PostgreSQL।',
            'Cartify server par Python aur Django, aur browser mein HTML, CSS aur JavaScript use karta hai. '
            'Assistant Gemini se Google Gen AI SDK ke through connect karta hai. '
            'Local database SQLite hai aur Render par PostgreSQL hai.',
        )
    if MODEL_QUESTION.fullmatch(text):
        model = settings.GEMINI_MODEL
        reply = f'Cartify is configured to use Google Gemini ({model}) for AI replies.'
        if not settings.GEMINI_API_KEY:
            reply += ' This instance is currently using built-in answers and database search.'
        return reply
    if text in ('hi', 'hello', 'hey', 'namaste', 'नमस्ते', 'what can you do', 'how can you help me', 'what can you help with'):
        return localized(turn, 'Hi! I can help you find products, compare prices, or check an order.',
                         'नमस्ते! मैं उत्पाद खोजने, कीमतों की तुलना करने और ऑर्डर की स्थिति देखने में मदद कर सकता हूँ।',
                         'Namaste! Main products, prices aur aapke orders mein madad kar sakta hoon.')
    if text in ('thanks', 'thank you', 'shukriya', 'धन्यवाद', 'शुक्रिया'):
        return localized(turn, 'You’re welcome!', 'आपका स्वागत है!', 'Koi baat nahi!')
    return None


def prepare_image(upload):
    if not upload:
        return None
    if upload.size > MAX_UPLOAD:
        raise ValueError('Choose a JPEG, PNG, or WebP image smaller than 4 MB.')
    try:
        with Image.open(upload) as source:
            if source.format not in ('JPEG', 'PNG', 'WEBP') or source.width * source.height > 16_000_000:
                raise ValueError('Choose a JPEG, PNG, or WebP image up to 16 megapixels.')
            photo = ImageOps.exif_transpose(source).convert('RGB')
            photo.thumbnail((1024, 1024))
            buffer = BytesIO()
            photo.save(buffer, format='JPEG', quality=80)
            return buffer.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError('This image could not be read. Choose a valid JPEG, PNG, or WebP image.') from exc


def guidance_answer(turn):
    text = turn.text.casefold()
    for topic, pattern in GUIDE_INTENTS:
        if re.search(pattern, text):
            return storefront_guidance(turn, GuidanceArgs(topic=topic))['answer']
    return None


def account_intent(text):
    text = text.casefold().strip()
    if 'coupon' in text or 'कूपन' in text:
        if re.search(r'expir', text):
            return 'coupon_expiry'
        if re.search(r'not working|failed|reject|invalid|eligib|why (?:is|does)', text):
            return 'coupon_check'
        if COUPON_INTENT.search(text):
            return 'coupons'
    if re.search(r'\bmissions?\b', text) and not re.search(r'\bmission (?:statement|control)\b', text):
        return 'missions'
    if re.search(r'\brewards? points?\b|\bpoints balance\b|रिवॉर्ड पॉइंट', text):
        return 'rewards' if re.search(r'\b(?:redeem|spend|use)\b', text) else 'points'
    if re.search(r'\b(?:add|put|save|remove|delete|clear|increase|decrease|update|change)\b', text):
        return None
    if re.search(r'\bwishlist\b', text):
        return 'wishlist_sales' if re.search(r'\b(?:on sale|discounts?)\b', text) else 'wishlist'
    if re.search(r'\b(?:how much discount am i getting|my cart discount|discounts? (?:in|on) my cart)\b', text):
        return 'cart_discount'
    if re.search(r'\b(?:my (?:total |shopping )?cart|show (?:me )?(?:the )?cart|cart total)\b|^cart[?.! ]*$', text):
        return 'cart'
    return None


def order_intent(text):
    text = text.casefold().strip()
    if re.search(r'\b(?:cancel|refund|return|place|placing)\b', text):
        return None
    if re.search(r'\border history\b|\ball my (?:past )?orders\b', text):
        return 'history'
    if re.search(r'\b(?:recent|past|previous) orders\b|\bshow (?:me )?my orders\b', text):
        return 'recent'
    if re.search(r'\b(?:my (?:assigned )?delivery agent|(?:driver|courier) for my order)\b', text):
        return 'agent'
    if re.search(r'\b(?:my order.*(?:arrive|arriving|expected|estimated)|when.*(?:order|package|parcel)|my (?:delivery estimate|estimated delivery))\b', text):
        return 'estimate'
    if re.search(r'\b(?:live order tracking|track (?:my |this )?order|tracking (?:for )?my order)\b', text):
        return 'tracking'
    if ORDER_INTENT.search(text) or ORDER_REF.search(text) or re.search(r'\bmy order\b', text):
        return 'status'
    return None


def private_answer(turn):
    if (view := order_intent(turn.text)):
        customer_order(turn, OrderArgs(view=view))
        if not turn.request.user.is_authenticated:
            turn.local_answer = localized(turn, turn.local_answer, 'ऑर्डर की स्थिति देखने के लिए साइन इन करें।',
                                           'Apne order ki status dekhne ke liye sign in karein.')
        elif turn.panel.get('kind') == 'order' and view == 'status':
            number, status = turn.panel['number'], turn.panel['status']
            turn.local_answer = localized(turn, turn.local_answer, f'आपका ऑर्डर {number} अभी {status} है।',
                                           f'Aapka order {number} abhi {status} hai.')
    elif (view := account_intent(turn.text)):
        account_help(turn, AccountArgs(view=view))
    return turn.private


def budget_from(text):
    match = BUDGET.search(text)
    if not match:
        return None
    amount = Decimal(match[1].replace(',', '')) * (1000 if match[2] else 1)
    return amount if 0 <= amount <= 99_999_999 else None


def exact_products(turn):
    text = turn.text.casefold()
    split = re.split(r'\s+(?:vs\.?|versus|with|and)\s+', text)
    if len(split) == 2:
        names = [re.sub(r'^compare\s+', '', phrase).strip(' ?.!')[:100] for phrase in split]
        return [name for name in names if len(name) >= 2]
    return []


def cart_change(turn):
    text = turn.text.casefold().strip()
    pending = turn.previous_panel if turn.previous_panel.get('kind') == 'quantity' else {}
    if pending and (number := re.fullmatch(r'(?:make it |set it to |to )?(\d+)\s*(?:units?|pieces?)?[.!]?', text)):
        product_id, quantity = pending['product'], int(number[1])
    elif QUANTITY_REQUEST.search(text):
        product_id = turn.context_id
        quantity_match = re.search(r'\b(?:to|quantity)\s+(\d+)\b', text)
        quantity = int(quantity_match[1]) if quantity_match else None
    elif re.search(r'\b(?:remove|delete|take)\b.+\b(?:from|out of)\s+(?:my |the )?cart\b', text):
        query = re.sub(r'^.*?\b(?:remove|delete|take)\b\s*|\s+(?:from|out of)\s+(?:my |the )?cart[.!? ]*$', '', text)
        query = '' if query in ('this', 'it', 'this product', 'this item') else query
        result = propose_action(turn, ProductArgs(query=query[:135]), ChatAction.Kind.REMOVE)
        return (f'Review the confirmation to remove {result["product"]["name"]} from your cart.' if result.get('product') else
                'Which product in your cart should I remove? Open its product page or tell me its name.')
    else:
        return None
    product = turn.get_product(product_id)
    if not product or str(product.pk) not in (turn.request.session.get('cart') or {}):
        return 'Which product in your cart should I update? Open its product page or tell me its name.'
    if quantity is None or not 1 <= quantity <= Cart.MAX_QTY_PER_LINE:
        turn.add_card(product)
        turn.panel = {'kind': 'quantity', 'product': product.pk}
        return f'What final quantity would you like for {product.name}? Enter a number from 1 to {Cart.MAX_QTY_PER_LINE}.'
    result = propose_action(turn, ActionArgs(product_id=product.pk, quantity=quantity), ChatAction.Kind.UPDATE)
    return (f'Review the confirmation to set {product.name} to {quantity} in your cart.' if result.get('product') else
            f'{product.name} is currently out of stock. I couldn’t propose a quantity change.')


def history_answer(turn, text):
    product_query = re.split(r'price history (?:of|for)\s+', text, maxsplit=1)
    query = product_query[1].strip(' .?!')[:135] if len(product_query) == 2 else ''
    if query in ('this product', 'this item', 'it', 'this'):
        query = ''
    result = price_history(turn, ProductArgs(query=query))
    if result.get('found') is False:
        return 'Open the related product page or give me its name to see recorded prices.'
    if not result['points']:
        return f'{result["product"]} costs ₹{result["price"]} today. No regular-price observations are recorded yet.'
    if 'lowest' in text:
        low = result['lowest']
        return f'The lowest recorded regular price for {result["product"]} was ₹{low["price"]} on {low["date"]}.'
    points = result['points']
    baseline = points[-2] if len(points) > 1 and Decimal(points[-1]['price']) == Decimal(result['regular']) else points[-1]
    initial, current = Decimal(baseline['price']), Decimal(result['regular'])
    change = 'decreased' if current < initial else 'increased' if current > initial else 'stayed the same'
    if 'good time' in text:
        purchase, low = Decimal(result['price']), Decimal(result['lowest']['price'])
        relation = 'below' if purchase < low else 'above' if purchase > low else 'equal to'
        return f'Today’s purchase price of ₹{purchase:,.2f} is {relation} the lowest recorded regular price of ₹{low:,.2f}.'
    return f'The recorded regular price has {change} since {baseline["date"]} (₹{initial:,.2f} to ₹{current:,.2f}). Today’s purchase price is ₹{result["price"]}.'


def fallback_answer(turn, image=False):
    """Provide deterministic storefront help when a model answer is unavailable."""
    if turn.private or private_answer(turn):
        return turn.local_answer
    text = turn.text.casefold().strip()
    if image and (not text or re.search(r'\b(?:image|photo|picture)\b', text)):
        return 'Image matching is currently unavailable. Describe the product or share a name so I can search the catalog.'
    if not image and re.search(r'\b(?:image|photo|picture)\b', text) and re.search(r'\b(?:uploaded|identify|similar|find)\b', text):
        return 'Attach a product photo with the paperclip to use visual search when Gemini is available. You can also describe the item for catalog search.'
    if (guide := guidance_answer(turn)) is not None:
        return guide
    if (change := cart_change(turn)) is not None:
        return change
    if re.search(r'\b(?:add|put|save)\b.+\b(cart|wishlist)\b', text):
        kind = ChatAction.Kind.WISHLIST if 'wishlist' in text else ChatAction.Kind.CART
        query = re.split(r'\s+(?:to|in|into)\s+(?:my |the )?(?:cart|wishlist)\b', text, maxsplit=1)[0]
        query = re.sub(r'^.*?\b(?:add|put|save)\b\s*', '', query).strip()
        count = re.match(r'^(\d{1,2})\s+(.+)', query)
        qty = min(int(count[1]), 10) if count and int(count[1]) > 0 else 1
        if count:
            query = count[2]
        query = '' if query in ('this', 'it', 'this product', 'this item') else query
        proposal = propose_action(turn, ActionArgs(query=query[:135], quantity=qty), kind)
        if proposal.get('product'):
            return f'Review the confirmation below to add {proposal["product"]["name"]} to your {kind}.'
        return 'Open the product you want to add or choose a product card. I’ll ask you to confirm before adding it.'
    if COMPARE_INTENT.search(text):
        names = exact_products(turn)
        if names:
            candidate_brands = set(Product.objects.filter(is_active=True).exclude(brand='').values_list('brand', flat=True))
            brands = {brand.casefold() for brand in candidate_brands}
            if all(re.sub(r'\s+(?:smartphones?|phones?|laptops?)$', '', name) in brands for name in names) and not all(
                Product.objects.filter(is_active=True, name__iexact=name).exists() for name in names
            ):
                return 'Which exact models would you like to compare? Share their names or select them on the product cards.'
        result = compare_products(turn, CompareArgs(names=names))
        return 'Here are the verified price, stock, and specification details side by side.' if not result['needs_more_products'] else 'Tell me two product names to compare, or select Compare on their cards.'
    if HISTORY_INTENT.search(text):
        return history_answer(turn, text)
    if re.search(r'\b(?:bought|purchased) together\b|\b(?:trending|most popular|best sellers?)\b', text):
        together = 'together' in text
        result = shopping_activity(turn, ActivityArgs(kind='together' if together else 'trending'))
        if result.get('needs_product'):
            return 'Which product should I check for frequently bought-together items?'
        if not result['products']:
            return 'There isn’t enough completed-order data to show a reliable shopping pattern here.'
        return 'These results are based on completed Cartify purchases in the last 30 days.'
    if re.search(r'\bflash sales?\b|\b(?:what|which|show).{0,24}\boffers\b', text):
        flash = 'flash' in text
        result = active_promotions(turn, PromotionArgs(kind='flash_sale' if flash else 'all'))
        return 'Here are the live promotions, with their ending times on the cards.' if result['products'] else 'I found no active promotions of that type on available products right now.'
    if re.search(r'\b(?:save|savings)\b', text) and (product := turn.get_product()):
        row = turn.add_card(product)
        return f'{row["name"]} costs ₹{row["price"]} on Cartify, a saving of ₹{Decimal(row["original_price"]) - Decimal(row["price"]):,.2f} against the listed reference price.'
    if re.search(r'\b(?:(?:within|under) (?:my|a) budget|help me (?:choose|decide)|affordable|budget.friendly)\b', text) and budget_from(text) is None:
        category = ' and what type of product are you looking for' if 'smartwatch' not in text else ''
        return f'What’s your budget{category}? Share any must-have features so I can narrow the options.'
    for topic, pattern in {
        'delivery': r'shipping|delivery|estimated arrival|डिलीवरी', 'returns': r'\breturns?\b|refund|exchange|वापसी',
        'payments': r'\bpayments?\b|\bcod\b|\bupi\b', 'account': r'sign in|login|forgot password',
        'support': r'customer (?:care|support)|contact (?:support|us)|^help$',
    }.items():
        if re.search(pattern, text):
            result = support_answer(turn, FAQArgs(topic=topic))
            turn.panel = {'kind': 'link', 'label': 'Open Cartify', 'url': result['url']}
            return result['answer']

    if not image and GENERAL_QUESTION.match(text) and not SHOPPING_CUE.search(text):
        return 'I can help with Cartify products, prices, and orders. If you’re shopping for something, tell me the product name or your budget.'

    query = BUDGET.sub(' ', text)
    discount = re.search(r'\b(?:more than|over|greater than|above)\s+(\d{1,3})\s*%', text)
    newest = bool(re.search(r'\b(?:latest|new)\b', text))
    clearance = bool(re.search(r'highest discounts?|biggest deals|best discount|सबसे बड़ी छूट', text))
    sort = 'discount' if clearance or discount else 'newest' if newest else 'relevance'
    similar = re.search(r'\bsimilar\b|for me|personalised|personalized|previous purchases|recently viewed|ऐसे ही', text)
    if 'previous purchases' in text and not turn.request.user.is_authenticated:
        turn.private = True
        return 'Sign in to get recommendations based on your purchases.'
    catalog_browse = bool(discount or clearance or re.search(r'\b(?:arrivals|currently in stock|products in stock|gift|birthday)\b|उपहार|तोहफा', text))
    if catalog_browse or similar:
        query = ''
    brand = ''
    brand_request = re.fullmatch(r'(?:show(?: me)?|find|list)\s+([\w-]+)\s+products?[?.! ]*', text)
    if brand_request and not (catalog_browse or similar):
        brand = ' '.join(terms(brand_request[1]))
        query = ''
    spec = re.search(r'\b(5g|black|white|blue|red|green)\b', text)
    specification = spec[1] if spec else 'gaming' if re.search(r'\bgaming laptops?\b', text) else ''
    if specification:
        query = re.sub(r'\b(?:5g|black|white|blue|red|green|colour|color|gaming)\b', ' ', query)
        if not re.search(r'\b(?:phone|smartphone|watch|headphone|laptop)s?\b', query):
            query = ''
    query = ' '.join(terms(query))[:135]
    if image and not query:
        return 'Image matching is currently unavailable. Describe the product or share a name so I can search the catalog.'
    if (turn.context_id or len(turn.previous_ids) == 1) and re.search(r'\b(this|current)\b.*\b(product|item)\b|\b(?:specs|specifications|in stock)\b', text) and not similar and not catalog_browse:
        result = get_product_details(turn, ProductArgs())
        if result.get('found') is not False:
            return f'{result["name"]} is ₹{result["price"]}. Current stock is {result["stock"]}. {result["description"]}'
    if not query and not (similar or catalog_browse or brand or specification or budget_from(text) is not None):
        return localized(turn, 'Tell me the product name, category, or your budget and I’ll check Cartify.',
                         'उत्पाद का नाम, श्रेणी या बजट बताइए। मैं Cartify की सूची देखूँगा।',
                         'Product ka naam, category ya budget bataiye aur main Cartify mein check karunga.')
    args = SearchArgs(query=query, max_price=budget_from(text), sort=sort, brand=brand, specification=specification,
                      discount_gt=min(int(discount[1]), 100) if discount else None)
    if similar:
        basis = 'purchases' if 'previous purchases' in text else 'viewed' if 'recently viewed' in text else 'any'
        result = recommendations(turn, RecommendationArgs(**args.model_dump(), basis=basis))
        if result.get('needs_context'):
            return 'I don’t have enough shopping history for that recommendation yet. Tell me a product or category you like.'
    else:
        result = search_products(turn, args)
    if not result['products']:
        return localized(turn, 'I couldn’t find a matching in-stock product in the current catalog. Try a different name or budget.',
                         'अभी इस नाम या बजट में कोई उत्पाद स्टॉक में नहीं मिला। कोई दूसरा नाम या बजट बताइए।',
                         'Abhi is naam ya budget mein koi matching product stock mein nahi mila. Doosra naam ya budget try karein.')
    if turn.truncated:
        return 'Here are matches from the catalog. Add a product type or budget to narrow the search further.'
    if 'best under' in text and re.search(r'\b(?:smart)?phones?\b', text):
        return 'These phones fit your budget. Which matters most to you: camera, gaming, or battery life?'
    if re.search(r'\b(?:laptop.*programming|programming.*laptop)\b', text):
        return 'For programming, look for an SSD, enough RAM for your tools, and a processor suited to your workload. Compare the verified specs on these product pages.'
    if re.search(r'\b(?:college|students?)\b', text) and 'laptop' in text:
        return 'For college, compare portability, battery specifications, and how much memory your coursework needs. Here are available laptops.'
    if 'camera' in text:
        return 'Compare the documented camera specs on these phones. What is your budget, and is photo or video quality more important to you?'
    if 'battery life' in text:
        return 'Compare the documented battery capacities on these product pages. Actual battery life depends on how you use the phone.'
    if 'gaming' in text and re.search(r'\b(?:smart)?phones?\b', text):
        return 'For a gaming phone, compare the chipset, memory, and display refresh rate. These matches link to the available specs.'
    if 'online classes' in text and 'headphone' in text:
        return 'For online classes, check the microphone and connection type on these headphone listings.'
    if specification:
        return f'These available Cartify entries mention {specification} in their product information.'
    return localized(turn, 'Here are current Cartify matches with verified prices and stock.',
                     'ये Cartify में उपलब्ध उत्पाद हैं। कार्ड पर मौजूदा कीमत और स्टॉक देखें।',
                     'Yeh Cartify ke current matches hain. Cards par aaj ki price aur stock dekhein.')
