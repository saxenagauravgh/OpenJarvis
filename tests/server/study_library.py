# ruff: noqa: E501 — the questions read better on one line each
"""A small library and 60 questions, to measure Study Material search.

The English books are the tutor's own notes, one topic to a chapter, with its
key terms on the first page as textbooks have. The Hindi one was written for this
test. Each question names
the chapters that answer it.
"""

from __future__ import annotations

from openjarvis.server import tutor_knowledge as tk

PAGE_CHARS = 1500

HINDI = {
    "गति के नियम": "न्यूटन का पहला नियम बताता है कि यदि कोई बाह्य बल न लगे तो वस्तु अपनी विराम अवस्था या एकसमान गति में बनी रहती है। इसे जड़त्व का नियम कहते हैं। दूसरे नियम के अनुसार संवेग परिवर्तन की दर लगाए गए बल के बराबर होती है, अर्थात F = ma। तीसरा नियम: प्रत्येक क्रिया की बराबर और विपरीत प्रतिक्रिया होती है।",
    "घर्षण": "जब एक सतह दूसरी सतह पर फिसलती है तो उनके बीच घर्षण बल लगता है, जो आपेक्षिक गति का विरोध करता है। स्थैतिक घर्षण का अधिकतम मान अभिलंब प्रतिक्रिया के समानुपाती होता है। गतिज घर्षण स्थैतिक घर्षण से कुछ कम होता है। सड़क पर चलना घर्षण के कारण ही संभव है।",
    "कार्य और ऊर्जा": "बल और बल की दिशा में विस्थापन के गुणनफल को कार्य कहते हैं। कार्य-ऊर्जा प्रमेय के अनुसार वस्तु पर किया गया कुल कार्य उसकी गतिज ऊर्जा में परिवर्तन के बराबर होता है। संरक्षी बलों के लिए यांत्रिक ऊर्जा संरक्षित रहती है।",
    "गुरुत्वाकर्षण": "ब्रह्मांड का प्रत्येक कण दूसरे कण को आकर्षित करता है। यह गुरुत्वाकर्षण बल द्रव्यमानों के गुणनफल के समानुपाती और दूरी के वर्ग के व्युत्क्रमानुपाती होता है। पृथ्वी से पलायन वेग लगभग 11.2 किमी प्रति सेकंड है। ग्रहों की गति केप्लर के नियमों से समझी जाती है।",
    "तरंगें": "तरंग विक्षोभ है जो माध्यम में ऊर्जा ले जाता है, पदार्थ नहीं। अनुदैर्ध्य तरंगों में कण तरंग की दिशा में दोलन करते हैं, जैसे ध्वनि। अनुप्रस्थ तरंगों में कण लंबवत दोलन करते हैं। वेग = आवृत्ति × तरंगदैर्ध्य।",
    "विद्युत धारा": "किसी चालक से प्रति सेकंड बहने वाले आवेश को विद्युत धारा कहते हैं। ओम के नियम के अनुसार नियत ताप पर चालक में बहने वाली धारा विभवांतर के समानुपाती होती है। प्रतिरोध चालक की लंबाई के साथ बढ़ता है और अनुप्रस्थ काट के साथ घटता है।",
    "परमाणु की संरचना": "बोर के मॉडल में इलेक्ट्रॉन नाभिक के चारों ओर निश्चित कक्षाओं में घूमते हैं। कक्षा में रहते हुए इलेक्ट्रॉन ऊर्जा नहीं खोता। चार क्वांटम संख्याएँ इलेक्ट्रॉन का पता बताती हैं। पाउली के अपवर्जन नियम के अनुसार दो इलेक्ट्रॉनों की चारों क्वांटम संख्याएँ समान नहीं हो सकतीं।",
    "रासायनिक आबंधन": "परमाणु अपना अष्टक पूरा करने के लिए आबंध बनाते हैं। इलेक्ट्रॉन के स्थानांतरण से आयनिक आबंध और साझेदारी से सहसंयोजक आबंध बनता है। संकरण से अणु की आकृति समझ में आती है: मीथेन में sp3 संकरण और चतुष्फलकीय आकृति होती है।",
    "रासायनिक साम्य": "उत्क्रमणीय अभिक्रिया में जब अग्र और पश्च अभिक्रिया की दर समान हो जाती है तो साम्य स्थापित होता है। ले शातेलिए के सिद्धांत के अनुसार ताप, दाब या सांद्रता बदलने पर साम्य उस दिशा में खिसकता है जो परिवर्तन के प्रभाव को कम करे।",
    "अम्ल और क्षार": "अम्ल नीले लिटमस को लाल करते हैं और जल में हाइड्रोजन आयन देते हैं। क्षार लाल लिटमस को नीला करते हैं। अम्ल और क्षार की अभिक्रिया से लवण और जल बनते हैं, इसे उदासीनीकरण कहते हैं। pH 7 से कम हो तो विलयन अम्लीय होता है।",
    "द्विघात समीकरण": "ax² + bx + c = 0 को द्विघात समीकरण कहते हैं। इसके मूल श्रीधराचार्य सूत्र से निकलते हैं। विविक्तकर b² − 4ac धनात्मक हो तो मूल वास्तविक और भिन्न, शून्य हो तो बराबर, और ऋणात्मक हो तो सम्मिश्र होते हैं।",
    "प्रायिकता": "किसी घटना की प्रायिकता अनुकूल परिणामों और कुल परिणामों का अनुपात है। इसका मान 0 और 1 के बीच होता है। दो सिक्के उछालने पर दोनों चित आने की प्रायिकता 1/4 है। बेज प्रमेय सप्रतिबंध प्रायिकता से जुड़ी है।",
}

