"""The fixed sentences of a counted report. AI picks an action and code fills in the topic and the count. The only sentences AI writes itself are
a short summary and one "how" line per action; both must pass comments.prose(), and the report is complete without them.
Written as "label: topic" where grammar would otherwise change with the topic.

English is the reference. The other languages were written by AI and have not been checked by a native reader yet."""
from __future__ import annotations

KEYS = ("request question complaint praise opposition information top_need also top_praise nothing count one range unsure against moodline nomood "
        "steps short add explain pin ask fix keep compare_time compare_comments compare_likes failed rescue atleast early one_unsure").split()
_T = {
    "English": """Requests|Questions|Complaints|Praise|Against it|Remarks
Your viewers' biggest need: {t}|Also: {t}|Praised most often: {t}|No clear point came up in these comments.
{n} comments from {p} commenters|1 comment|about {a} to {n} comments, not confirmed|{n} comments, not confirmed|{x} against it
Mood could be read in {n} comments: {a} positive, {b} neutral or mixed, {c} negative.|The mood could not be read.
Show {t} step by step in a video|Try a short video just on {t}|Add {t} to your next videos|Explain {t} in your next video|Pin a comment about {t}|Ask viewers what they need on {t}|Fix {t} in your next video|Do more with {t}
Compare its watch time with your last videos.|Compare its comments with your last videos.|Compare its likes with your last videos.
It didn't work when they tried it|Help the viewers who tried it and failed|{n}+ comments from {p}+ commenters|Early sign|1 comment, not confirmed""",
    "Hindi": """माँग|सवाल|शिकायतें|तारीफ़|इसके ख़िलाफ़|बातें
दर्शकों की सबसे बड़ी ज़रूरत: {t}|यह भी: {t}|सबसे ज़्यादा तारीफ़: {t}|इन टिप्पणियों में कोई साफ़ बात नहीं मिली।
{n} टिप्पणियाँ, {p} टिप्पणीकार|1 टिप्पणी|लगभग {a} से {n} टिप्पणियाँ, पक्की नहीं|{n} टिप्पणियाँ, पक्की नहीं|{x} इसके ख़िलाफ़
{n} टिप्पणियों का मूड पढ़ा जा सका: {a} अच्छी, {b} सामान्य या मिली-जुली, {c} बुरी।|मूड पढ़ा नहीं जा सका।
वीडियो में एक-एक कदम दिखाएँ: {t}|सिर्फ़ इस पर एक छोटा वीडियो आज़माएँ: {t}|अगले वीडियो में जोड़ें: {t}|अगले वीडियो में समझाएँ: {t}|पिन की हुई टिप्पणी में जवाब दें: {t}|दर्शकों से पूछें कि उन्हें ठीक-ठीक क्या चाहिए: {t}|अगले वीडियो में इसे बदलें, फिर देखें कि शिकायत दोबारा आती है या नहीं: {t}|किसी और वीडियो में इसे फिर करें: {t}
इसके देखने के समय की तुलना पिछले वीडियो से करें।|इसकी टिप्पणियों की तुलना पिछले वीडियो से करें।|इसके लाइक की तुलना पिछले वीडियो से करें।
करके देखा, पर ठीक नहीं बना|वीडियो या पिन की हुई टिप्पणी में दिखाएँ कि अक्सर क्या ग़लत होता है और उससे कैसे बचें|{n}+ टिप्पणियाँ, {p}+ टिप्पणीकार|शुरुआती संकेत|1 टिप्पणी, पक्की नहीं""",
    "Marathi": """मागण्या|प्रश्न|तक्रारी|कौतुक|याच्या विरोधात|इतर
प्रेक्षकांची सर्वात मोठी गरज: {t}|हेही: {t}|सर्वाधिक कौतुक: {t}|या टिप्पण्यांमध्ये स्पष्ट मुद्दा आढळला नाही.
{n} टिप्पण्या, {p} टिप्पणीकार|1 टिप्पणी|सुमारे {a} ते {n} टिप्पण्या, खात्री नाही|{n} टिप्पण्या, खात्री नाही|{x} याच्या विरोधात
{n} टिप्पण्यांचा सूर कळला: {a} चांगला, {b} सामान्य किंवा संमिश्र, {c} नकारात्मक.|सूर कळू शकला नाही.
व्हिडिओमध्ये एकेक पायरी दाखवा: {t}|फक्त यावर एक छोटा व्हिडिओ करून पाहा: {t}|पुढच्या व्हिडिओंमध्ये जोडा: {t}|पुढच्या व्हिडिओत समजावून सांगा: {t}|पिन केलेल्या टिप्पणीत उत्तर द्या: {t}|प्रेक्षकांना नेमके काय हवे ते विचारा: {t}|पुढच्या व्हिडिओत हे बदला, मग तक्रार परत येते का ते पाहा: {t}|दुसऱ्या व्हिडिओत हे पुन्हा करा: {t}
याच्या पाहण्याच्या वेळेची मागील व्हिडिओंशी तुलना करा.|याच्या टिप्पण्यांची मागील व्हिडिओंशी तुलना करा.|याच्या लाइक्सची मागील व्हिडिओंशी तुलना करा.
करून पाहिले, पण जमले नाही|नेहमी काय चुकते आणि ते कसे टाळायचे हे व्हिडिओत किंवा पिन केलेल्या टिप्पणीत दाखवा|{n}+ टिप्पण्या, {p}+ टिप्पणीकार|सुरुवातीचा संकेत|1 टिप्पणी, खात्री नाही""",
    "Tamil": """கோரிக்கைகள்|கேள்விகள்|புகார்கள்|பாராட்டு|எதிராக|கருத்துகள்
பார்வையாளர்களின் முக்கியத் தேவை: {t}|மேலும்: {t}|அதிகம் பாராட்டப்பட்டது: {t}|இந்தக் கருத்துகளில் தெளிவான விஷயம் எதுவும் இல்லை.
{n} கருத்துகள், {p} பேர் எழுதியவை|1 கருத்து|சுமார் {a} முதல் {n} கருத்துகள், உறுதியில்லை|{n} கருத்துகள், உறுதியில்லை|{x} எதிராக
{n} கருத்துகளின் மனநிலை தெரிந்தது: {a} நல்லது, {b} நடுநிலை அல்லது கலப்பு, {c} எதிர்மறை.|மனநிலையை அறிய முடியவில்லை.
வீடியோவில் படிப்படியாகக் காட்டுங்கள்: {t}|இதற்கு மட்டும் ஒரு சிறிய வீடியோ முயற்சி செய்யுங்கள்: {t}|அடுத்த வீடியோக்களில் சேர்க்கவும்: {t}|அடுத்த வீடியோவில் விளக்குங்கள்: {t}|பின் செய்த கருத்தில் பதில் அளிக்கவும்: {t}|சரியாக என்ன வேண்டும் என்று கேளுங்கள்: {t}|அடுத்த வீடியோவில் இதை மாற்றி, புகார் மீண்டும் வருகிறதா என்று பாருங்கள்: {t}|மற்றொரு வீடியோவில் இதை மீண்டும் செய்யுங்கள்: {t}
இதன் பார்வை நேரத்தை முந்தைய வீடியோக்களுடன் ஒப்பிடுங்கள்.|இதன் கருத்துகளை முந்தைய வீடியோக்களுடன் ஒப்பிடுங்கள்.|இதன் லைக்குகளை முந்தைய வீடியோக்களுடன் ஒப்பிடுங்கள்.
முயற்சி செய்தும் சரியாக வரவில்லை|பொதுவாக என்ன தவறாகிறது, அதை எப்படித் தவிர்ப்பது என்பதை வீடியோவிலோ பின் செய்த கருத்திலோ காட்டுங்கள்|{n}+ கருத்துகள், {p}+ பேர் எழுதியவை|ஆரம்ப அறிகுறி|1 கருத்து, உறுதியில்லை""",
    "Telugu": """అభ్యర్థనలు|ప్రశ్నలు|ఫిర్యాదులు|ప్రశంసలు|వ్యతిరేకంగా|వ్యాఖ్యలు
వీక్షకుల ముఖ్య అవసరం: {t}|ఇంకా: {t}|ఎక్కువగా మెచ్చుకున్నది: {t}|ఈ కామెంట్లలో స్పష్టమైన విషయం ఏదీ లేదు.
{n} కామెంట్లు, {p} మంది రాసినవి|1 కామెంట్|సుమారు {a} నుండి {n} కామెంట్లు, నిర్ధారణ కాలేదు|{n} కామెంట్లు, నిర్ధారణ కాలేదు|{x} వ్యతిరేకంగా
{n} కామెంట్ల మూడ్ తెలిసింది: {a} మంచిది, {b} సాధారణం లేదా మిశ్రమం, {c} ప్రతికూలం.|మూడ్ తెలియలేదు.
వీడియోలో ఒక్కో దశ చూపించండి: {t}|దీని మీద మాత్రమే ఒక చిన్న వీడియో ప్రయత్నించండి: {t}|తర్వాతి వీడియోలలో చేర్చండి: {t}|తర్వాతి వీడియోలో వివరించండి: {t}|పిన్ చేసిన కామెంట్‌లో సమాధానం ఇవ్వండి: {t}|సరిగ్గా ఏమి కావాలో అడగండి: {t}|తర్వాతి వీడియోలో దీన్ని మార్చి, ఫిర్యాదు మళ్లీ వస్తుందో చూడండి: {t}|మరో వీడియోలో దీన్ని మళ్లీ చేయండి: {t}
దీని వీక్షణ సమయాన్ని మునుపటి వీడియోలతో పోల్చండి.|దీని కామెంట్లను మునుపటి వీడియోలతో పోల్చండి.|దీని లైక్‌లను మునుపటి వీడియోలతో పోల్చండి.
ప్రయత్నించారు, కానీ సరిగ్గా రాలేదు|సాధారణంగా ఏమి తప్పు జరుగుతుందో, దాన్ని ఎలా నివారించాలో వీడియోలో లేదా పిన్ చేసిన కామెంట్‌లో చూపించండి|{n}+ కామెంట్లు, {p}+ మంది రాసినవి|ప్రారంభ సంకేతం|1 కామెంట్, నిర్ధారణ కాలేదు""",
    "Bengali": """অনুরোধ|প্রশ্ন|অভিযোগ|প্রশংসা|এর বিপক্ষে|মন্তব্য
দর্শকদের সবচেয়ে বড় প্রয়োজন: {t}|এছাড়াও: {t}|সবচেয়ে বেশি প্রশংসা: {t}|এই মন্তব্যগুলিতে স্পষ্ট কিছু পাওয়া যায়নি।
{n}টি মন্তব্য, {p} জনের লেখা|১টি মন্তব্য|প্রায় {a} থেকে {n}টি মন্তব্য, নিশ্চিত নয়|{n}টি মন্তব্য, নিশ্চিত নয়|{x}টি এর বিপক্ষে
{n}টি মন্তব্যের মেজাজ বোঝা গেছে: {a}টি ভালো, {b}টি সাধারণ বা মিশ্র, {c}টি খারাপ।|মেজাজ বোঝা যায়নি।
ভিডিওতে ধাপে ধাপে দেখান: {t}|শুধু এটি নিয়ে একটি ছোট ভিডিও করে দেখুন: {t}|পরের ভিডিওগুলিতে যোগ করুন: {t}|পরের ভিডিওতে বুঝিয়ে বলুন: {t}|পিন করা মন্তব্যে উত্তর দিন: {t}|দর্শকদের জিজ্ঞাসা করুন ঠিক কী দরকার: {t}|পরের ভিডিওতে এটি বদলান, তারপর দেখুন অভিযোগ আবার আসে কি না: {t}|আরেকটি ভিডিওতে এটি আবার করুন: {t}
এর দেখার সময় আগের ভিডিওগুলির সঙ্গে তুলনা করুন।|এর মন্তব্য আগের ভিডিওগুলির সঙ্গে তুলনা করুন।|এর লাইক আগের ভিডিওগুলির সঙ্গে তুলনা করুন।
করে দেখেছেন, কিন্তু ঠিক হয়নি|সাধারণত কী ভুল হয় এবং কীভাবে তা এড়ানো যায়, ভিডিওতে বা পিন করা মন্তব্যে দেখান|{n}+ মন্তব্য, {p}+ জনের লেখা|প্রাথমিক ইঙ্গিত|১টি মন্তব্য, নিশ্চিত নয়""",
    "Vietnamese": """Yêu cầu|Câu hỏi|Phàn nàn|Lời khen|Phản đối|Nhận xét
Điều người xem cần nhất: {t}|Ngoài ra: {t}|Được khen nhiều nhất: {t}|Không có ý nào rõ ràng trong các bình luận này.
{n} bình luận từ {p} người bình luận|1 bình luận|khoảng {a} đến {n} bình luận, chưa xác nhận|{n} bình luận, chưa xác nhận|{x} phản đối
Đọc được thái độ của {n} bình luận: {a} tích cực, {b} trung lập hoặc lẫn lộn, {c} tiêu cực.|Không đọc được thái độ.
Hướng dẫn từng bước trong một video: {t}|Thử một video ngắn chỉ về điều này: {t}|Thêm vào các video tiếp theo: {t}|Giải thích trong video tiếp theo: {t}|Trả lời trong bình luận được ghim: {t}|Hỏi người xem chính xác họ cần gì: {t}|Thay đổi điều này trong video tiếp theo, rồi xem lời phàn nàn có lặp lại không: {t}|Làm lại điều này trong một video khác: {t}
So sánh thời gian xem với các video trước.|So sánh số bình luận với các video trước.|So sánh lượt thích với các video trước.
Đã làm thử nhưng không thành công|Cho thấy trong video hoặc bình luận được ghim điều gì thường sai và cách tránh|{n}+ bình luận từ {p}+ người bình luận|Dấu hiệu ban đầu|1 bình luận, chưa xác nhận""",
    "Spanish": """Peticiones|Preguntas|Quejas|Elogios|En contra|Observaciones
Lo que más necesitan los espectadores: {t}|También: {t}|Lo más elogiado: {t}|No hay ningún punto claro en estos comentarios.
{n} comentarios de {p} personas que comentaron|1 comentario|entre {a} y {n} comentarios aproximadamente, sin confirmar|{n} comentarios, sin confirmar|{x} en contra
Se pudo leer el tono de {n} comentarios: {a} positivos, {b} neutros o mixtos, {c} negativos.|No se pudo leer el tono.
Muéstralo paso a paso en un video: {t}|Prueba un video corto solo sobre esto: {t}|Añádelo a los próximos videos: {t}|Explícalo en el próximo video: {t}|Responde en un comentario fijado: {t}|Pregunta a tus espectadores qué necesitan exactamente: {t}|Cambia esto en el próximo video y mira si la queja vuelve: {t}|Hazlo otra vez en otro video: {t}
Compara su tiempo de visualización con tus últimos videos.|Compara sus comentarios con tus últimos videos.|Compara sus «me gusta» con tus últimos videos.
Lo intentaron y no les salió|Muestra en un video o en un comentario fijado qué suele salir mal y cómo evitarlo|{n}+ comentarios de {p}+ personas que comentaron|Primera señal|1 comentario, sin confirmar""",
}
TEXT = {lang: dict(zip(KEYS, [x.strip() for x in t.replace("\n", "|").split("|")])) for lang, t in _T.items()}

