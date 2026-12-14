"""Train a small text classifier on labeled English, Hindi, and Hinglish examples."""

import re
import unicodedata
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline


# Numbers are stripped from the report before classification. They are used only
# by the evidence matcher, so the classifier cannot memorize demo transactions.
EXAMPLES = {
    "confirmation": (
        "customer paid but the soundbox did not speak",
        "the QR payment went through but the device was silent",
        "customer says paid and I did not hear the beep",
        "buyer showed a successful transfer but my counter did not get a notification",
        "UPI success on phone no alert at the shop",
        "payment reached us but there was no voice announcement",
        "verify customer payment my speaker is quiet",
        "paisa aa gaya kya soundbox nahi bola",
        "payment ho gaya par box chup tha",
        "customer ne scan karke pay kiya lekin awaz nahi aayi",
        "dukan pe payment ka message nahi dikha customer ke phone pe success hai",
        "buyer bol raha hai paid hai QR ka alert nahi mila",
        "ग्राहक ने पेमेंट किया पर साउंडबॉक्स नहीं बोला",
        "भुगतान सफल दिख रहा है लेकिन दुकान में आवाज नहीं आई",
        "पैसे आए क्या ग्राहक का भुगतान संदेश नहीं दिखा",
        "क्यूआर से भुगतान हो गया मगर मशीन की घंटी नहीं बजी",
        "ग्राहक के फोन पर सफल है दुकान में नोटिफिकेशन नहीं आया",
    ),
    "pending": (
        "customer was debited but the transaction is pending",
        "payer balance dropped and payment still processing",
        "UPI stuck in progress merchant did not get the money",
        "transaction failed but money was deducted from the bank",
        "money debited yet the receiver did not receive it",
        "payer app shows waiting for bank confirmation",
        "still stuck on processing after paying the shop",
        "paisa kat gaya lekin payment pending hai",
        "paise debit hue par dukandar ko mile nahi",
        "bank se balance kata payment abhi tak atka hua hai",
        "rupaye account se chale gaye transfer processing dikha raha hai",
        "bheja tha par atka hai bank confirmation nahi aayi",
        "पैसे कट गए लेकिन भुगतान लंबित है",
        "खाते से रकम कट गई पर दुकानदार को नहीं मिली",
        "भुगतान अभी प्रोसेसिंग दिखा रहा है और बैलेंस कम हो गया",
        "लेनदेन फेल दिख रहा है पैसे खाते से कट गए",
        "बैंक की पुष्टि बाकी है लेनदेन अटका हुआ है",
    ),
    "duplicate": (
        "customer paid twice after trying the same order again",
        "two successful transfers for one sale",
        "payer sent the money twice by mistake",
        "duplicate payment customer charged two times",
        "two debits for one bill after retrying",
        "both the original payment and retry succeeded",
        "the same invoice has two payment receipts",
        "grahak se do baar payment ho gayi",
        "ek order ke liye do baar paise bhej diye",
        "same bill ka double payment hua",
        "retry kiya aur dono payment success ho gaye",
        "galti se customer ne dubara paisa bhej diya",
        "एक ही बिल का भुगतान दो बार हो गया",
        "ग्राहक ने गलती से पैसे दो बार भेज दिए",
        "उसी ऑर्डर के लिए दो सफल भुगतान दिख रहे हैं",
        "दोबारा करने पर पहले वाला और नया भुगतान दोनों सफल हुए",
        "एक खरीद पर दो लेनदेन हो गए",
    ),
    "refund": (
        "customer returned the item and asks when their refund will arrive",
        "where is my refund for the cancelled order",
        "refund initiated but the money has not come back",
        "shop approved my return and I want the refund status",
        "buyer wants to check a reversal on a returned item",
        "purchase cancelled and refund has not arrived",
        "refund credit for a return is still missing",
        "order cancel hua refund kab aayega",
        "saman wapas de diya refund nahi aaya",
        "customer ne item return kiya paisa wapas chahiye",
        "refund shuru kiya tha balance mein nahi dikha",
        "return kar diya paise kab wapas milenge",
        "ऑर्डर रद्द किया रिफंड कब मिलेगा",
        "सामान वापस कर दिया पर पैसे वापस नहीं आए",
        "ग्राहक को रिफंड की स्थिति चाहिए",
        "खरीद रद्द हुई है धनवापसी अभी बाकी है",
        "रिफंड शुरू हो गया लेकिन खाते में पैसा वापस नहीं आया",
    ),
    "other": (
        "what are your store opening hours tomorrow",
        "how do I change my shop address in the app",
        "how can I apply for a business loan",
        "show inventory and customer orders",
        "use this coupon with my purchase please",
        "where is my bank settlement batch for yesterday",
        "I need a replacement device and charger",
        "dukan kal kitne baje khulegi",
        "mujhe business loan ke baare mein batao",
        "naya charger chahiye purana toot gaya",
        "shop address kaise change karu",
        "bank settlement ki report chahiye",
        "कल दुकान कब खुलेगी",
        "मुझे बैंक की निपटान रिपोर्ट चाहिए",
        "दुकान का पता कैसे बदलूं",
        "बिजनेस लोन के बारे में बताइए",
        "नया चार्जर चाहिए पुराना टूट गया",
    ),
}


def normalize(text):
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"\d+|₹", " ", text)
    return " ".join(text.split())


@lru_cache(maxsize=1)
def train():
    sentences, labels = zip(*(
        (normalize(example), intent)
        for intent, examples in EXAMPLES.items()
        for example in examples
    ))
    model = make_pipeline(
        FeatureUnion([
            ("characters", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5))),
            ("words", TfidfVectorizer(tokenizer=str.split, token_pattern=None, ngram_range=(1, 2))),
        ]),
        LogisticRegression(C=12, max_iter=500, random_state=0),
    )
    return model.fit(sentences, labels)


def classify(report):
    model = train()
    scores = sorted(zip(model.classes_, model.predict_proba([normalize(report)])[0]),
                    key=lambda pair: pair[1], reverse=True)
    best, score = scores[0]
    margin = score - scores[1][1]
    accepted = best != "other" and score >= 0.32 and margin >= 0.075
    return {"intent": str(best) if accepted else "unknown", "score": round(float(score), 2)}
