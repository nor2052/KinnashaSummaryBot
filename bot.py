import os
import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    MessageHandler,
    CommandHandler,
    ContextTypes,
    CallbackQueryHandler,
    filters,
)


def parse_api_keys(*env_names):
    """قراءة مفتاح أو عدة مفاتيح API (مفصولة بفاصلة أو سطر جديد) بنفس أسلوب التدوير."""
    keys = []
    for name in env_names:
        raw = os.getenv(name, "")
        if not raw:
            continue
        for part in raw.replace("\n", ",").split(","):
            key = part.strip()
            if key and key not in keys:
                keys.append(key)
    return keys


BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEYS = parse_api_keys("GEMINI_API_KEYS", "GEMINI_API_KEY")

GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
]

TRANSLATE_LANGUAGES = {
    "ar": "🇸🇦 العربية",
    "en": "🇬🇧 الإنجليزية",
    "fr": "🇫🇷 الفرنسية",
    "es": "🇪🇸 الإسبانية",
    "de": "🇩🇪 الألمانية",
    "tr": "🇹🇷 التركية",
    "ru": "🇷🇺 الروسية",
}

GRAMMAR_LANGUAGES = {
    "ar": "🇸🇦 العربية",
    "en-US": "🇺🇸 الإنجليزية",
    "fr": "🇫🇷 الفرنسية",
    "es": "🇪🇸 الإسبانية",
    "de": "🇩🇪 الألمانية",
}

group_channels = {}
processed_messages = set()


def query_gemini(prompt_content, max_tokens=600, temperature=0.3):
    if not GEMINI_API_KEYS:
        return None, "GEMINI_API_KEY غير مضبوط"

    errors = []
    for api_key in GEMINI_API_KEYS:
        for model in GEMINI_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                response = requests.post(
                    url,
                    params={"key": api_key},
                    headers={"Content-Type": "application/json"},
                    json={
                        "contents": [{"parts": [{"text": prompt_content}]}],
                        "generationConfig": {
                            "temperature": temperature,
                            "maxOutputTokens": max_tokens,
                        },
                    },
                    timeout=60,
                )
                if response.status_code != 200:
                    errors.append(f"Gemini/{model} ({response.status_code})")
                    continue

                data = response.json()
                candidates = data.get("candidates") or []
                parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                if text:
                    return text, None
            except Exception as e:
                errors.append(f"Gemini/{model}: {e}")

    return None, " | ".join(errors[-5:])


def query_ai(prompt_content, max_tokens=600, temperature=0.3):
    """تشغيل Gemini فقط."""
    result, err = query_gemini(prompt_content, max_tokens=max_tokens, temperature=temperature)
    if result:
        return result
    details = err or "تعذر الاتصال بـ Gemini"
    return f"❌ فشل الاتصال بـ Gemini.\n\n<b>التفاصيل:</b>\n<code>{details}</code>"


def summarize(text):
    prompt = f"""لخص النص التالي في مجموعة نقاط واضحة متماسكة، واحرص على ما يلي في تلخيصك، أولًا أن لخص النص التالي بشرط أن يكون عدد النقاط: من نقطة واحدة إلى 5 نقاط كحد أقصى. وأن يكون شكل النقاط كالتالي: - كل نقطة في سطر منفصل. - وتترك سطرًا فارغًا بين كل نقطة والتي تليها. وأن يكون أسلوب الكتابة كالتالي - استخدم جملًا قصيرة. -وتستخدم لغة عربية فصيحة. ولا تبدأ بأي كلمات مثل "إليك التلخيص" أو "حسنًا" أو "تلخيص النص يأتي في النقاط التالية:" أو ما يشابهها، فقط اكتب النقاط مباشرة. وأن يضاف المحتوى التالي للتلخيص:  -إذا ذكرت شخصًا وتعلمت تاريخ ميلاده ووفاته بيقين، فاكتبهما بين قوسين هكذا (الميلاد - الوفاة). - واشرح بإيجاز معنى المصطلح الأكثر تكرارًا في النص.
{text}
"""
    return query_ai(prompt, max_tokens=600, temperature=0.3)


