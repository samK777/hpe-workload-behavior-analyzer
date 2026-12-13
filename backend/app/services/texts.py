"""Every sentence the Ask page can say, in English, Hindi and Hinglish (Hindi in English letters).
Written by hand, so these three languages never depend on a translator. {curly} parts are filled in with measured values."""

LANGUAGES = {"English": 0, "Hindi": 1, "Hinglish": 2}

T = {
    # names
    "cpu": ("CPU", "सीपीयू", "CPU"), "memory": ("Memory", "मेमोरी", "Memory"), "disk": ("Disk", "डिस्क", "Disk"), "network": ("Network", "नेटवर्क", "Network"),
    "load_cpu": ("CPU", "सीपीयू", "CPU"), "load_memory": ("memory", "मेमोरी", "memory"), "load_disk": ("disk", "डिस्क", "disk"),
    "load_network": ("network", "नेटवर्क", "network"), "load_bursty": ("on-and-off CPU", "रुक-रुक कर चलने वाला सीपीयू", "on-and-off CPU"),
    "load_stress": ("mixed", "मिला-जुला", "mixed"), "load_normal": ("light", "हल्का", "halka"),
    "calm": ("calm", "शांत", "calm"), "busy": ("busy", "व्यस्त", "busy"), "high": ("high", "ज़्यादा", "zyada"), "very_high": ("very high", "बहुत ज़्यादा", "bahut zyada"),
    "how_sure": ("How sure", "कितना पक्का", "Kitna pakka"),

    # is something wrong?
    "wait": ("I have just started and need {s} more seconds of readings. Please ask again in a moment.",
             "मैंने अभी शुरू किया है। मुझे {s} सेकंड की रीडिंग और चाहिए। थोड़ी देर में फिर पूछिए।",
             "Maine abhi shuru kiya hai. Mujhe {s} second ki readings aur chahiye. Thodi der mein phir poochiye."),
    "fine": ("Your computer looks fine right now. I found no problem.", "आपका कंप्यूटर अभी ठीक दिख रहा है। मुझे कोई समस्या नहीं मिली।",
             "Aapka computer abhi theek dikh raha hai. Mujhe koi problem nahi mili."),
    "asked": ("{part}: {now}, which is {level}.", "{part}: {now}, यानी {level}।", "{part}: {now}, yaani {level}."),
    "busiest_part": ("The busiest part is {part}, at {now}.", "सबसे व्यस्त हिस्सा {part} है: {now}।", "Sabse busy hissa {part} hai: {now}."),
    "mac_memory": ("That is normal on a Mac, which keeps its memory full on purpose.", "मैक में यह आम बात है, वह मेमोरी को जान-बूझकर भरा रखता है।",
                   "Mac mein yeh normal hai, woh memory ko jaan-boojhkar bhara rakhta hai."),
    "ask_again": ("If it feels slow again, ask me at that moment.", "अगर फिर से धीमा लगे, तो उसी समय मुझसे पूछिए।", "Agar phir se slow lage, to usi time mujhse poochiye."),
    "wrong": ("Yes, something is wrong.", "हाँ, कुछ गड़बड़ है।", "Haan, kuch gadbad hai."),
    "is_cpu": ("The CPU is working too hard.", "सीपीयू पर बहुत ज़्यादा काम है।", "CPU par bahut zyada kaam hai."),
    "is_memory": ("The memory is nearly full.", "मेमोरी लगभग भर गई है।", "Memory lagbhag bhar gayi hai."),
    "is_disk": ("The disk is very busy.", "डिस्क बहुत व्यस्त है।", "Disk bahut busy hai."),
    "is_network": ("The network is very busy.", "नेटवर्क बहुत व्यस्त है।", "Network bahut busy hai."),
    "is_bursty": ("The CPU keeps jumping between busy and idle.", "सीपीयू बार-बार व्यस्त और खाली हो रहा है।", "CPU baar baar busy aur khaali ho raha hai."),
    "is_stress": ("Several parts are overloaded at once.", "कई हिस्सों पर एक साथ बहुत ज़्यादा लोड है।", "Kai hisson par ek saath bahut zyada load hai."),
    "is_gpu": ("The graphics chip is very busy.", "ग्राफ़िक्स चिप बहुत व्यस्त है।", "Graphics chip bahut busy hai."),
    "is_unknown": ("The readings are unusual, but I cannot name the reason for sure.", "रीडिंग सामान्य नहीं हैं, पर मैं पक्का कारण नहीं बता सकता।",
                   "Readings normal nahi hain, par main pakka kaaran nahi bata sakta."),
    "sign": ("The clearest sign: {name} is {value} {unit}, usually {usual}.", "सबसे साफ़ संकेत: {name} {value} {unit} है, आम तौर पर {usual} रहता है।",
             "Sabse saaf sanket: {name} {value} {unit} hai, aam taur par {usual} rehta hai."),
    "close_it": ("The busiest program is {name} ({use}). Closing it may help.", "सबसे व्यस्त प्रोग्राम {name} है ({use})। उसे बंद करने से मदद मिल सकती है।",
                 "Sabse busy program {name} hai ({use}). Use band karne se madad mil sakti hai."),
    "points_elsewhere": ("You asked about {asked}, but the readings point to {found}.", "आपने {asked} के बारे में पूछा, पर रीडिंग {found} की ओर इशारा करती हैं।",
                         "Aapne {asked} ke baare mein poocha, par readings {found} ki taraf ishara karti hain."),

    # numbers and programs
    "now": ("Right now:", "अभी:", "Abhi:"), "reading": ("{part}: {now}, {level}.", "{part}: {now}, {level}।", "{part}: {now}, {level}."),
    "gb": ("That is {gb} GB in use.", "यानी {gb} GB इस्तेमाल हो रहा है।", "Yaani {gb} GB use ho raha hai."),
    "stress_of": ("{part} stress", "{part} का स्ट्रेस", "{part} ka stress"),
    "no_programs": ("I could not read the list of programs.", "मैं प्रोग्राम की सूची नहीं पढ़ सका।", "Main programs ki list nahi padh saka."),
    "top_program": ("{name} uses the most {part} right now: {use}.", "{name} अभी सबसे ज़्यादा {part} इस्तेमाल कर रहा है: {use}।",
                    "{name} abhi sabse zyada {part} use kar raha hai: {use}."),
    "not_per_program": ("I cannot see {part} use for each program, so this list is by CPU.", "मैं हर प्रोग्राम का {part} इस्तेमाल नहीं देख सकता, इसलिए यह सूची सीपीयू के हिसाब से है।",
                        "Main har program ka {part} use nahi dekh sakta, isliye yeh list CPU ke hisaab se hai."),
    "one_core": ("100% means one full CPU core.", "100% का मतलब है सीपीयू का एक पूरा कोर।", "100% ka matlab hai CPU ka ek poora core."),
    "own_translator": ("Qwen, this project's translator", "Qwen, इस प्रोजेक्ट का अनुवादक", "Qwen, is project ka translator"),

    # tests
    "no_docker": ("Tests and fixes need Docker, and it is not running on this computer. Start Docker and ask again. Everything else works.",
                  "टेस्ट और फिक्स के लिए Docker चाहिए, और वह इस कंप्यूटर पर चालू नहीं है। Docker चालू करके फिर पूछिए। बाकी सब काम करता है।",
                  "Tests aur fixes ke liye Docker chahiye, aur woh is computer par chalu nahi hai. Docker chalu karke phir poochiye. Baaki sab kaam karta hai."),
    "can_start": ("I can start a {load} test in a closed box, so your own programs are not changed. Your computer will be busier while it runs. Then ask me to fix it and watch the stress drop.",
                  "मैं एक बंद डिब्बे में {load} टेस्ट शुरू कर सकता हूँ, इसलिए आपके अपने प्रोग्राम नहीं बदलेंगे। टेस्ट चलने तक कंप्यूटर थोड़ा व्यस्त रहेगा। फिर मुझसे ठीक करने को कहिए और स्ट्रेस गिरते देखिए।",
                  "Main ek band dibbe mein {load} test shuru kar sakta hoon, isliye aapke apne programs nahi badlenge. Test chalne tak computer thoda busy rahega. Phir mujhse theek karne ko kahiye aur stress girte dekhiye."),
    "b_start": ("Start a {load} test", "{load} टेस्ट शुरू करें", "{load} test shuru karein"),
    "none_running": ("No test is running, so there is nothing to stop.", "कोई टेस्ट नहीं चल रहा, इसलिए रोकने के लिए कुछ नहीं है।", "Koi test nahi chal raha, isliye rokne ke liye kuch nahi hai."),
    "running": ("Tests running now: {n}.", "अभी चल रहे टेस्ट: {n}।", "Abhi chal rahe tests: {n}."),
    "b_stop": ("Stop the {load} test", "{load} टेस्ट रोकें", "{load} test rokein"),

    # fixing
    "only_mine": ("I only fix test boxes that I started myself. I never change your own programs, so nothing can break.",
                  "मैं सिर्फ़ वही टेस्ट ठीक करता हूँ जो मैंने खुद शुरू किए हैं। आपके अपने प्रोग्राम मैं कभी नहीं बदलता, इसलिए कुछ खराब नहीं होगा।",
                  "Main sirf wahi test theek karta hoon jo maine khud shuru kiye hain. Aapke apne programs main kabhi nahi badalta, isliye kuch kharab nahi hoga."),
    "would_free": ("On your own computer, closing {name} would free the most {part} right now.", "आपके कंप्यूटर पर अभी {name} बंद करने से सबसे ज़्यादा {part} खाली होगा।",
                   "Aapke computer par abhi {name} band karne se sabse zyada {part} khaali hoga."),
    "start_first": ("To see a real fix, start a test first.", "असली फिक्स देखने के लिए पहले एक टेस्ट शुरू कीजिए।", "Asli fix dekhne ke liye pehle ek test shuru kijiye."),
    "can_fix": ("I can fix the {load} test. I will measure it, choose a safe setting, apply it and measure again. If it does not help, I put everything back.",
                "मैं {load} टेस्ट ठीक कर सकता हूँ। मैं पहले मापूँगा, एक सुरक्षित सेटिंग चुनूँगा, उसे लगाऊँगा और फिर से मापूँगा। अगर फ़ायदा नहीं हुआ, तो सब पहले जैसा कर दूँगा।",
                "Main {load} test theek kar sakta hoon. Main pehle maapunga, ek safe setting chununga, use lagaunga aur phir se maapunga. Agar fayda nahi hua, to sab pehle jaisa kar dunga."),
    "practice": ("This is a practice run: I will show what I would do, but change nothing.", "यह सिर्फ़ अभ्यास है: मैं दिखाऊँगा कि क्या करता, पर कुछ बदलूँगा नहीं।",
                 "Yeh sirf practice hai: main dikhaunga ki kya karta, par kuch badlunga nahi."),
    "b_fix": ("Fix the {load} test", "{load} टेस्ट ठीक करें", "{load} test theek karein"),
    "no_fix": ("There is no fix in place, so there is nothing to undo.", "अभी कोई फिक्स लगा नहीं है, इसलिए वापस लेने के लिए कुछ नहीं है।", "Abhi koi fix laga nahi hai, isliye wapas lene ke liye kuch nahi hai."),
    "can_undo": ("I can put back the settings from before the last fix. The load will become heavy again.", "मैं पिछले फिक्स से पहले वाली सेटिंग वापस ला सकता हूँ। लोड फिर से बढ़ जाएगा।",
                 "Main pichle fix se pehle wali settings wapas la sakta hoon. Load phir se badh jaayega."),
    "b_undo": ("Undo the last fix", "पिछला फिक्स वापस लें", "Pichla fix wapas lein"),

    # history
    "no_history": ("Nothing has been written down yet: no problems and no fixes.", "अभी तक कुछ दर्ज नहीं हुआ है: न कोई समस्या, न कोई फिक्स।", "Abhi tak kuch note nahi hua hai: na koi problem, na koi fix."),
    "history": ("Written down so far: problems {problems}, fixes tried {fixes}, fixes that worked {worked}.", "अब तक दर्ज: समस्याएँ {problems}, आज़माए गए फिक्स {fixes}, सफल फिक्स {worked}।",
                "Ab tak note hua: problems {problems}, try kiye gaye fixes {fixes}, safal fixes {worked}."),
    "see_pages": ("The Incidents and Safe remediation pages have the details.", "पूरी जानकारी Incidents और Safe remediation पेज पर है।", "Poori jaankari Incidents aur Safe remediation page par hai."),

    # the rest
    "hello": ("Hello! I watch this computer and explain what I see in simple words. Ask why it is slow, what is using the memory, or what a word means. You can also start a safe test and watch me fix it.",
              "नमस्ते! मैं इस कंप्यूटर पर नज़र रखता हूँ और आसान शब्दों में बताता हूँ कि क्या हो रहा है। पूछिए कि यह धीमा क्यों है, मेमोरी कौन ले रहा है, या किसी शब्द का मतलब क्या है। आप एक सुरक्षित टेस्ट शुरू करके मुझे उसे ठीक करते हुए भी देख सकते हैं।",
              "Namaste! Main is computer par nazar rakhta hoon aur aasaan shabdon mein batata hoon ki kya ho raha hai. Poochiye ki yeh slow kyun hai, memory kaun le raha hai, ya kisi shabd ka matlab kya hai. Aap ek safe test shuru karke mujhe use theek karte hue bhi dekh sakte hain."),
    "only_this": ("I can only help with this computer's speed and health. Try one of the examples below.", "मैं सिर्फ़ इस कंप्यूटर की स्पीड और सेहत में मदद कर सकता हूँ। नीचे दिए उदाहरणों में से कोई आज़माइए।",
                  "Main sirf is computer ki speed aur sehat mein madad kar sakta hoon. Neeche diye examples mein se koi try kijiye."),
    "sorry": ("Sorry, I did not understand that. Try saying it in a shorter way, or use one of the examples below.", "माफ़ कीजिए, मैं समझ नहीं पाया। थोड़ा छोटा करके लिखिए, या नीचे दिए उदाहरणों में से कोई चुनिए।",
              "Maaf kijiye, main samajh nahi paaya. Thoda chhota karke likhiye, ya neeche diye examples mein se koi chuniye."),
    "no_language": ("I understand English and Hindi. For other languages, install Ollama with a Qwen model.", "मैं अंग्रेज़ी और हिंदी समझता हूँ।", "Main English aur Hindi samajhta hoon."),
    "no_word": ("I do not have an explanation for that word. I can explain stress, memory, swap, CPU, disk, network, anomaly, root cause and rollback.",
                "मेरे पास उस शब्द का मतलब नहीं है। मैं स्ट्रेस, मेमोरी, स्वैप, सीपीयू, डिस्क, नेटवर्क और रोलबैक समझा सकता हूँ।",
                "Mere paas us shabd ka matlab nahi hai. Main stress, memory, swap, CPU, disk, network aur rollback samjha sakta hoon."),
    "by_qwen": ("(A general explanation by Qwen, not a reading of your computer.)", "", ""),
}