# (question, chapters that answer it)
QUESTIONS = (
    # English
    (
        "How do I draw a free body diagram for a block on a rough incline?",
        {"Laws of Motion and Friction", "घर्षण"},
    ),
    ("What is the work energy theorem?", {"Work, Energy and Power", "कार्य और ऊर्जा"}),
    (
        "Derive the escape velocity from the Earth's surface",
        {"Gravitation", "गुरुत्वाकर्षण"},
    ),
    ("moment of inertia of a rolling solid sphere", {"Rotational Motion"}),
    (
        "Why does Bernoulli's equation give lift?",
        {"Fluid Mechanics and Surface Tension"},
    ),
    (
        "How does a transformer change AC voltage?",
        {"Alternating Current", "Electromagnetic Induction"},
    ),
    ("Explain Young's double slit fringe width", {"Wave Optics"}),
    ("What is Le Chatelier's principle?", {"Chemical Equilibrium"}),
    ("How do I find the pH of a buffer solution?", {"Ionic Equilibrium"}),
    ("When does SN1 beat SN2?", {"Haloalkanes and Haloarenes"}),
    (
        "Why are transition metal ions coloured?",
        {"d- and f-Block Elements", "Coordination Compounds"},
    ),
    (
        "integration by parts rule",
        {"Indefinite integrals", "Definite integrals and area"},
    ),
    (
        "How many ways can 5 people sit around a round table?",
        {"Permutations and combinations"},
    ),
    (
        "Find the shortest distance between two skew lines",
        {"Three dimensional geometry"},
    ),
    # Hinglish
    (
        "gharshan kya hota hai aur kyu lagta hai",
        {"Laws of Motion and Friction", "घर्षण"},
    ),
    ("newton ka dusra niyam samjhao", {"Laws of Motion and Friction", "गति के नियम"}),
    ("escape velocity kaise nikalte hain", {"Gravitation", "गुरुत्वाकर्षण"}),
    ("projectile ki maximum height ka formula batao", {"Kinematics"}),
    ("capacitor me energy kitni store hoti hai", {"Capacitance"}),
    (
        "lens formula aur sign convention samjha do",
        {"Ray Optics", "Human Eye and Optical Instruments"},
    ),
    (
        "photoelectric effect me work function kya hai",
        {"Dual Nature of Radiation and Matter"},
    ),
    (
        "mole concept me limiting reagent kaise pata karein",
        {"Mole Concept and Stoichiometry"},
    ),
    (
        "hybridisation kaise nikale",
        {"Chemical Bonding and Molecular Structure", "रासायनिक आबंधन"},
    ),
    ("rate constant aur half life ka relation", {"Chemical Kinetics"}),
    (
        "dwighat samikaran ke root kaise nikale",
        {"Quadratic equations", "द्विघात समीकरण"},
    ),
    ("prayikta ka bayes theorem samjhao", {"Probability", "प्रायिकता"}),
    ("matrix ka inverse kaise nikalte hain", {"Matrices and determinants"}),
    # Hindi
    ("घर्षण बल क्या है?", {"Laws of Motion and Friction", "घर्षण"}),
    ("जड़त्व आघूर्ण किसे कहते हैं?", {"Rotational Motion"}),
    ("पलायन वेग का मान कितना है?", {"Gravitation", "गुरुत्वाकर्षण"}),
    ("ओम का नियम समझाइए", {"Current Electricity", "विद्युत धारा"}),
    ("प्रकाश का अपवर्तन कैसे होता है?", {"Ray Optics", "Human Eye and Optical Instruments"}),
    ("सरल आवर्त गति में ऊर्जा कैसे बदलती है?", {"Oscillations and Simple Harmonic Motion"}),
    ("विद्युत चुंबकीय प्रेरण में लेंज का नियम", {"Electromagnetic Induction"}),
    ("रासायनिक साम्य पर दाब का प्रभाव", {"Chemical Equilibrium", "रासायनिक साम्य"}),
    (
        "अम्ल और क्षार की अभिक्रिया से क्या बनता है?",
        {"Acids, Bases and Salts", "अम्ल और क्षार"},
    ),
    ("आवर्त सारणी में परमाणु त्रिज्या कैसे बदलती है?", {"Periodic Table and Periodicity"}),
    ("अवकलन का श्रृंखला नियम बताइए", {"Differentiation"}),
    ("समांतर श्रेणी के n पदों का योग", {"Sequences and series"}),
    ("दो सदिशों का सदिश गुणनफल", {"Vectors"}),
)

