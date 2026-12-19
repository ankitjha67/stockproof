/* StockProof - 13-Language Indian Localization & Voice (Mic STT + Speaker TTS) Controller */
'use strict';

(() => {
  const LANG_STORAGE_KEY = 'stockproof_lang_v1';

  const LANGUAGES = [
    { code: 'en-IN', label: 'English (IN)', name: 'English (India)', rtl: false },
    { code: 'hi-IN', label: 'हिन्दी (HI)', name: 'Hindi', rtl: false },
    { code: 'bn-IN', label: 'বাংলা (BN)', name: 'Bengali', rtl: false },
    { code: 'te-IN', label: 'తెలుగు (TE)', name: 'Telugu', rtl: false },
    { code: 'mr-IN', label: 'मराठी (MR)', name: 'Marathi', rtl: false },
    { code: 'ta-IN', label: 'தமிழ் (TA)', name: 'Tamil', rtl: false },
    { code: 'gu-IN', label: 'ગુજરાતી (GU)', name: 'Gujarati', rtl: false },
    { code: 'kn-IN', label: 'ಕನ್ನಡ (KN)', name: 'Kannada', rtl: false },
    { code: 'ml-IN', label: 'മലയാളം (ML)', name: 'Malayalam', rtl: false },
    { code: 'pa-IN', label: 'ਪੰਜਾਬੀ (PA)', name: 'Punjabi', rtl: false },
    { code: 'or-IN', label: 'ଓଡ଼ିଆ (OR)', name: 'Odia', rtl: false },
    { code: 'as-IN', label: 'অসমীয়া (AS)', name: 'Assamese', rtl: false },
    { code: 'ur-IN', label: 'اردو (UR)', name: 'Urdu', rtl: true },
  ];

  const UI_STRINGS = {
    'hi-IN': {
      nav_all: 'सारांश',
      nav_claim: 'क्लेम पैक',
      nav_vault: 'सेव वॉल्ट',
      nav_ledger: 'स्टॉक लेजर',
      nav_scans: 'स्कैन व AI',
      nav_history: 'इतिहास व RAG',
      nav_privacy: 'DPDP गोपनीयता',
      nav_audit: 'ऑडिट ट्रेल',
      sec_audit: 'ऑडिट ट्रेल',
      sec_trash: 'हाल ही में हटाए गए',
      btn_mic: 'बोलें (Mic)',
      btn_ai_chat: 'AI चैट',
      btn_quick_scan: 'त्वरित स्कैन',
      btn_options: 'विकल्प',
      hero_title: 'स्टॉक रिकंसिलिएशन',
      hero_sub: 'खरीद, बिक्री और सप्लायर रिटर्न रिकॉर्ड से चुनी हुई तारीख तक प्रमाणित स्टॉक निकालें।',
      voice_head: 'बोलकर या एक टैप में सभी परिणाम पाएं (बिना टाइप किए)',
      voice_sub: 'माइक दबाकर अपनी भाषा में पूछें या नीचे दिए गए बटन दबाकर पूरा हिसाब सुनें।',
      voice_mic_cta: 'माइक से पूछें',
      voice_speak_cta: 'रिपोर्ट सुनें (Speaker)',
      voice_stop_cta: 'आवाज रोकें',
      voice_chat_cta: 'AI चैट खोलें',
      chip_stock: 'पूरा स्टॉक बैलेंस बताओ',
      chip_review: 'रिव्यू में अटके आइटम दिखाओ',
      chip_vault: 'सेव किए केस और स्कैन दिखाओ',
      chip_cover: 'दुकान बीमा कवर और गैप जांचो',
      chip_privacy: 'DPDP डेटा सुरक्षा बताओ',
      chip_history: 'सभी बिल और फोटो का इतिहास खोजो (RAG)',
      chat_title: 'StockProof बहुभाषी AI सहायक',
      chat_sub: 'बोलकर या लिखकर स्टॉक, बिल, बीमा कवर और गोपनीयता की जानकारी पाएं।',
      chat_placeholder: 'अपना सवाल लिखें या माइक दबाकर बोलें...',
      chat_send: 'AI से पूछें',
      chat_listen: 'सुनें',
      chat_listening: 'सुन रहा है... बोलिए',
      ai_report_btn: 'AI सारांश व ऑडियो',
      ai_sku_btn: 'AI गणना समझाएं',
      ai_suggest_btn: 'AI से SKU सुझाएं',
      ai_scans_btn: 'AI स्कैन सारांश',
      ai_cover_btn: 'AI कवर व स्टॉक सारांश',
      nav_menu: 'मेनू',
      nav_history_tab: 'इतिहास',
      filter_from: 'से',
      filter_to: 'तक',
      btn_clear_filters: 'फ़िल्टर हटाएं',
      btn_scan_doc: 'दस्तावेज़ स्कैन करें',
      btn_load_sample: 'नमूना केस लोड करें',
      btn_new_case: 'नया केस',
      btn_scan_camera: 'इनवॉइस स्कैन (कैमरा)',
      btn_reconcile: 'स्टॉक मिलान करें',
      btn_save_sealed: 'सीलबंद रिपोर्ट सहेजें',
      btn_export: 'निर्यात',
      sec_case_docs: 'केस दस्तावेज़',
      sec_reconciliation: 'रिकंसिलिएशन',
      sec_evidence: 'मात्रा प्रमाण',
      sec_saved_cases: 'सहेजे गए केस',
      sec_stock_ledger: 'स्टॉक लेजर',
      sec_scans_ai: 'स्कैन व AI',
      sec_history: 'इनवॉइस व फोटो इतिहास',
      sec_privacy: 'गोपनीयता व DPDP',
      sec_options: 'कार्यस्थल विकल्प व उपकरण',
    },
    'bn-IN': {
      nav_all: 'সংক্ষিপ্তসার',
      nav_claim: 'ক্লেইম প্যাক',
      nav_vault: 'সেভড ভল্ট',
      nav_ledger: 'স্টক লেজার',
      nav_scans: 'স্ক্যান ও AI',
      nav_history: 'ইতিহাস ও RAG',
      nav_privacy: 'DPDP গোপনীয়তা',
      nav_audit: 'অডিট ট্রেইল',
      sec_audit: 'অডিট ট্রেইল',
      sec_trash: 'সম্প্রতি মুছে ফেলা',
      btn_mic: 'বলুন (Mic)',
      btn_ai_chat: 'AI চ্যাট',
      btn_quick_scan: 'দ্রুত স্ক্যান',
      btn_options: 'বিকল্প',
      hero_title: 'স্টক রিকনসিলিয়েশন',
      hero_sub: 'ক্রয়, বিক্রয় ও সাপ্লায়ার রিটার্ন রেকর্ড থেকে নির্ধারিত তারিখের স্টক হিসাব করুন।',
      voice_head: 'টাইপ না করেই ভয়েস বা এক ট্যাপে সব ফলাফল পান',
      voice_sub: 'মাইক চেপে আপনার ভাষায় প্রশ্ন করুন বা নিচের চিপ ট্যাপ করে শুনুন।',
      voice_mic_cta: 'মাইকে বলুন',
      voice_speak_cta: 'রিপোর্ট শুনুন (Speaker)',
      voice_stop_cta: 'থামান',
      voice_chat_cta: 'AI চ্যাট খুলুন',
      chip_stock: 'সব স্টক ব্যালেন্স দেখাও',
      chip_review: 'রিভিউ বাকি থাকা আইটেম দেখাও',
      chip_vault: 'সেভ করা কেস ও স্ক্যান দেখাও',
      chip_cover: 'দোকানের বিমা কভার যাচাই করো',
      chip_privacy: 'DPDP ডেটা সুরক্ষা বোঝাও',
      chip_history: 'সব চালান ও ছবির ইতিহাস খুঁজুন (RAG)',
      chat_title: 'StockProof বহুভাষিক AI সহায়ক',
      chat_sub: 'ভয়েস বা টেক্সটে স্টক, ইনভয়েস এবং বিমা কভার সম্পর্কে জিজ্ঞাসা করুন।',
      chat_placeholder: 'প্রশ্ন লিখুন অথবা মাইক চেপে বলুন...',
      chat_send: 'জিজ্ঞাসা করুন',
      chat_listen: 'শুনুন',
      chat_listening: 'শুনছি... বলুন',
      ai_report_btn: 'AI সারাংশ ও অডিও',
      ai_sku_btn: 'AI হিসাব ব্যাখ্যা',
      ai_suggest_btn: 'AI SKU পরামর্শ',
      ai_scans_btn: 'AI স্ক্যান সারাংশ',
      ai_cover_btn: 'AI কভার সারাংশ',
      nav_menu: 'মেনু',
      nav_history_tab: 'ইতিহাস',
      filter_from: 'থেকে',
      filter_to: 'পর্যন্ত',
      btn_clear_filters: 'ফিল্টার মুছুন',
      btn_scan_doc: 'ডকুমেন্ট স্ক্যান করুন',
      btn_load_sample: 'নমুনা কেস লোড করুন',
      btn_new_case: 'নতুন কেস',
      btn_scan_camera: 'ইনভয়েস স্ক্যান (ক্যামেরা)',
      btn_reconcile: 'স্টক মিলান করুন',
      btn_save_sealed: 'সিলমোহর রিপোর্ট সংরক্ষণ',
      btn_export: 'এক্সপোর্ট',
      sec_case_docs: 'কেস ডকুমেন্ট',
      sec_reconciliation: 'রিকনসিলিয়েশন',
      sec_evidence: 'পরিমাণ প্রমাণ',
      sec_saved_cases: 'সংরক্ষিত কেস',
      sec_stock_ledger: 'স্টক লেজার',
      sec_scans_ai: 'স্ক্যান ও AI',
      sec_history: 'ইনভয়েস ও ফটো ইতিহাস',
      sec_privacy: 'গোপনীয়তা ও DPDP',
      sec_options: 'কর্মক্ষেত্র বিকল্প ও সরঞ্জাম',
    },
    'te-IN': {
      nav_all: 'సారాంశం',
      nav_claim: 'క్లెయిమ్ ప్యాక్',
      nav_vault: 'సేవ్ వాల్ట్',
      nav_ledger: 'స్టాక్ లెడ్జర్',
      nav_scans: 'స్కాన్లు & AI',
      nav_history: 'చరిత్ర & RAG',
      nav_privacy: 'DPDP గోప్యత',
      nav_audit: 'ఆడిట్ ట్రయల్',
      sec_audit: 'ఆడిట్ ట్రయల్',
      sec_trash: 'ఇటీవల తొలగించినవి',
      btn_mic: 'మాట్లాడండి (Mic)',
      btn_ai_chat: 'AI చాట్',
      btn_quick_scan: 'క్విక్ స్కాన్',
      btn_options: 'ఎంపికలు',
      hero_title: 'స్టాక్ రీకన్సిలియేషన్',
      hero_sub: 'కొనుగోలు, అమ్మకం మరియు రిటర్న్ రికార్డుల నుండి ఎంచుకున్న తేదీ నాటి స్టాక్ నిల్వను లెక్కించండి.',
      voice_head: 'టైప్ చేయకుండా వాయిస్ లేదా ఒక్క ట్యాప్ తో అన్ని ఫలితాలు పొందండి',
      voice_sub: 'మైక్ నొక్కి మీ భాషలో అడగండి లేదా క్రింది బటన్లను నొక్కి వినండి.',
      voice_mic_cta: 'మైక్ లో అడగండి',
      voice_speak_cta: 'రిపోర్ట్ వినండి (Speaker)',
      voice_stop_cta: 'ఆపండి',
      voice_chat_cta: 'AI చాట్ తెరవండి',
      chip_stock: 'అన్ని స్టాక్ నిల్వలు చూపించు',
      chip_review: 'రివ్యూ అవసరమైన అంశాలు చూపించు',
      chip_vault: 'సేవ్ చేసిన కేసులు మరియు స్కాన్లు',
      chip_cover: 'షాప్ బీమా కవర్ తనిఖీ చేయి',
      chip_privacy: 'DPDP డేటా గోప్యత వివరించు',
      chip_history: 'బిల్లులు మరియు ఫోటోల చరిత్ర వెతుకు (RAG)',
      chat_title: 'StockProof బహుభాషా AI సహాయకుడు',
      chat_sub: 'వాయిస్ లేదా చాట్ ద్వారా స్టాక్, బిల్లులు మరియు బీమా కవర్ వివరాలు తెలుసుకోండి.',
      chat_placeholder: 'ప్రశ్న టైప్ చేయండి లేదా మైక్ నొక్కి మాట్లాడండి...',
      chat_send: 'AI ని అడగండి',
      chat_listen: 'వినండి',
      chat_listening: 'వింటోంది... మాట్లాడండి',
      ai_report_btn: 'AI సారాంశం & ఆడియో',
      ai_sku_btn: 'AI లెక్క వివరణ',
      ai_suggest_btn: 'AI SKU సూచన',
      ai_scans_btn: 'AI స్కాన్ సారాంశం',
      ai_cover_btn: 'AI కవర్ సారాంశం',
      nav_menu: 'మెనూ',
      nav_history_tab: 'చరిత్ర',
      filter_from: 'నుండి',
      filter_to: 'వరకు',
      btn_clear_filters: 'ఫిల్టర్లు తొలగించు',
      btn_scan_doc: 'డాక్యుమెంట్ స్కాన్ చేయండి',
      btn_load_sample: 'నమూనా కేసు లోడ్ చేయండి',
      btn_new_case: 'కొత్త కేసు',
      btn_scan_camera: 'ఇన్వాయిస్ స్కాన్ (కెమెరా)',
      btn_reconcile: 'స్టాక్ సరిపోల్చండి',
      btn_save_sealed: 'సీల్డ్ రిపోర్ట్ సేవ్ చేయండి',
      btn_export: 'ఎగుమతి',
      sec_case_docs: 'కేసు డాక్యుమెంట్లు',
      sec_reconciliation: 'రీకన్సిలియేషన్',
      sec_evidence: 'పరిమాణ సాక్ష్యం',
      sec_saved_cases: 'సేవ్ చేసిన కేసులు',
      sec_stock_ledger: 'స్టాక్ లెడ్జర్',
      sec_scans_ai: 'స్కాన్లు మరియు AI',
      sec_history: 'ఇన్వాయిస్ మరియు ఫోటో చరిత్ర',
      sec_privacy: 'గోప్యత మరియు DPDP',
      sec_options: 'వర్క్‌స్పేస్ ఎంపికలు మరియు సాధనాలు',
    },
    'mr-IN': {
      nav_all: 'सारांश',
      nav_claim: 'क्लेम पॅक',
      nav_vault: 'सेव्ह व्हॉल्ट',
      nav_ledger: 'स्टॉक लेजर',
      nav_scans: 'स्कॅन व AI',
      nav_history: 'इतिहास व RAG',
      nav_privacy: 'DPDP गोपनीयता',
      nav_audit: 'ऑडिट ट्रेल',
      sec_audit: 'ऑडिट ट्रेल',
      sec_trash: 'अलीकडे हटवलेले',
      btn_mic: 'बोला (Mic)',
      btn_ai_chat: 'AI चॅट',
      btn_quick_scan: 'जलद स्कॅन',
      btn_options: 'पर्याय',
      hero_title: 'स्टॉक रिकन्सिलिएशन',
      hero_sub: 'खरेदी, विक्री आणि सप्लायर रिटर्न नोंदींवरून निवडलेल्या तारखेचा प्रमाणित साठा तपासा.',
      voice_head: 'टाईप न करता आवाजाने किंवा एका टॅपमध्ये सर्व निकाल मिळवा',
      voice_sub: 'माईक दाबून मराठीत विचारा किंवा खालील बटण दाबून संपूर्ण माहिती ऐका.',
      voice_mic_cta: 'माईकने विचारा',
      voice_speak_cta: 'रिपोर्ट ऐका (Speaker)',
      voice_stop_cta: 'आवाज थांबवा',
      voice_chat_cta: 'AI चॅट उघडा',
      chip_stock: 'सर्व स्टॉक शिल्लक सांगा',
      chip_review: 'तपासणीसाठी प्रलंबित बाबी दाखवा',
      chip_vault: 'सेव्ह केलेले केस आणि स्कॅन दाखवा',
      chip_cover: 'दुकान विमा कव्हर तपासा',
      chip_privacy: 'DPDP गोपनीयता समजावून सांगा',
      chip_history: 'सर्व बिले व फोटोंचा इतिहास शोधा (RAG)',
      chat_title: 'StockProof बहुभाषिक AI सहाय्यक',
      chat_sub: 'बोलून किंवा लिहून स्टॉक, बिले आणि विमा कव्हरची माहिती घ्या.',
      chat_placeholder: 'प्रश्न लिहा किंवा माईक दाबून बोला...',
      chat_send: 'AI ला विचारा',
      chat_listen: 'ऐका',
      chat_listening: 'ऐकत आहे... बोला',
      ai_report_btn: 'AI सारांश व ऑडिओ',
      ai_sku_btn: 'AI हिशोब समजावा',
      ai_suggest_btn: 'AI SKU सुचवा',
      ai_scans_btn: 'AI स्कॅन सारांश',
      ai_cover_btn: 'AI कव्हर सारांश',
      nav_menu: 'मेनू',
      nav_history_tab: 'इतिहास',
      filter_from: 'पासून',
      filter_to: 'पर्यंत',
      btn_clear_filters: 'फिल्टर काढा',
      btn_scan_doc: 'कागदपत्र स्कॅन करा',
      btn_load_sample: 'नमुना केस लोड करा',
      btn_new_case: 'नवीन केस',
      btn_scan_camera: 'इनव्हॉइस स्कॅन (कॅमेरा)',
      btn_reconcile: 'स्टॉक ताळमेळ',
      btn_save_sealed: 'सीलबंद अहवाल जतन करा',
      btn_export: 'निर्यात',
      sec_case_docs: 'केस कागदपत्रे',
      sec_reconciliation: 'रिकन्सिलिएशन',
      sec_evidence: 'प्रमाण संख्या',
      sec_saved_cases: 'जतन केलेले केस',
      sec_stock_ledger: 'स्टॉक लेजर',
      sec_scans_ai: 'स्कॅन आणि AI',
      sec_history: 'इनव्हॉइस आणि फोटो इतिहास',
      sec_privacy: 'गोपनीयता आणि DPDP',
      sec_options: 'कार्यक्षेत्र पर्याय आणि साधने',
    },
    'ta-IN': {
      nav_all: 'சுருக்கம்',
      nav_claim: 'கிளைம் பேக்',
      nav_vault: 'சேமித்த பெட்டகம்',
      nav_ledger: 'இருப்பு பதிவேடு',
      nav_scans: 'ஸ்கேன் & AI',
      nav_history: 'வரலாறு & RAG',
      nav_privacy: 'DPDP தனியுரிமை',
      nav_audit: 'தணிக்கை பாதை',
      sec_audit: 'தணிக்கை பாதை',
      sec_trash: 'சமீபத்தில் நீக்கியவை',
      btn_mic: 'பேசுக (Mic)',
      btn_ai_chat: 'AI அரட்டை',
      btn_quick_scan: 'உடனடி ஸ்கேன்',
      btn_options: 'விருப்பங்கள்',
      hero_title: 'இருப்பு கணக்கு சரிபார்ப்பு',
      hero_sub: 'கொள்முதல், விற்பனை மற்றும் திருப்ப ஆவணங்களிலிருந்து குறிப்பிட்ட தேதியின் இருப்பை கணக்கிடுங்கள்.',
      voice_head: 'தட்டச்சு செய்யாமல் குரல் மூலம் அனைத்து முடிவுகளையும் பெறுங்கள்',
      voice_sub: 'மைக்கை அழுத்தி தமிழில் கேளுங்கள் அல்லது கீழுள்ள பொத்தானை அழுத்தி கேளுங்கள்.',
      voice_mic_cta: 'மைக்கில் கேட்க',
      voice_speak_cta: 'அறிக்கையைக் கேள் (Speaker)',
      voice_stop_cta: 'நிறுத்து',
      voice_chat_cta: 'AI அரட்டை திற',
      chip_stock: 'அனைத்து இருப்பு விவரங்களையும் காட்டு',
      chip_review: 'சரிபார்க்க வேண்டிய இனங்களைக் காட்டு',
      chip_vault: 'சேமித்த வழக்குகள் மற்றும் ஸ்கேன்கள்',
      chip_cover: 'கடை காப்பீட்டு வரம்பை சரிபார்',
      chip_privacy: 'DPDP தரவு பாதுகாப்பை விளக்கு',
      chip_history: 'பில் மற்றும் புகைப்பட வரலாறு தேடு (RAG)',
      chat_title: 'StockProof பன்மொழி AI உதவியாளர்',
      chat_sub: 'குரல் அல்லது உரை மூலம் இருப்பு, பில்கள் மற்றும் காப்பீடு குறித்து கேளுங்கள்.',
      chat_placeholder: 'கேள்வியை உள்ளிடவும் அல்லது மைக்கில் பேசவும்...',
      chat_send: 'AI யிடம் கேள்',
      chat_listen: 'கேள்',
      chat_listening: 'கவனிக்கிறது... பேசுங்கள்',
      ai_report_btn: 'AI சுருக்கம் & ஒலி',
      ai_sku_btn: 'AI கணக்கு விளக்கம்',
      ai_suggest_btn: 'AI SKU பரிந்துரை',
      ai_scans_btn: 'AI ஸ்கேன் சுருக்கம்',
      ai_cover_btn: 'AI காப்பீடு சுருக்கம்',
      nav_menu: 'மெனு',
      nav_history_tab: 'வரலாறு',
      filter_from: 'இருந்து',
      filter_to: 'வரை',
      btn_clear_filters: 'வடிகட்டிகளை அழி',
      btn_scan_doc: 'ஆவணத்தை ஸ்கேன் செய்யுங்கள்',
      btn_load_sample: 'மாதிரி வழக்கை ஏற்றுங்கள்',
      btn_new_case: 'புதிய வழக்கு',
      btn_scan_camera: 'விலைப்பட்டியல் ஸ்கேன் (கேமரா)',
      btn_reconcile: 'சரக்கு சரிபார்க்கவும்',
      btn_save_sealed: 'முத்திரையிட்ட அறிக்கை சேமிக்கவும்',
      btn_export: 'ஏற்றுமதி',
      sec_case_docs: 'வழக்கு ஆவணங்கள்',
      sec_reconciliation: 'ரீகன்சிலியேஷன்',
      sec_evidence: 'அளவு சான்று',
      sec_saved_cases: 'சேமிக்கப்பட்ட வழக்குகள்',
      sec_stock_ledger: 'சரக்கு பேரேடு',
      sec_scans_ai: 'ஸ்கேன்கள் மற்றும் AI',
      sec_history: 'விலைப்பட்டியல் மற்றும் புகைப்பட வரலாறு',
      sec_privacy: 'தனியுரிமை மற்றும் DPDP',
      sec_options: 'பணியிட விருப்பங்கள் மற்றும் கருவிகள்',
    },
    'gu-IN': {
      nav_all: 'સારાંશ',
      nav_claim: 'ક્લેમ પેક',
      nav_vault: 'સેવ વોલ્ટ',
      nav_ledger: 'સ્ટોક લેજર',
      nav_scans: 'સ્કેન અને AI',
      nav_history: 'ઇતિહાસ અને RAG',
      nav_privacy: 'DPDP ગોપનીયતા',
      nav_audit: 'ઓડિટ ટ્રેલ',
      sec_audit: 'ઓડિટ ટ્રેલ',
      sec_trash: 'તાજેતરમાં કાઢી નાખેલ',
      btn_mic: 'બોલો (Mic)',
      btn_ai_chat: 'AI ચેટ',
      btn_quick_scan: 'ઝડપી સ્કેન',
      btn_options: 'વિકલ્પો',
      hero_title: 'સ્ટોક રિકન્સિલિએશન',
      hero_sub: 'ખરીદી, વેચાણ અને રિટર્ન રેકોર્ડ પરથી પસંદ કરેલી તારીખનો પ્રમાણિત સ્ટોક મેળવો.',
      voice_head: 'ટાઇપ કર્યા વિના અવાજથી અથવા એક ટેપમાં બધા પરિણામો મેળવો',
      voice_sub: 'માઇક દબાવી ગુજરાતીમાં પૂછો અથવા નીચેના બટન દબાવીને સાંભળો.',
      voice_mic_cta: 'માઇકથી પૂછો',
      voice_speak_cta: 'રિપોર્ટ સાંભળો (Speaker)',
      voice_stop_cta: 'અવાજ રોકો',
      voice_chat_cta: 'AI ચેટ ખોલો',
      chip_stock: 'બધા સ્ટોક બેલેન્સ બતાવો',
      chip_review: 'રિવ્યૂ બાકી હોય તેવી આઇટમ બતાવો',
      chip_vault: 'સેવ કરેલા કેસ અને સ્કેન બતાવો',
      chip_cover: 'દુકાન વીમા કવર તપાસો',
      chip_privacy: 'DPDP ડેટા સુરક્ષા સમજાવો',
      chip_history: 'બધા બિલ અને ફોટાનો ઇતિહાસ શોધો (RAG)',
      chat_title: 'StockProof બહુભાષી AI સહાયક',
      chat_sub: 'બોલીને કે લખીને સ્ટોક, બિલ અને વીમા કવરની વિગત મેળવો.',
      chat_placeholder: 'પ્રશ્ન લખો અથવા માઇક દબાવીને બોલો...',
      chat_send: 'AI ને પૂછો',
      chat_listen: 'સાંભળો',
      chat_listening: 'સાંભળી રહ્યું છે... બોલો',
      ai_report_btn: 'AI સારાંશ અને ઓડિયો',
      ai_sku_btn: 'AI ગણતરી સમજૂતી',
      ai_suggest_btn: 'AI SKU સૂચન',
      ai_scans_btn: 'AI સ્કેન સારાંશ',
      ai_cover_btn: 'AI કવર સારાંશ',
      nav_menu: 'મેનુ',
      nav_history_tab: 'ઇતિહાસ',
      filter_from: 'થી',
      filter_to: 'સુધી',
      btn_clear_filters: 'ફિલ્ટર સાફ કરો',
      btn_scan_doc: 'દસ્તાવેજ સ્કેન કરો',
      btn_load_sample: 'નમૂના કેસ લોડ કરો',
      btn_new_case: 'નવો કેસ',
      btn_scan_camera: 'ઇનવોઇસ સ્કેન (કેમેરા)',
      btn_reconcile: 'સ્ટોક મેળવણી કરો',
      btn_save_sealed: 'સીલબંધ રિપોર્ટ સાચવો',
      btn_export: 'નિકાસ',
      sec_case_docs: 'કેસ દસ્તાવેજો',
      sec_reconciliation: 'રિકન્સિલિયેશન',
      sec_evidence: 'જથ્થા પુરાવા',
      sec_saved_cases: 'સાચવેલા કેસ',
      sec_stock_ledger: 'સ્ટોક ખાતાવહી',
      sec_scans_ai: 'સ્કેન અને AI',
      sec_history: 'ઇનવોઇસ અને ફોટો ઇતિહાસ',
      sec_privacy: 'ગોપનીયતા અને DPDP',
      sec_options: 'કાર્યસ્થળ વિકલ્પો અને સાધનો',
    },
    'kn-IN': {
      nav_all: 'ಸಾರಾಂಶ',
      nav_claim: 'ಕ್ಲೇಮ್ ಪ್ಯಾಕ್',
      nav_vault: 'ಉಳಿಸಿದ ವಾಲ್ಟ್',
      nav_ledger: 'ಸ್ಟಾಕ್ ಲೆಡ್ಜರ್',
      nav_scans: 'ಸ್ಕ್ಯಾನ್ & AI',
      nav_history: 'ಇತಿಹಾಸ & RAG',
      nav_privacy: 'DPDP ಗೌಪ್ಯತೆ',
      nav_audit: 'ಆಡಿಟ್ ಟ್ರೇಲ್',
      sec_audit: 'ಆಡಿಟ್ ಟ್ರೇಲ್',
      sec_trash: 'ಇತ್ತೀಚೆಗೆ ಅಳಿಸಲಾಗಿದೆ',
      btn_mic: 'ಮಾತನಾಡಿ (Mic)',
      btn_ai_chat: 'AI ಚಾಟ್',
      btn_quick_scan: 'ತ್ವರಿತ ಸ್ಕ್ಯಾನ್',
      btn_options: 'ಆಯ್ಕೆಗಳು',
      hero_title: 'ಸ್ಟಾಕ್ ಹೊಂದಾಣಿಕೆ',
      hero_sub: 'ಖರೀದಿ, ಮಾರಾಟ ಮತ್ತು ವಾಪಸಾತಿ ದಾಖಲೆಗಳಿಂದ ಆಯ್ದ ದಿನಾಂಕದ ಸ್ಟಾಕ್ ಲೆಕ್ಕಹಾಕಿ.',
      voice_head: 'ಟೈಪ್ ಮಾಡದೆ ಧ್ವನಿ ಅಥವಾ ಒಂದೇ ಟ್ಯಾಪ್ ಮೂಲಕ ಎಲ್ಲಾ ಫಲಿತಾಂಶ ಪಡೆಯಿರಿ',
      voice_sub: 'ಮೈಕ್ ಒತ್ತಿ ಕನ್ನಡದಲ್ಲಿ ಕೇಳಿ ಅಥವಾ ಕೆಳಗಿನ ಬಟನ್ ಒತ್ತಿ ಕೇಳಿಸಿಕೊಳ್ಳಿ.',
      voice_mic_cta: 'ಮೈಕ್ ನಲ್ಲಿ ಕೇಳಿ',
      voice_speak_cta: 'ವರದಿ ಕೇಳಿ (Speaker)',
      voice_stop_cta: 'ನಿಲ್ಲಿಸಿ',
      voice_chat_cta: 'AI ಚಾಟ್ ತೆರೆಯಿರಿ',
      chip_stock: 'ಎಲ್ಲಾ ಸ್ಟಾಕ್ ಬ್ಯಾಲೆನ್ಸ್ ತೋರಿಸು',
      chip_review: 'ಪರಿಶೀಲನೆ ಬಾಕಿ ಇರುವ ಐಟಂ ತೋರಿಸು',
      chip_vault: 'ಉಳಿಸಿದ ಕೇಸ್ ಮತ್ತು ಸ್ಕ್ಯಾನ್ ತೋರಿಸು',
      chip_cover: 'ಅಂಗಡಿ ವಿಮಾ ಕವರ್ ಪರಿಶೀಲಿಸು',
      chip_privacy: 'DPDP ಡೇಟಾ ಸುರಕ್ಷತೆ ವಿವರಿಸು',
      chip_history: 'ಬಿಲ್ ಮತ್ತು ಫೋಟೋ ಇತಿಹಾಸ ಹುಡುಕಿ (RAG)',
      chat_title: 'StockProof ಬಹುಭಾಷಾ AI ಸಹಾಯಕ',
      chat_sub: 'ಧ್ವನಿ ಅಥವಾ ಪಠ್ಯದ ಮೂಲಕ ಸ್ಟಾಕ್, ಬಿಲ್ ಮತ್ತು ವಿಮೆ ಮಾಹಿತಿ ಪಡೆಯಿರಿ.',
      chat_placeholder: 'ಪ್ರಶ್ನೆ ಬರೆಯಿರಿ ಅಥವಾ ಮೈಕ್ ಒತ್ತಿ ಮಾತನಾಡಿ...',
      chat_send: 'AI ಕೇಳಿ',
      chat_listen: 'ಕೇಳಿ',
      chat_listening: 'ಆಲಿಸುತ್ತಿದೆ... ಮಾತನಾಡಿ',
      ai_report_btn: 'AI ಸಾರಾಂಶ & ಆಡಿಯೋ',
      ai_sku_btn: 'AI ಲೆಕ್ಕ ವಿವರಣೆ',
      ai_suggest_btn: 'AI SKU ಸಲಹೆ',
      ai_scans_btn: 'AI ಸ್ಕ್ಯಾನ್ ಸಾರಾಂಶ',
      ai_cover_btn: 'AI ಕವರ್ ಸಾರಾಂಶ',
      nav_menu: 'ಮೆನು',
      nav_history_tab: 'ಇತಿಹಾಸ',
      filter_from: 'ಇಂದ',
      filter_to: 'ವರೆಗೆ',
      btn_clear_filters: 'ಫಿಲ್ಟರ್ ತೆಗೆದುಹಾಕಿ',
      btn_scan_doc: 'ಡಾಕ್ಯುಮೆಂಟ್ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ',
      btn_load_sample: 'ಮಾದರಿ ಕೇಸ್ ಲೋಡ್ ಮಾಡಿ',
      btn_new_case: 'ಹೊಸ ಕೇಸ್',
      btn_scan_camera: 'ಇನ್ವಾಯ್ಸ್ ಸ್ಕ್ಯಾನ್ (ಕ್ಯಾಮೆರಾ)',
      btn_reconcile: 'ಸ್ಟಾಕ್ ಹೊಂದಾಣಿಕೆ',
      btn_save_sealed: 'ಮೊಹರು ಮಾಡಿದ ವರದಿ ಉಳಿಸಿ',
      btn_export: 'ರಫ್ತು',
      sec_case_docs: 'ಕೇಸ್ ಡಾಕ್ಯುಮೆಂಟ್‌ಗಳು',
      sec_reconciliation: 'ರಿಕನ್ಸಿಲಿಯೇಶನ್',
      sec_evidence: 'ಪ್ರಮಾಣ ಸಾಕ್ಷ್ಯ',
      sec_saved_cases: 'ಉಳಿಸಿದ ಕೇಸ್‌ಗಳು',
      sec_stock_ledger: 'ಸ್ಟಾಕ್ ಲೆಡ್ಜರ್',
      sec_scans_ai: 'ಸ್ಕ್ಯಾನ್‌ಗಳು ಮತ್ತು AI',
      sec_history: 'ಇನ್ವಾಯ್ಸ್ ಮತ್ತು ಫೋಟೋ ಇತಿಹಾಸ',
      sec_privacy: 'ಗೌಪ್ಯತೆ ಮತ್ತು DPDP',
      sec_options: 'ಕಾರ್ಯಕ್ಷೇತ್ರ ಆಯ್ಕೆಗಳು ಮತ್ತು ಪರಿಕರಗಳು',
    },
    'ml-IN': {
      nav_all: 'സംഗ്രഹം',
      nav_claim: 'ക്ലെയിം പാക്ക്',
      nav_vault: 'സേവ് വോൾട്ട്',
      nav_ledger: 'സ്റ്റോക്ക് ലെഡ്ജർ',
      nav_scans: 'സ്കാൻ & AI',
      nav_history: 'ചരിത്രം & RAG',
      nav_privacy: 'DPDP സ്വകാര്യത',
      nav_audit: 'ഓഡിറ്റ് ട്രെയില്‍',
      sec_audit: 'ഓഡിറ്റ് ട്രെയില്‍',
      sec_trash: 'അടുത്തിടെ ഇല്ലാതാക്കിയവ',
      btn_mic: 'സംസാരിക്കൂ (Mic)',
      btn_ai_chat: 'AI ചാറ്റ്',
      btn_quick_scan: 'ക്വിക്ക് സ്കാൻ',
      btn_options: 'ഓപ്ഷനുകൾ',
      hero_title: 'സ്റ്റോക്ക് ഒത്തുനോക്കൽ',
      hero_sub: 'വാങ്ങൽ, വിൽപ്പന, റിട്ടേൺ രേഖകളിൽ നിന്ന് തിരഞ്ഞെടുത്ത തീയതിയിലെ സ്റ്റോക്ക് കണ്ടെത്തുക.',
      voice_head: 'ടൈപ്പ് ചെയ്യാതെ ശബ്ദത്തിലൂടെ എല്ലാ വിവരങ്ങളും നേടുക',
      voice_sub: 'മൈക്ക് അമർത്തി മലയാളത്തിൽ ചോദിക്കുക അല്ലെങ്കിൽ താഴെയുള്ള ബട്ടൺ അമർത്തി കേൾക്കുക.',
      voice_mic_cta: 'മൈക്കിൽ ചോദിക്കൂ',
      voice_speak_cta: 'റിപ്പോർട്ട് കേൾക്കൂ (Speaker)',
      voice_stop_cta: 'നിർത്തുക',
      voice_chat_cta: 'AI ചാറ്റ് തുറക്കൂ',
      chip_stock: 'എല്ലാ സ്റ്റോക്ക് ബാലൻസും കാണിക്കുക',
      chip_review: 'പരിശോധിക്കേണ്ട ഇനങ്ങൾ കാണിക്കുക',
      chip_vault: 'സേവ് ചെയ്ത കേസുകളും സ്കാനുകളും',
      chip_cover: 'ഇൻഷുറൻസ് കവർ പരിശോധിക്കുക',
      chip_privacy: 'DPDP ഡാറ്റ സുരക്ഷ വിശദീകരിക്കുക',
      chip_history: 'ബില്ലുകളുടെയും ഫോട്ടോകളുടെയും ചരിത്രം (RAG)',
      chat_title: 'StockProof ബഹുഭാഷാ AI സഹായി',
      chat_sub: 'ശബ്ദത്തിലോ ടെക്സ്റ്റിലോ സ്റ്റോക്ക്, ബില്ലുകൾ, ഇൻഷുറൻസ് വിവരങ്ങൾ ചോദിക്കാം.',
      chat_placeholder: 'ചോദ്യം ടൈപ്പ് ചെയ്യുക അല്ലെങ്കിൽ മൈക്കിൽ പറയുക...',
      chat_send: 'AI യോട് ചോദിക്കൂ',
      chat_listen: 'കേൾക്കൂ',
      chat_listening: 'ശ്രദ്ധിക്കുന്നു... സംസാരിക്കൂ',
      ai_report_btn: 'AI സംഗ്രഹവും ഓഡിയോയും',
      ai_sku_btn: 'AI കണക്ക് വിശദീകരണം',
      ai_suggest_btn: 'AI SKU നിർദ്ദേശം',
      ai_scans_btn: 'AI സ്കാൻ സംഗ്രഹം',
      ai_cover_btn: 'AI കവർ സംഗ്രഹം',
      nav_menu: 'മെനു',
      nav_history_tab: 'ചരിത്രം',
      filter_from: 'മുതല്‍',
      filter_to: 'വരെ',
      btn_clear_filters: 'ഫില്‍ട്ടറുകള്‍ മായ്ക്കുക',
      btn_scan_doc: 'ഡോക്യുമെന്റ് സ്കാൻ ചെയ്യുക',
      btn_load_sample: 'സാമ്പിൾ കേസ് ലോഡ് ചെയ്യുക',
      btn_new_case: 'പുതിയ കേസ്',
      btn_scan_camera: 'ഇൻവോയ്സ് സ്കാൻ (ക്യാമറ)',
      btn_reconcile: 'സ്റ്റോക്ക് ഒത്തുനോക്കുക',
      btn_save_sealed: 'സീൽ ചെയ്ത റിപ്പോർട്ട് സേവ് ചെയ്യുക',
      btn_export: 'എക്സ്പോർട്ട്',
      sec_case_docs: 'കേസ് ഡോക്യുമെന്റുകൾ',
      sec_reconciliation: 'റീകൺസിലിയേഷൻ',
      sec_evidence: 'അളവ് തെളിവ്',
      sec_saved_cases: 'സേവ് ചെയ്ത കേസുകൾ',
      sec_stock_ledger: 'സ്റ്റോക്ക് ലെഡ്ജർ',
      sec_scans_ai: 'സ്കാനുകളും AI-യും',
      sec_history: 'ഇൻവോയ്സും ഫോട്ടോ ചരിത്രവും',
      sec_privacy: 'സ്വകാര്യതയും DPDP-യും',
      sec_options: 'വർക്ക്സ്പേസ് ഓപ്ഷനുകളും ടൂളുകളും',
    },
    'pa-IN': {
      nav_all: 'ਸੰਖੇਪ',
      nav_claim: 'ਕਲੇਮ ਪੈਕ',
      nav_vault: 'ਸੇਵ ਵਾਲਟ',
      nav_ledger: 'ਸਟਾਕ ਲੈਜਰ',
      nav_scans: 'ਸਕੈਨ ਤੇ AI',
      nav_history: 'ਇਤਿਹਾਸ ਤੇ RAG',
      nav_privacy: 'DPDP ਗੋਪਨੀਯਤਾ',
      nav_audit: 'ਆਡਿਟ ਟ੍ਰੇਲ',
      sec_audit: 'ਆਡਿਟ ਟ੍ਰੇਲ',
      sec_trash: 'ਹਾਲ ਹੀ ਵਿੱਚ ਮਿਟਾਏ',
      btn_mic: 'ਬੋਲੋ (Mic)',
      btn_ai_chat: 'AI ਚੈਟ',
      btn_quick_scan: 'ਤੁਰੰਤ ਸਕੈਨ',
      btn_options: 'ਵਿਕਲਪ',
      hero_title: 'ਸਟਾਕ ਮਿਲਾਨ',
      hero_sub: 'ਖਰੀਦ, ਵਿਕਰੀ ਅਤੇ ਵਾਪਸੀ ਰਿਕਾਰਡਾਂ ਤੋਂ ਚੁਣੀ ਤਾਰੀਖ ਤੱਕ ਦਾ ਸਟਾਕ ਹਿਸਾਬ ਕੱਢੋ।',
      voice_head: 'ਬਿਨਾਂ ਟਾਈਪ ਕੀਤੇ ਬੋਲ ਕੇ ਜਾਂ ਇੱਕ ਟੈਪ ਨਾਲ ਸਾਰੇ ਨਤੀਜੇ ਲਓ',
      voice_sub: 'ਮਾਈਕ ਦਬਾ ਕੇ ਪੰਜਾਬੀ ਵਿੱਚ ਪੁੱਛੋ ਜਾਂ ਹੇਠਾਂ ਦਿੱਤੇ ਬਟਨ ਦਬਾ ਕੇ ਸੁਣੋ।',
      voice_mic_cta: 'ਮਾਈਕ ਨਾਲ ਪੁੱਛੋ',
      voice_speak_cta: 'ਰਿਪੋਰਟ ਸੁਣੋ (Speaker)',
      voice_stop_cta: 'ਆਵਾਜ਼ ਰੋਕੋ',
      voice_chat_cta: 'AI ਚੈਟ ਖੋਲ੍ਹੋ',
      chip_stock: 'ਸਾਰਾ ਸਟਾਕ ਬੈਲੇਂਸ ਦੱਸੋ',
      chip_review: 'ਸਮੀਖਿਆ ਵਾਲੇ ਆਈਟਮ ਦਿਖਾਓ',
      chip_vault: 'ਸੇਵ ਕੀਤੇ ਕੇਸ ਅਤੇ ਸਕੈਨ ਦਿਖਾਓ',
      chip_cover: 'ਦੁਕਾਨ ਬੀਮਾ ਕਵਰ ਚੈੱਕ ਕਰੋ',
      chip_privacy: 'DPDP ਡਾਟਾ ਸੁਰੱਖਿਆ ਦੱਸੋ',
      chip_history: 'ਸਾਰੇ ਬਿੱਲ ਅਤੇ ਫੋਟੋ ਇਤਿਹਾਸ ਖੋਜੋ (RAG)',
      chat_title: 'StockProof ਬਹੁ-ਭਾਸ਼ੀ AI ਸਹਾਇਕ',
      chat_sub: 'ਬੋਲ ਕੇ ਜਾਂ ਲਿਖ ਕੇ ਸਟਾਕ, ਬਿੱਲ ਅਤੇ ਬੀਮਾ ਕਵਰ ਦੀ ਜਾਣਕਾਰੀ ਲਓ।',
      chat_placeholder: 'ਸਵਾਲ ਲਿਖੋ ਜਾਂ ਮਾਈਕ ਦਬਾ ਕੇ ਬੋਲੋ...',
      chat_send: 'AI ਨੂੰ ਪੁੱਛੋ',
      chat_listen: 'ਸੁਣੋ',
      chat_listening: 'ਸੁਣ ਰਿਹਾ ਹੈ... ਬੋਲੋ',
      ai_report_btn: 'AI ਸਾਰ ਤੇ ਆਡੀਓ',
      ai_sku_btn: 'AI ਹਿਸਾਬ ਸਮਝਾਓ',
      ai_suggest_btn: 'AI SKU ਸੁਝਾਅ',
      ai_scans_btn: 'AI ਸਕੈਨ ਸਾਰ',
      ai_cover_btn: 'AI ਕਵਰ ਸਾਰ',
      nav_menu: 'ਮੀਨੂ',
      nav_history_tab: 'ਇਤਿਹਾਸ',
      filter_from: 'ਤੋਂ',
      filter_to: 'ਤੱਕ',
      btn_clear_filters: 'ਫ਼ਿਲਟਰ ਸਾਫ਼ ਕਰੋ',
      btn_scan_doc: 'ਦਸਤਾਵੇਜ਼ ਸਕੈਨ ਕਰੋ',
      btn_load_sample: 'ਨਮੂਨਾ ਕੇਸ ਲੋਡ ਕਰੋ',
      btn_new_case: 'ਨਵਾਂ ਕੇਸ',
      btn_scan_camera: 'ਇਨਵੌਇਸ ਸਕੈਨ (ਕੈਮਰਾ)',
      btn_reconcile: 'ਸਟਾਕ ਮਿਲਾਨ ਕਰੋ',
      btn_save_sealed: 'ਸੀਲਬੰਦ ਰਿਪੋਰਟ ਸੰਭਾਲੋ',
      btn_export: 'ਨਿਰਯਾਤ',
      sec_case_docs: 'ਕੇਸ ਦਸਤਾਵੇਜ਼',
      sec_reconciliation: 'ਰੀਕੰਸੀਲੀਏਸ਼ਨ',
      sec_evidence: 'ਮਾਤਰਾ ਸਬੂਤ',
      sec_saved_cases: 'ਸੰਭਾਲੇ ਕੇਸ',
      sec_stock_ledger: 'ਸਟਾਕ ਖਾਤਾ',
      sec_scans_ai: 'ਸਕੈਨ ਅਤੇ AI',
      sec_history: 'ਇਨਵੌਇਸ ਅਤੇ ਫੋਟੋ ਇਤਿਹਾਸ',
      sec_privacy: 'ਗੋਪਨੀਯਤਾ ਅਤੇ DPDP',
      sec_options: 'ਵਰਕਸਪੇਸ ਵਿਕਲਪ ਅਤੇ ਸਾਧਨ',
    },
    'or-IN': {
      nav_all: 'ସାରାଂଶ',
      nav_claim: 'କ୍ଲେମ୍ ପ୍ୟାକ୍',
      nav_vault: 'ସେଭ୍ ଭଲ୍ଟ',
      nav_ledger: 'ଷ୍ଟକ୍ ଲେଜର୍',
      nav_scans: 'ସ୍କାନ୍ ଓ AI',
      nav_history: 'ଇତିହାସ ଓ RAG',
      nav_privacy: 'DPDP ଗୋପନୀୟତା',
      nav_audit: 'ଅଡିଟ ଟ୍ରେଲ',
      sec_audit: 'ଅଡିଟ ଟ୍ରେଲ',
      sec_trash: 'ସମ୍ପ୍ରତି ବିଲୋପ',
      btn_mic: 'କୁହନ୍ତୁ (Mic)',
      btn_ai_chat: 'AI ଚାଟ୍',
      btn_quick_scan: 'ତୁରନ୍ତ ସ୍କାନ୍',
      btn_options: 'ବିକଳ୍ପ',
      hero_title: 'ଷ୍ଟକ୍ ହିସାବ ମିଳାନ',
      hero_sub: 'କ୍ରୟ, ବିକ୍ରୟ ଓ ଫେରସ୍ତ ରେକର୍ଡରୁ ନିର୍ଦ୍ଧାରିତ ତାରିଖର ଷ୍ଟକ୍ ବାହାର କରନ୍ତୁ।',
      voice_head: 'ଟାଇପ୍ ନ କରି ଭଏସ୍ କିମ୍ବା ଗୋଟିଏ ଟ୍ୟାପ୍ ରେ ସବୁ ଫଳାଫଳ ପାଆନ୍ତୁ',
      voice_sub: 'ମାଇକ୍ ଦବାଇ ଓଡ଼ିଆରେ ପଚାରନ୍ତୁ କିମ୍ବା ତଳ ବଟନ୍ ଦବାଇ ଶୁଣନ୍ତୁ।',
      voice_mic_cta: 'ମାଇକ୍ ରେ ପଚାରନ୍ତୁ',
      voice_speak_cta: 'ରିପୋର୍ଟ ଶୁଣନ୍ତୁ (Speaker)',
      voice_stop_cta: 'ବନ୍ଦ କରନ୍ତୁ',
      voice_chat_cta: 'AI ଚାଟ୍ ଖୋଲନ୍ତୁ',
      chip_stock: 'ସମସ୍ତ ଷ୍ଟକ୍ ବ୍ୟାଲେନ୍ସ ଦେଖାଅ',
      chip_review: 'ସମୀକ୍ଷା ବାକି ଥିବା ଆଇଟମ୍ ଦେଖାଅ',
      chip_vault: 'ସେଭ୍ ହୋଇଥିବା କେସ୍ ଓ ସ୍କାନ୍',
      chip_cover: 'ଦୋକାନ ବୀମା କଭର୍ ଯାଞ୍ଚ କର',
      chip_privacy: 'DPDP ଡାଟା ସୁରକ୍ଷା ବୁଝାଅ',
      chip_history: 'ସମସ୍ତ ବିଲ୍ ଓ ଫଟୋ ଇତିହାସ ଖୋଜ (RAG)',
      chat_title: 'StockProof ବହୁଭାଷୀ AI ସହାୟକ',
      chat_sub: 'ଭଏସ୍ କିମ୍ବା ଟେକ୍ସଟ୍ ଦ୍ୱାରା ଷ୍ଟକ୍ ଓ ବିଲ୍ ବିଷୟରେ ପଚାରନ୍ତୁ।',
      chat_placeholder: 'ପ୍ରଶ୍ନ ଲେଖନ୍ତୁ କିମ୍ବା ମାଇକ୍ ଦବାଇ କୁହନ୍ତୁ...',
      chat_send: 'AI କୁ ପଚାରନ୍ତୁ',
      chat_listen: 'ଶୁଣନ୍ତୁ',
      chat_listening: 'ଶୁଣୁଛି... କୁହନ୍ତୁ',
      ai_report_btn: 'AI ସାରାଂଶ ଓ ଅଡିଓ',
      ai_sku_btn: 'AI ହିସାବ ବୁଝାନ୍ତୁ',
      ai_suggest_btn: 'AI SKU ପରାମର୍ଶ',
      ai_scans_btn: 'AI ସ୍କାନ୍ ସାରାଂଶ',
      ai_cover_btn: 'AI କଭର୍ ସାରାଂଶ',
      nav_menu: 'ମେନୁ',
      nav_history_tab: 'ଇତିହାସ',
      filter_from: 'ଠାରୁ',
      filter_to: 'ପର୍ଯ୍ୟନ୍ତ',
      btn_clear_filters: 'ଫିଲ୍ଟର ସଫା କରନ୍ତୁ',
      btn_scan_doc: 'ଡକୁମେଣ୍ଟ ସ୍କାନ କରନ୍ତୁ',
      btn_load_sample: 'ନମୁନା କେସ୍ ଲୋଡ କରନ୍ତୁ',
      btn_new_case: 'ନୂଆ କେସ୍',
      btn_scan_camera: 'ଇନଭଏସ୍ ସ୍କାନ (କ୍ୟାମେରା)',
      btn_reconcile: 'ଷ୍ଟକ ମିଳାନ କରନ୍ତୁ',
      btn_save_sealed: 'ସିଲ୍ ରିପୋର୍ଟ ସେଭ କରନ୍ତୁ',
      btn_export: 'ରପ୍ତାନି',
      sec_case_docs: 'କେସ୍ ଡକୁମେଣ୍ଟ',
      sec_reconciliation: 'ରିକନ୍ସିଲିଏସନ୍',
      sec_evidence: 'ପରିମାଣ ପ୍ରମାଣ',
      sec_saved_cases: 'ସେଭ ହୋଇଥିବା କେସ୍',
      sec_stock_ledger: 'ଷ୍ଟକ ଖାତା',
      sec_scans_ai: 'ସ୍କାନ ଓ AI',
      sec_history: 'ଇନଭଏସ୍ ଓ ଫଟୋ ଇତିହାସ',
      sec_privacy: 'ଗୋପନୀୟତା ଓ DPDP',
      sec_options: 'କର୍ମକ୍ଷେତ୍ର ବିକଳ୍ପ ଓ ଉପକରଣ',
    },
    'as-IN': {
      nav_all: 'সাৰাংশ',
      nav_claim: 'ক্লেইম পেক',
      nav_vault: 'ছেভ ভল্ট',
      nav_ledger: 'ষ্টক লেজাৰ',
      nav_scans: 'স্কেন আৰু AI',
      nav_history: 'ইতিহাস আৰু RAG',
      nav_privacy: 'DPDP গোপনীয়তা',
      nav_audit: 'অডিট ট্ৰেইল',
      sec_audit: 'অডিট ট্ৰেইল',
      sec_trash: 'শেহতীয়াকৈ মচা',
      btn_mic: 'কওক (Mic)',
      btn_ai_chat: 'AI চাট',
      btn_quick_scan: 'দ্ৰুত স্কেন',
      btn_options: 'বিকল্প',
      hero_title: 'ষ্টক হিচাপ মিলোৱা',
      hero_sub: 'ক্ৰয়, বিক্ৰী আৰু ঘূৰাই দিয়া তথ্যৰ পৰা নিৰ্দিষ্ট তাৰিখৰ ষ্টক নিৰ্ণয় কৰক।',
      voice_head: 'টাইপ নকৰাকৈ কণ্ঠস্বৰ বা এটা টেপত সকলো ফলাফল পাওক',
      voice_sub: 'মাইক টিপি অসমীয়াত সোধক বা তলৰ বুটাম টিপি শুনক।',
      voice_mic_cta: 'মাইকত সোধক',
      voice_speak_cta: 'ৰিপৰ্ট শুনক (Speaker)',
      voice_stop_cta: 'বন্ধ কৰক',
      voice_chat_cta: 'AI চাট খোলক',
      chip_stock: 'সকলো ষ্টক স্থিতি দেখুৱাওক',
      chip_review: 'পুনৰীক্ষণ বাকী থকা শাৰী দেখুৱাওক',
      chip_vault: 'ছেভ কৰা কেছ আৰু স্কেন দেখুৱাওক',
      chip_cover: 'দোকানৰ বীমা কভাৰ পৰীক্ষা কৰক',
      chip_privacy: 'DPDP তথ্য সুৰক্ষা বুজাওক',
      chip_history: 'সকলো বিল আৰু ফটোৰ ইতিহাস বিচাৰক (RAG)',
      chat_title: 'StockProof বহুভাষিক AI সহায়ক',
      chat_sub: 'কণ্ঠস্বৰ বা লিখনিৰে ষ্টক, বিল আৰু বীমা কভাৰৰ বিষয়ে সোধক।',
      chat_placeholder: 'প্ৰশ্ন লিখক বা মাইক টিপি কওক...',
      chat_send: 'AI ক সোধক',
      chat_listen: 'শুনক',
      chat_listening: 'শুনি আছে... কওক',
      ai_report_btn: 'AI সাৰাংশ আৰু অডিঅ',
      ai_sku_btn: 'AI গণনা ব্যাখ্যা',
      ai_suggest_btn: 'AI SKU পৰামৰ্শ',
      ai_scans_btn: 'AI স্কেন সাৰাংশ',
      ai_cover_btn: 'AI কভাৰ সাৰাংশ',
      nav_menu: 'মেনু',
      nav_history_tab: 'ইতিহাস',
      filter_from: 'পৰা',
      filter_to: 'লৈ',
      btn_clear_filters: 'ফিল্টাৰ আঁতৰাওক',
      btn_scan_doc: 'নথি স্কেন কৰক',
      btn_load_sample: 'নমুনা কেচ লোড কৰক',
      btn_new_case: 'নতুন কেচ',
      btn_scan_camera: 'ইনভইচ স্কেন (কেমেৰা)',
      btn_reconcile: 'ষ্টক মিলাওক',
      btn_save_sealed: 'ছীল কৰা প্ৰতিবেদন সংৰক্ষণ কৰক',
      btn_export: 'ৰপ্তানি',
      sec_case_docs: 'কেচ নথি',
      sec_reconciliation: 'ৰিকনচিলিয়েচন',
      sec_evidence: 'পৰিমাণ প্ৰমাণ',
      sec_saved_cases: 'সংৰক্ষিত কেচ',
      sec_stock_ledger: 'ষ্টক খাতা',
      sec_scans_ai: 'স্কেন আৰু AI',
      sec_history: 'ইনভইচ আৰু ফটো ইতিহাস',
      sec_privacy: 'গোপনীয়তা আৰু DPDP',
      sec_options: 'কৰ্মক্ষেত্ৰ বিকল্প আৰু সঁজুলি',
    },
    'ur-IN': {
      nav_all: 'خلاصہ',
      nav_claim: 'کلیم پیک',
      nav_vault: 'محفوظ والٹ',
      nav_ledger: 'اسٹاک لیجر',
      nav_scans: 'اسکین اور AI',
      nav_history: 'تاریخ اور RAG',
      nav_privacy: 'DPDP رازداری',
      nav_audit: 'آڈٹ ٹریل',
      sec_audit: 'آڈٹ ٹریل',
      sec_trash: 'حال ہی میں حذف شدہ',
      btn_mic: 'بولیں (Mic)',
      btn_ai_chat: 'AI چیٹ',
      btn_quick_scan: 'فوری اسکین',
      btn_options: 'اختیارات',
      hero_title: 'اسٹاک ریکنسیلیئشن',
      hero_sub: 'خرید، فروخت اور واپسی کے ریکارڈ سے منتخب تاریخ تک تصدیق شدہ اسٹاک معلوم کریں۔',
      voice_head: 'ٹائپ کیے بغیر آواز یا ایک ٹیپ سے تمام نتائج حاصل کریں',
      voice_sub: 'مائیک دبا کر اردو میں پوچھیں یا نیچے دیے گئے بٹن دبا کر سنیں۔',
      voice_mic_cta: 'مائیک سے پوچھیں',
      voice_speak_cta: 'رپورٹ سنیں (Speaker)',
      voice_stop_cta: 'آواز روکیں',
      voice_chat_cta: 'AI چیٹ کھولیں',
      chip_stock: 'تمام اسٹاک بیلنس دکھائیں',
      chip_review: 'جائزے کے طلبگار آئٹمز دکھائیں',
      chip_vault: 'محفوظ کیسز اور اسکین دکھائیں',
      chip_cover: 'دکان کا انشورنس کور چیک کریں',
      chip_privacy: 'DPDP ڈیٹا تحفظ بتائیں',
      chip_history: 'تمام بلز اور تصاویر کی تاریخ تلاش کریں (RAG)',
      chat_title: 'StockProof کثیر لسانی AI معاون',
      chat_sub: 'بول کر یا لکھ کر اسٹاک، بلز اور انشورنس کور کی تفصیل جانیں۔',
      chat_placeholder: 'سوال لکھیں یا مائیک دبا کر بولیں...',
      chat_send: 'AI سے پوچھیں',
      chat_listen: 'سنیں',
      chat_listening: 'سن رہا ہے... بولیے',
      ai_report_btn: 'AI خلاصہ اور آڈیو',
      ai_sku_btn: 'AI حساب کی وضاحت',
      ai_suggest_btn: 'AI SKU تجویز',
      ai_scans_btn: 'AI اسکین خلاصہ',
      ai_cover_btn: 'AI کور خلاصہ',
      nav_menu: 'مینو',
      nav_history_tab: 'تاریخ',
      filter_from: 'سے',
      filter_to: 'تک',
      btn_clear_filters: 'فلٹر صاف کریں',
      btn_scan_doc: 'دستاویز اسکین کریں',
      btn_load_sample: 'نمونہ کیس لوڈ کریں',
      btn_new_case: 'نیا کیس',
      btn_scan_camera: 'انوائس اسکین (کیمرا)',
      btn_reconcile: 'اسٹاک ملاپ کریں',
      btn_save_sealed: 'مہربند رپورٹ محفوظ کریں',
      btn_export: 'برآمد',
      sec_case_docs: 'کیس دستاویزات',
      sec_reconciliation: 'ریکنسیلیئشن',
      sec_evidence: 'مقدار ثبوت',
      sec_saved_cases: 'محفوظ کیسز',
      sec_stock_ledger: 'اسٹاک کھاتا',
      sec_scans_ai: 'اسکین اور AI',
      sec_history: 'انوائس اور تصویر تاریخ',
      sec_privacy: 'رازداری اور DPDP',
      sec_options: 'ورک اسپیس اختیارات اور اوزار',
    },
  };

  let currentLang = 'en-IN';
  let activeRecognition = null;
  let isListening = false;
  let isSpeaking = false;
  let pendingVoiceCallback = null;
  const listeners = new Set();
  const speakStateListeners = new Set();

  function loadSavedLang() {
    try {
      const saved = window.localStorage ? window.localStorage.getItem(LANG_STORAGE_KEY) : null;
      if (saved && LANGUAGES.some((l) => l.code === saved)) return saved;
    } catch {
      // Ignore private mode restrictions.
    }
    return 'en-IN';
  }

  function getLangInfo(code = currentLang) {
    return LANGUAGES.find((l) => l.code === code) || LANGUAGES[0];
  }

  function t(key, fallback = '') {
    if (currentLang === 'en-IN') return fallback;
    const dict = UI_STRINGS[currentLang];
    return (dict && dict[key]) || fallback;
  }

  function applyDomTranslations(langCode) {
    document.documentElement.lang = langCode;
    const info = getLangInfo(langCode);
    document.documentElement.setAttribute('dir', info.rtl ? 'rtl' : 'ltr');
    const dict = langCode === 'en-IN' ? null : (UI_STRINGS[langCode] || null);
    for (const node of document.querySelectorAll('[data-i18n]')) {
      const key = node.dataset.i18n;
      if (node.dataset.i18nOrig === undefined) {
        node.dataset.i18nOrig = node.textContent;
      }
      node.textContent = (dict && dict[key]) ? dict[key] : node.dataset.i18nOrig;
    }
    for (const node of document.querySelectorAll('[data-i18n-placeholder]')) {
      const key = node.dataset.i18nPlaceholder;
      if (node.dataset.i18nPlaceholderOrig === undefined) {
        node.dataset.i18nPlaceholderOrig = node.getAttribute('placeholder') || '';
      }
      node.setAttribute('placeholder', (dict && dict[key]) ? dict[key] : node.dataset.i18nPlaceholderOrig);
    }
    for (const sel of document.querySelectorAll('.sp-lang-select')) {
      if (sel.value !== langCode) sel.value = langCode;
    }
  }

  function setLanguage(langCode, { persist = true } = {}) {
    const valid = LANGUAGES.some((l) => l.code === langCode) ? langCode : 'en-IN';
    currentLang = valid;
    if (persist) {
      try {
        if (window.localStorage) window.localStorage.setItem(LANG_STORAGE_KEY, valid);
      } catch {
        // Ignore storage errors.
      }
    }
    applyDomTranslations(valid);
    for (const fn of listeners) {
      try { fn(valid, getLangInfo(valid)); } catch { /* ignore */ }
    }
    return valid;
  }

  function populateSelect(selectEl) {
    if (!selectEl) return;
    selectEl.replaceChildren();
    for (const item of LANGUAGES) {
      const opt = document.createElement('option');
      opt.value = item.code;
      opt.textContent = item.label;
      opt.selected = item.code === currentLang;
      selectEl.append(opt);
    }
  }

  function setSpeakingState(flag) {
    isSpeaking = Boolean(flag);
    for (const fn of speakStateListeners) {
      try { fn(isSpeaking); } catch { /* ignore */ }
    }
  }

  function cleanTextForSpeech(text) {
    return String(text || '')
      .replace(/```[\s\S]*?```/g, ' ')
      .replace(/[`*_#]/g, ' ')
      .replace(/\[REDACTED-([A-Z]+)\]/g, 'redacted $1')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 3200);
  }

  function stopSpeaking() {
    try {
      if (window.StockProofAndroid && typeof window.StockProofAndroid.stopSpeaking === 'function') {
        window.StockProofAndroid.stopSpeaking();
      }
    } catch {
      // Ignore bridge errors.
    }
    try {
      if (window.speechSynthesis) {
        window.speechSynthesis.cancel();
      }
    } catch {
      // Ignore Web Speech errors.
    }
    setSpeakingState(false);
  }

  function speak(text, langCode = currentLang) {
    const spoken = cleanTextForSpeech(text);
    if (!spoken) return false;
    stopSpeaking();

    if (window.StockProofAndroid && typeof window.StockProofAndroid.speakText === 'function') {
      try {
        setSpeakingState(true);
        window.StockProofAndroid.speakText(spoken, langCode || currentLang);
        return true;
      } catch {
        setSpeakingState(false);
      }
    }

    if (typeof window.speechSynthesis !== 'undefined' && typeof window.SpeechSynthesisUtterance === 'function') {
      try {
        const utter = new window.SpeechSynthesisUtterance(spoken);
        utter.lang = langCode || currentLang;
        const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
        const short = (langCode || currentLang).split('-')[0].toLowerCase();
        const exact = voices.find((v) => v.lang && v.lang.toLowerCase() === (langCode || currentLang).toLowerCase());
        const prefix = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(short));
        if (exact || prefix) utter.voice = exact || prefix;
        utter.rate = 0.98;
        utter.onstart = () => setSpeakingState(true);
        utter.onend = () => setSpeakingState(false);
        utter.onerror = () => setSpeakingState(false);
        setSpeakingState(true);
        window.speechSynthesis.speak(utter);
        return true;
      } catch {
        setSpeakingState(false);
      }
    }
    return false;
  }

  function stopListening() {
    if (activeRecognition) {
      try { activeRecognition.stop(); } catch { /* ignore */ }
      activeRecognition = null;
    }
    isListening = false;
  }

  function startListening({ langCode = currentLang, onInterim, onResult, onError, onState } = {}) {
    stopSpeaking();
    if (isListening) {
      stopListening();
      if (onState) onState(false);
      return false;
    }

    if (window.StockProofAndroid && typeof window.StockProofAndroid.startVoiceInput === 'function') {
      pendingVoiceCallback = { onResult, onError, onState };
      isListening = true;
      if (onState) onState(true);
      try {
        window.StockProofAndroid.startVoiceInput(langCode || currentLang);
        return true;
      } catch (err) {
        isListening = false;
        if (onState) onState(false);
        if (onError) onError(err?.message || 'Could not start Android voice recognition.');
        return false;
      }
    }

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      if (onError) {
        onError('Browser voice microphone is unavailable here. Use Chrome/Edge or the StockProof Android app, or tap any quick-fetch chip below.');
      }
      return false;
    }

    try {
      const rec = new SpeechRec();
      rec.lang = langCode || currentLang;
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      rec.continuous = false;
      activeRecognition = rec;
      isListening = true;
      if (onState) onState(true);

      let finalTranscript = '';
      rec.onresult = (event) => {
        let interim = '';
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const piece = event.results[i][0]?.transcript || '';
          if (event.results[i].isFinal) finalTranscript += piece;
          else interim += piece;
        }
        if (interim && onInterim) onInterim(interim.trim());
      };
      rec.onerror = (event) => {
        isListening = false;
        activeRecognition = null;
        if (onState) onState(false);
        if (onError && event?.error !== 'aborted') {
          onError(`Microphone recognition error (${event?.error || 'unavailable'}). Check microphone permission or tap a quick-fetch chip.`);
        }
      };
      rec.onend = () => {
        isListening = false;
        activeRecognition = null;
        if (onState) onState(false);
        if (finalTranscript.trim() && onResult) {
          onResult(finalTranscript.trim());
        }
      };
      rec.start();
      return true;
    } catch (err) {
      isListening = false;
      activeRecognition = null;
      if (onState) onState(false);
      if (onError) onError(err?.message || 'Could not start microphone.');
      return false;
    }
  }

  // Native Android callbacks for RecognizerIntent & TextToSpeech completion
  window.__spOnVoiceResult = (transcript, errorMsg) => {
    isListening = false;
    const cb = pendingVoiceCallback;
    pendingVoiceCallback = null;
    if (cb?.onState) cb.onState(false);
    if (errorMsg) {
      if (cb?.onError) cb.onError(errorMsg);
      return;
    }
    const clean = String(transcript || '').trim();
    if (clean && cb?.onResult) {
      cb.onResult(clean);
    }
  };

  window.__spOnTtsDone = () => {
    setSpeakingState(false);
  };

  currentLang = loadSavedLang();

  window.StockProofI18n = {
    LANGUAGES,
    getLanguage: () => currentLang,
    getLangInfo,
    setLanguage,
    populateSelect,
    applyDomTranslations: () => applyDomTranslations(currentLang),
    t,
    onChange: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
  };

  window.StockProofVoice = {
    speak,
    stopSpeaking,
    isSpeaking: () => isSpeaking,
    onSpeakState: (fn) => { speakStateListeners.add(fn); return () => speakStateListeners.delete(fn); },
    startListening,
    stopListening,
    isListening: () => isListening,
  };
})();