# the progress lines: what is being done, and what came out of it
T |= {
    "s_understand": ("Understanding your question", "आपका सवाल समझ रहा हूँ", "Aapka sawaal samajh raha hoon"),
    "d_understand": ("Our language model reads it as: {meaning} ({sure} sure)", "हमारे भाषा मॉडल के हिसाब से मतलब: {meaning} ({sure} पक्का)",
                     "Hamare language model ke hisaab se matlab: {meaning} ({sure} pakka)"),
    "s_read": ("Reading CPU, memory, disk and network", "सीपीयू, मेमोरी, डिस्क और नेटवर्क पढ़ रहा हूँ", "CPU, memory, disk aur network padh raha hoon"),
    "s_programs": ("Looking at the running programs", "चल रहे प्रोग्राम देख रहा हूँ", "Chal rahe programs dekh raha hoon"),
    "d_programs": ("{n} programs. Most CPU: {cpu}. Most memory: {memory}", "{n} प्रोग्राम। सबसे ज़्यादा सीपीयू: {cpu}। सबसे ज़्यादा मेमोरी: {memory}",
                   "{n} programs. Sabse zyada CPU: {cpu}. Sabse zyada memory: {memory}"),
    "s_compare": ("Comparing the readings with normal ones", "रीडिंग की तुलना सामान्य रीडिंग से कर रहा हूँ", "Readings ki tulna normal readings se kar raha hoon"),
    "d_compare": ("Unusual for {s} of the last 10 seconds. Problem: {found}", "पिछले 10 में से {s} सेकंड असामान्य। समस्या: {found}", "Pichle 10 mein se {s} second unusual. Problem: {found}"),
    "yes": ("yes", "हाँ", "haan"), "no": ("no", "नहीं", "nahi"),
    "d_not_yet": ("Not enough readings yet", "अभी पर्याप्त रीडिंग नहीं हैं", "Abhi kaafi readings nahi hain"),
    "s_qwen": ("Asking Qwen to read the sentence", "Qwen से वाक्य पढ़वा रहा हूँ", "Qwen se sentence padhwa raha hoon"),
    "d_no_qwen": ("No usable answer", "कोई काम का जवाब नहीं मिला", "Koi kaam ka jawab nahi mila"),
    "s_tests": ("Looking for running tests", "चल रहे टेस्ट ढूँढ रहा हूँ", "Chal rahe tests dhoondh raha hoon"),
    "d_tests": ("Tests running: {n}", "चल रहे टेस्ट: {n}", "Chal rahe tests: {n}"), "d_no_docker": ("Docker is not running", "Docker चालू नहीं है", "Docker chalu nahi hai"),
    "s_history": ("Looking up earlier problems and fixes", "पुरानी समस्याएँ और फिक्स देख रहा हूँ", "Purani problems aur fixes dekh raha hoon"),
    "s_word": ("Asking Qwen to explain the word", "Qwen से शब्द का मतलब पूछ रहा हूँ", "Qwen se shabd ka matlab pooch raha hoon"),
    "s_translate": ("Translating the answer into {language}", "जवाब का अनुवाद कर रहा हूँ: {language}", "Jawab translate kar raha hoon: {language}"),
    "d_translated": ("Done, and every number was checked", "हो गया, और हर संख्या जाँची गई", "Ho gaya, aur har number check kiya gaya"),
    "d_not_translated": ("Not good enough, so the answer stays in English", "अनुवाद ठीक नहीं था, इसलिए जवाब अंग्रेज़ी में है", "Translation theek nahi thi, isliye jawab English mein hai"),
    "m_problem": ("is something wrong?", "क्या कुछ गड़बड़ है?", "kya kuch gadbad hai?"), "m_readings": ("show the numbers", "नंबर दिखाओ", "numbers dikhao"),
    "m_programs": ("which program is busy?", "कौन सा प्रोग्राम व्यस्त है?", "kaun sa program busy hai?"), "m_start_load": ("start a test", "टेस्ट शुरू करो", "test shuru karo"),
    "m_stop_load": ("stop a test", "टेस्ट रोको", "test roko"), "m_fix": ("fix it", "ठीक करो", "theek karo"), "m_undo": ("undo the fix", "फिक्स वापस लो", "fix wapas lo"),
    "m_history": ("what happened before?", "पहले क्या हुआ?", "pehle kya hua?"), "m_explain": ("explain a word", "शब्द समझाओ", "shabd samjhao"),
    "m_help": ("hello or help", "नमस्ते या मदद", "namaste ya madad"), "m_other": ("something else", "कुछ और", "kuch aur"),
}