# Which actions fit which kind of point, and whether it is a video idea or something to do.
FITS = {"request": ("add", "ask"), "question": ("pin", "explain", "ask"), "complaint": ("fix", "ask"), "praise": ("keep",), "failed": ("rescue",)}
IDEAS = ("keep",)
# Formats for a content opportunity, and what kind of need each suits.
FORMATS = {"steps": "Step-by-step video", "short": "Short", "compare": "Side-by-side comparison", "answers": "Q&A video", "mistakes": "What goes wrong, and how to fix it"}
FORMATS_FOR = {"failed": ("mistakes", "steps", "compare"), "request": ("steps", "short", "compare"), "question": ("answers", "compare", "steps", "short")}
MEASURES = ("time", "comments", "likes")


def say(lang: str, key: str, **k) -> str:
    return TEXT.get(lang, TEXT["English"])[key].format(**{a: f"{b:,}" if isinstance(b, int) else b for a, b in k.items()})

# Why a video matters to people: the title, and what to do about it when AI's own line can't be used. English only for now.
WHY = {"returns": ("Viewers come back to this video", "This video has a life of its own. Link it from your newer videos, and bring it to the top of your channel before the time of year they need it."),
       "worked": ("Viewers tried it and it worked", "Their results are your best proof. Ask for photos in a pinned comment and show a few of them in your next video."),
       "occasion": ("Viewers tie it to an occasion", "Put this video forward a few weeks before the day, and make one more for the same occasion."),
       "trust": ("Viewers trust you personally", "Answer these viewers by name, and speak to them in your next opening the way they speak to you."),
       "shared": ("Viewers share it with family and friends", "Say in the video who it is for, and ask viewers whom they made it for."),
       "memory": ("It reminds viewers of home or someone dear", "Tell your own story behind this one. They already answer with theirs.")}
WHICH = "Ask viewers which video to make first"