def translate_with_gemini(text, target_lang="ar"):
    lang_label = TRANSLATE_LANGUAGES.get(target_lang, target_lang)
    prompt = f"""ترجم النص التالي بدقة واحترافية إلى اللغة ({lang_label} / {target_lang}).
اكتب الترجمة فقط دون أي مقدمات أو شروحات أو علامات اقتباس إضافية.

النص:
{text}
"""
    return query_ai(prompt, max_tokens=1000, temperature=0.2)


def check_grammar(text, language="ar"):
    lang_label = GRAMMAR_LANGUAGES.get(language, language)
    prompt = f"""دقق النص التالي نحوياً وإملائياً ولغوياً وفق قواعد اللغة ({lang_label} / {language}).
- إذا لم توجد أخطاء، اكتب فقط: ✅ لا توجد أخطاء نحوية أو إملائية مكتشفة في النص!
- إذا وُجدت أخطاء، اذكرها بإيجاز بصيغة HTML المدعومة في تيليجرام (<b>...</b> و <i>...</i>) مع السياق والاقتراحات (بحد أقصى 10 أخطاء).

النص:
{text}
"""
    return query_ai(prompt, max_tokens=1000, temperature=0.2)


def format_citation(text, last_citation=None):
    prompt = f"""أنت بوت متخصص في توثيق المصادر وفق التالي.
قواعدك هي:
1. لا تضيف أي معلومات غير موجودة في النص المدخل.
2. الترتيب الثابت هو: بقية اسم المؤلف، اسم المؤلف الأول، السنة، المترجم (إن وجد)، العنوان (بين __)، الطبعة، الناشر، المكان، الصفحات.
3. للكتب: استخدم القالب: بقية اسم المؤلف، اسم المؤلف الأول. (السنة). ترجمة المترجم. العنوان (ط. الرقم). المكان: الناشر. (ص. الرقم).
4. للوحات: استخدم القالب: بقية اسم الفنان، اسم الفنان الأول. (السنة). عنوان العمل.
5. إذا وردت عبارة "المصدر السابق نفسه"، أرجع إلى آخر مصدر تم توثيقه وأعد توثيقه مع تغيير رقم الصفحة فقط.
6. حافظ على اللغة المطلوبة (عربية أو إنجليزية).
7. لا تترجم العناوين أو الأسماء، بل احتفظ بها كما هي.
8. إذا كان هناك عنصر ناقص (سنة، ناشر، طبعة)، تجاوزه ولا تذكره.
9. استخدم __ حول العنوان في كل الحالات.
آخر مصدر تم توثيقه سابقاً (استخدمه إذا وردت عبارة "المصدر السابق نفسه"):
{last_citation if last_citation else "لا يوجد مصدر سابق"}
النص المطلوب توثيقه:
{text}
رد بالتوثيق المطلوب فقط دون أي مقدمات أو شروحات.
"""
    return query_ai(prompt, max_tokens=300, temperature=0.2)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    welcome_text = (
        "👋 حللت أهلًا ووطِئتَ سهلاً في بوت المُحَشِّي!\n\n"
        "اختر إحدى الخدمات التالية للبدء:\n\n"
        "1️⃣ التلخيص: كيفية ربط البوت بالقناة لتلخيص المنشورات تلقائياً.\n"
        "2️⃣ الترجمة: لترجمة النصوص عبر Gemini.\n"
        "3️⃣ التدقيق: لفحص الأخطاء النحوية والإملائية عبر Gemini.\n"
        "4️⃣ التوثيق: لترتيب المصادر والكتب وأسماء اللوحات وفق APA.\n\n"
    )
    keyboard = [
        [
            InlineKeyboardButton("التلخيص", callback_data="btn_summary_info"),
            InlineKeyboardButton("الترجمة", callback_data="btn_translate"),
        ],
        [
            InlineKeyboardButton("التدقيق", callback_data="btn_grammar"),
            InlineKeyboardButton("التوثيق", callback_data="btn_citation"),
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    if update.message:
        await update.message.reply_text(welcome_text, reply_markup=reply_markup, parse_mode="HTML")
    elif update.callback_query:
        await update.callback_query.edit_message_text(welcome_text, reply_markup=reply_markup, parse_mode="HTML")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    if data == "btn_summary_info":
        info_text = (
            "📌 طريقة عمل التلخيص التلقائي:\n\n"
            "1️⃣ أنزل البوت مشرفًا المجموعة المرتبطة بقناتك\n"
            "2️⃣ أرسل منشورًا في قناتك يزيد على 100 كلمة\n\n"
            "✅ سيكون الربط تلقائيًا\n"
            "✍️ ها أنت ذا يُلَخَّص لك ما تشاء!\n\n"
            "⚠️ لفك الارتباط:\n"
            "أخرج البوت من مجموعة قناتك"
        )
        keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(info_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")
    elif data == "btn_translate":
        context.user_data["mode"] = "waiting_for_translate_text"
        keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(
            "🌐 قسم الترجمة (Gemini):\n\n"
            "الرجاء إرسال النص الذي تريد ترجمته الآن...",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
    elif data.startswith("tr_lang_"):
        target_lang = data.replace("tr_lang_", "")
        text = context.user_data.get("pending_text")
        if not text:
            keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
            await query.edit_message_text(
                "❌ انتهت صلاحية النص، يرجى البدء من جديد.",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="HTML",
            )
            return
        await query.edit_message_text("⏳ جاري الترجمة باستخدام Gemini...")
        translated = translate_with_gemini(text, target_lang=target_lang)
        keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(
            f"🌐 نتيجة الترجمة:\n\n{translated}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
    elif data == "btn_grammar":
        context.user_data["mode"] = "waiting_for_grammar_text"
        keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(
            "🔍 قسم التدقيق النحوي:\n\n"
            "الرجاء إرسال النص الذي تريد تدقيقه نحوياً وإملائياً...",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
    elif data.startswith("gr_lang_"):
        lang = data.replace("gr_lang_", "")
        text = context.user_data.get("pending_text")
        if not text:
            keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
            await query.edit_message_text(
                "❌ انتهت صلاحية النص، يرجى البدء من جديد.",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="HTML",
            )
            return
        await query.edit_message_text("⏳ جاري التدقيق النحوي...")
        result = check_grammar(text, language=lang)
        keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(
            f"🔍 نتيجة التدقيق النحوي:\n\n{result}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
    elif data == "btn_citation":
        context.user_data["mode"] = "waiting_for_citation_text"
        keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(
            "📚 قسم توثيق المصادر:\n\n"
            "أرسل معلومات الكتاب أو اللوحة الفنية المراد توثيقها وفق المعايير الأكاديمية.\n"
            "(ملاحظة: يمكنك استخدام عبارة 'المصدر السابق نفسه' للإشارة لآخر مصدر وثقته).",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
    elif data == "main_menu":
        await start(update, context)


async def handle_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if not message:
        return
    mode = context.user_data.get("mode")
    text = message.text or message.caption
    if mode == "waiting_for_grammar_text" and text:
        context.user_data["pending_text"] = text
        context.user_data["mode"] = None
        keyboard = []
        row = []
        for code, name in GRAMMAR_LANGUAGES.items():
            row.append(InlineKeyboardButton(name, callback_data=f"gr_lang_{code}"))
            if len(row) == 2:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
        keyboard.append([InlineKeyboardButton("الرئيسية", callback_data="main_menu")])
        await message.reply_text(
            "🔍 اختر لغة التدقيق:",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
        return
    if mode == "waiting_for_translate_text" and text:
        context.user_data["pending_text"] = text
        context.user_data["mode"] = None
        keyboard = []
        row = []
        for code, name in TRANSLATE_LANGUAGES.items():
            row.append(InlineKeyboardButton(name, callback_data=f"tr_lang_{code}"))
            if len(row) == 2:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
        keyboard.append([InlineKeyboardButton("الرئيسية", callback_data="main_menu")])
        await message.reply_text(
            "🌐 اختر اللغة المراد الترجمة إليها:",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
        return
    if mode == "waiting_for_citation_text" and text:
        context.user_data["mode"] = None
        waiting_msg = await message.reply_text("⏳ جاري تنظيم التوثيق وفق القواعد...")
        last_cite = context.user_data.get("last_citation")
        formatted = format_citation(text, last_citation=last_cite)
        if "❌" not in formatted:
            context.user_data["last_citation"] = formatted
        keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
        await waiting_msg.edit_text(
            f"{formatted}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML",
        )
        return
    group_id = message.chat_id
    detected_channel_id = None
    channel_name = None
    if message.sender_chat and message.sender_chat.type == "channel":
        detected_channel_id = message.sender_chat.id
        channel_name = message.sender_chat.title
    elif message.forward_from_chat:
        detected_channel_id = message.forward_from_chat.id
        channel_name = message.forward_from_chat.title
    if detected_channel_id:
        if group_id not in group_channels:
            group_channels[group_id] = {}
        if detected_channel_id not in group_channels[group_id]:
            group_channels[group_id][detected_channel_id] = channel_name
            await message.reply_text(
                f"أما بعد:\n"
                f"فلمّا التمس منّي بعض الإخوة المقصّرين في العلم، والمنشغلين عنه، "
                f"أن ألخّص ما ورد في القناة: {channel_name}، أجبتُ مستعينًا بالله.",
                parse_mode="HTML",
            )
    if group_id in group_channels and detected_channel_id in group_channels[group_id]:
        if message.message_id not in processed_messages and text and len(text.split()) >= 100:
            processed_messages.add(message.message_id)
            summary = summarize(text)
            await message.reply_text(
                f"قَالَ المُحَشِّي الفَاضِل:\n\n{summary}",
                parse_mode="HTML",
            )


async def cmd_translate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "waiting_for_translate_text"
    keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
    await update.message.reply_text(
        "🌐 قسم الترجمة (Gemini):\n\n"
        "الرجاء إرسال النص الذي تريد ترجمته الآن...",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="HTML",
    )


async def cmd_documentation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "waiting_for_citation_text"
    keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
    await update.message.reply_text(
        "📚 قسم توثيق المصادر:\n\n"
        "أرسل معلومات الكتاب أو اللوحة الفنية المراد توثيقها وفق المعايير الأكاديمية.\n"
        "(ملاحظة: يمكنك استخدام عبارة 'المصدر السابق نفسه' للإشارة لآخر مصدر وثقته).",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="HTML",
    )


async def cmd_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    info_text = (
        "📌 طريقة عمل التلخيص التلقائي:\n\n"
        "1️⃣ أنزل البوت مشرفًا المجموعة المرتبطة بقناتك\n"
        "2️⃣ أرسل منشورًا في قناتك يزيد على 100 كلمة\n\n"
        "✅ سيكون الربط تلقائيًا\n"
        "✍️ ها أنت ذا يُلَخَّص لك ما تشاء!\n\n"
        "⚠️ لفك الارتباط:\n"
        "أخرج البوت من مجموعة قناتك"
    )
    keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
    await update.message.reply_text(info_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")


async def cmd_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "waiting_for_grammar_text"
    keyboard = [[InlineKeyboardButton("الرئيسية", callback_data="main_menu")]]
    await update.message.reply_text(
        "🔍 قسم التدقيق النحوي:\n\n"
        "الرجاء إرسال النص الذي تريد تدقيقه نحوياً وإملائياً...",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="HTML",
    )


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("translate", cmd_translate))
    app.add_handler(CommandHandler("documentation", cmd_documentation))
    app.add_handler(CommandHandler("summary", cmd_summary))
    app.add_handler(CommandHandler("check", cmd_check))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.ALL, handle_messages))
    port = int(os.environ.get("PORT", 8080))
    webhook_url = os.environ.get("WEBHOOK_URL", "https://wasmer.app").rstrip("/")
    print(f"✅ البوت يعمل بنجاح عبر Webhook على المنفذ {port}")
    app.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path=BOT_TOKEN,
        webhook_url=f"{webhook_url}/{BOT_TOKEN}",
        allowed_updates=Update.ALL_TYPES,
    )


if __name__ == "__main__":
    main()