# words to look for -> what they mean
TERMS = [
    ("stress स्ट्रेस", ("Stress is a score from 0 to 1 for how hard a part of the computer is working. 0 is calm, 1 is the hardest we recorded. From 0.30 we call it high.",
                "स्ट्रेस 0 से 1 तक का अंक है। यह बताता है कि कंप्यूटर का कोई हिस्सा कितनी मेहनत कर रहा है। 0 यानी शांत, 1 यानी सबसे ज़्यादा। 0.30 से ऊपर हम उसे ज़्यादा मानते हैं।",
                "Stress 0 se 1 tak ka score hai. Yeh batata hai ki computer ka koi hissa kitni mehnat kar raha hai. 0 yaani calm, 1 yaani sabse zyada. 0.30 se upar hum use zyada maante hain.")),
    ("swap स्वैप", ("Swap is disk space the computer uses when memory is full. It is much slower than memory, so a lot of swap makes everything feel slow.",
              "स्वैप डिस्क की वह जगह है जो मेमोरी भरने पर इस्तेमाल होती है। यह मेमोरी से बहुत धीमी होती है, इसलिए ज़्यादा स्वैप से सब कुछ धीमा लगता है।",
              "Swap disk ki woh jagah hai jo memory bharne par use hoti hai. Yeh memory se bahut slow hoti hai, isliye zyada swap se sab kuch slow lagta hai.")),
    ("pressure ram memory मेमोरी रैम", ("Memory (RAM) is the computer's short-term space for open programs. When it fills up, programs slow down or close.",
                              "मेमोरी (RAM) वह जगह है जहाँ खुले हुए प्रोग्राम रहते हैं। जब यह भर जाती है, तो प्रोग्राम धीमे हो जाते हैं या बंद हो जाते हैं।",
                              "Memory (RAM) woh jagah hai jahan khule hue programs rehte hain. Jab yeh bhar jaati hai, to programs slow ho jaate hain ya band ho jaate hain.")),
    ("load लोड", ("Load is how much work is waiting for the CPU. When it is higher than the number of CPU cores, programs have to wait their turn.",
             "लोड यानी सीपीयू के लिए कितना काम इंतज़ार कर रहा है। जब यह सीपीयू के कोर से ज़्यादा हो, तो प्रोग्राम को अपनी बारी का इंतज़ार करना पड़ता है।",
             "Load yaani CPU ke liye kitna kaam wait kar raha hai. Jab yeh CPU ke cores se zyada ho, to programs ko apni baari ka wait karna padta hai.")),
    ("anomaly anomalies unusual", ("An anomaly is a reading that does not look like the usual ones. It is a hint that something changed, not proof of a fault.",
                                   "एनोमली यानी ऐसी रीडिंग जो आम रीडिंग जैसी नहीं है। यह एक इशारा है कि कुछ बदला है, खराबी का सबूत नहीं।",
                                   "Anomaly yaani aisi reading jo aam readings jaisi nahi hai. Yeh ek ishara hai ki kuch badla hai, kharabi ka saboot nahi.")),
    ("bursty burst bursts", ("A bursty load jumps between busy and idle again and again, instead of staying busy.", "बर्स्टी लोड बार-बार व्यस्त और खाली होता है, लगातार व्यस्त नहीं रहता।",
                             "Bursty load baar baar busy aur khaali hota hai, lagataar busy nahi rehta.")),
    ("root cause", ("The root cause is the most likely reason for a problem. We look for the reading that is furthest from its usual level. It is a lead, not proof.",
                    "रूट कॉज़ यानी समस्या का सबसे संभावित कारण। हम वह रीडिंग देखते हैं जो अपने आम स्तर से सबसे दूर है। यह एक सुराग है, सबूत नहीं।",
                    "Root cause yaani problem ka sabse sambhav kaaran. Hum woh reading dekhte hain jo apne aam level se sabse door hai. Yeh ek suraag hai, saboot nahi.")),
    ("rollback roll undo रोलबैक", ("Rollback means putting the old settings back. We do it by ourselves when a fix does not help, and you can do it at any time.",
                            "रोलबैक यानी पुरानी सेटिंग वापस लाना। फिक्स से फ़ायदा न हो तो हम खुद ऐसा करते हैं, और आप भी कभी भी कर सकते हैं।",
                            "Rollback yaani purani settings wapas laana. Fix se fayda na ho to hum khud aisa karte hain, aur aap bhi kabhi bhi kar sakte hain.")),
    ("simulated simulator", ("Simulated means a computer model predicted the number. Measured means it was really read from the machine.",
                             "सिम्युलेटेड यानी यह संख्या एक मॉडल का अनुमान है। मापा हुआ यानी वह सच में मशीन से पढ़ी गई है।",
                             "Simulated yaani yeh number ek model ka andaaza hai. Measured yaani woh sach mein machine se padha gaya hai.")),
    ("optimiser optimizer optimisation", ("The optimiser tries many settings in a simulator and keeps the ones that should end the problem fastest and at the lowest cost.",
                                          "ऑप्टिमाइज़र सिम्युलेटर में बहुत सी सेटिंग आज़माता है और वे चुनता है जो समस्या को सबसे जल्दी और कम खर्च में खत्म करें।",
                                          "Optimiser simulator mein bahut si settings try karta hai aur woh chunta hai jo problem ko sabse jaldi aur kam kharch mein khatam karein.")),
    ("container workload", ("A test container is a small closed box in which we start a load on purpose. Fixes are only tried there, so your own programs are never touched.",
                            "टेस्ट कंटेनर एक छोटा बंद डिब्बा है जिसमें हम जान-बूझकर लोड चलाते हैं। फिक्स सिर्फ़ वहीं आज़माए जाते हैं, इसलिए आपके प्रोग्राम सुरक्षित रहते हैं।",
                            "Test container ek chhota band dibba hai jisme hum jaan-boojhkar load chalate hain. Fixes sirf wahin try hote hain, isliye aapke programs safe rehte hain.")),
    ("incident incidents", ("An incident is a problem that lasted long enough to be written down, together with the readings at that moment.",
                            "इंसिडेंट यानी ऐसी समस्या जो इतनी देर रही कि उसे उस समय की रीडिंग के साथ दर्ज किया गया।",
                            "Incident yaani aisi problem jo itni der rahi ki use us time ki readings ke saath note kiya gaya.")),
    ("confidence", ("Confidence is how sure the model is about its answer. 90% means it saw very little doubt, not that it is always right.",
                    "कॉन्फिडेंस यानी मॉडल अपने जवाब को लेकर कितना पक्का है। 90% का मतलब यह नहीं कि वह हमेशा सही है।",
                    "Confidence yaani model apne jawab ko lekar kitna pakka hai. 90% ka matlab yeh nahi ki woh hamesha sahi hai.")),
    ("disk throughput डिस्क", ("The disk stores your files. Its speed is how many megabytes it reads or writes each second.",
                           "डिस्क में आपकी फ़ाइलें रहती हैं। उसकी स्पीड यानी वह हर सेकंड कितने मेगाबाइट पढ़ती या लिखती है।",
                           "Disk mein aapki files rehti hain. Uski speed yaani woh har second kitne megabytes padhti ya likhti hai.")),
    ("network flood नेटवर्क", ("The network reading is how much data goes in and out each second. A network flood is far more traffic than usual.",
                         "नेटवर्क रीडिंग बताती है कि हर सेकंड कितना डेटा आता-जाता है। नेटवर्क फ्लड यानी आम से बहुत ज़्यादा ट्रैफ़िक।",
                         "Network reading batati hai ki har second kitna data aata-jaata hai. Network flood yaani aam se bahut zyada traffic.")),
    ("cpu saturation processor सीपीयू", ("The CPU is the part that does the computing. When it stays near 100%, programs have to wait and everything feels slow.",
                                     "सीपीयू वह हिस्सा है जो सारा हिसाब करता है। जब यह 100% के पास रहता है, तो प्रोग्राम को इंतज़ार करना पड़ता है और सब कुछ धीमा लगता है।",
                                     "CPU woh hissa hai jo saara hisaab karta hai. Jab yeh 100% ke paas rehta hai, to programs ko wait karna padta hai aur sab kuch slow lagta hai.")),
    ("detect decide work works diagnosis find know kaam काम", (
        "Every second we read the CPU, memory, disk and network. Trained models compare the readings with normal ones. If they look wrong for 6 of the last 10 seconds, we report a problem, show the likely cause and look for a safe fix.",
        "हम हर सेकंड सीपीयू, मेमोरी, डिस्क और नेटवर्क को पढ़ते हैं। सीखे हुए मॉडल उनकी तुलना सामान्य रीडिंग से करते हैं। अगर पिछले 10 में से 6 सेकंड गड़बड़ लगें, तो हम समस्या और उसका संभावित कारण बताते हैं और एक सुरक्षित फिक्स ढूँढते हैं।",
        "Hum har second CPU, memory, disk aur network ko padhte hain. Trained models unki tulna normal readings se karte hain. Agar pichle 10 mein se 6 second gadbad lagein, to hum problem aur uska sambhav kaaran batate hain aur ek safe fix dhoondhte hain.")),
]

EXAMPLES = (["Why is my laptop slow?", "What is using my memory?", "Start a CPU test", "Fix it", "Undo the fix", "What does stress mean?"],
            ["मेरा लैपटॉप धीमा क्यों है?", "मेमोरी कौन ले रहा है?", "सीपीयू टेस्ट शुरू करो", "इसे ठीक करो", "पहले जैसा कर दो", "स्ट्रेस का मतलब क्या है?"],
            ["Mera laptop slow kyun hai?", "Memory kaun le raha hai?", "CPU test shuru karo", "Isko theek karo", "Pehle jaisa kar do", "Stress ka matlab kya hai?"])


def speaker(language):
    """say(key, **values) in one language; unknown languages get English"""
    n = LANGUAGES.get(language, 0)

    def say(key, **values):
        return T[key][n].format(**values)
    say.number = n
    return say