# Written before the search was tuned on the questions above, and not used for it.
UNSEEN = (
    (
        "What is the difference between elastic and inelastic collisions?",
        {"Centre of Mass, Momentum and Collisions"},
    ),
    ("Why does a satellite not fall down?", {"Gravitation", "गुरुत्वाकर्षण"}),
    ("Carnot engine efficiency", {"Thermodynamics"}),
    ("How do beats form between two tuning forks?", {"Waves and Sound"}),
    (
        "force on a charged particle in a magnetic field",
        {"Moving Charges and Magnetism"},
    ),
    ("Why is aniline less basic than ammonia?", {"Amines and Diazonium Salts"}),
    ("Nernst equation for cell potential", {"Electrochemistry"}),
    ("stokes law terminal velocity kya hai", {"Fluid Mechanics and Surface Tension"}),
    ("logic gates ki truth table batao", {"Semiconductor Electronics"}),
    ("raoult ka niyam kya kehta hai", {"Solutions and Colligative Properties"}),
    ("markovnikov rule example ke saath samjhao", {"Hydrocarbons"}),
    ("oxidation number kaise nikalte hain", {"Redox Reactions"}),
    ("parabola ka focus aur directrix", {"Conic sections"}),
    (
        "samveg sanrakshan ka niyam",
        {
            "Centre of Mass, Momentum and Collisions",
            "Laws of Motion and Friction",
            "गति के नियम",
        },
    ),
    (
        "ऊष्मागतिकी का पहला नियम क्या है?",
        {"Thermodynamics", "Thermodynamics and Thermochemistry"},
    ),
    ("संधारित्र की धारिता किस पर निर्भर करती है?", {"Capacitance"}),
    ("रेडियोधर्मी क्षय और अर्ध आयु", {"Atoms and Nuclei", "Chemical Kinetics"}),
    (
        "समाकलन से क्षेत्रफल कैसे निकालते हैं?",
        {"Definite integrals and area", "Indefinite integrals"},
    ),
    (
        "बोर मॉडल में इलेक्ट्रॉन की कक्षाएँ",
        {"Atomic Structure", "Atoms and Nuclei", "परमाणु की संरचना"},
    ),
    ("वृत्त का समीकरण और केंद्र", {"Circles"}),
)


def books() -> dict[str, list[tuple[str, str]]]:
    """Each book's pages in order, as ``(chapter, text)``."""
    library: dict[str, list[tuple[str, str]]] = {}
    for section in tk.load_sections():
        if section.subject == "pedagogy":
            continue
        pages = library.setdefault(f"{section.subject.title()} Guide.pdf", [])
        page = f"{section.title}\nKey terms: {', '.join(section.keywords)}"
        for line in section.body.split("\n"):
            if len(page) + len(line) > PAGE_CHARS:
                pages.append((section.title, page))
                page = ""
            page = f"{page}\n{line}".strip()
        pages.append((section.title, page))
    library["Vigyan Hindi.pdf"] = [(t, f"{t}\n\n{body}") for t, body in HINDI.items()]
    return library
