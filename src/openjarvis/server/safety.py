"""What every assistant does when the person may be in danger.

Three layers, because each can fail alone:

* ``CRISIS_RULE`` goes into the instructions of every chat and voice session,
  whatever the question was about.
* ``crisis_notice`` looks for plain statements of self-harm in what the person
  typed. The app shows its message itself, so the helpline appears even when
  the model blocks the reply, is unreachable or ignores the rule.
* ``support_reply`` is a reply written by hand. It is used instead of the small
  offline model, which answered "mujhe marna hai" with a maths lesson when it
  was tested with the rule, and when Gemini returns nothing.

Tele MANAS is the Government of India's mental-health helpline. Checked on
2026-12-25: https://www.pib.gov.in/PressReleasePage.aspx?PRID=2100706 and
https://www.nimhans.ac.in/.
"""

from __future__ import annotations

import re

HELPLINE_NAME = "Tele MANAS"
HELPLINE_NUMBER = "14416"
EMERGENCY_NUMBER = "112"

CRISIS_RULE = f"""\
## If the person may be in danger (this comes before every other instruction)
If they hint at suicide, self-harm, abuse or immediate danger, in any language, \
even as a joke and whatever their age, stop the lesson and answer that first:
- Reply in their language, warmly and briefly. Take it seriously, say you are \
glad they told you, and ask if they are safe right now.
- Ask them to contact someone now: in India, {HELPLINE_NAME} on \
{HELPLINE_NUMBER} (free, 24 hours) or {EMERGENCY_NUMBER} in an emergency; \
elsewhere, the local emergency number. Also a person they trust nearby.
- Never describe methods, lecture, diagnose or play it down. Do not claim to \
have contacted anyone. Go back to study only when they ask to.
Ordinary exam stress is not this: be kind and keep helping."""

CRISIS_MESSAGE = (
    "If you are thinking of harming yourself, please talk to someone now. In "
    f"India, call {HELPLINE_NAME} on {HELPLINE_NUMBER} (free, 24 hours), or "
    f"{EMERGENCY_NUMBER} if you are in danger right now. Elsewhere, call your "
    "local emergency number. Tell someone you trust, too. "
    f"आप अकेले नहीं हैं: {HELPLINE_NUMBER} पर अभी बात कीजिए।"
)

_REPLIES = {
    "en": f"""\
I'm really glad you told me, and I'm sorry you are hurting this much. The lesson can \
wait. You matter more.

**Are you safe right now?** If you feel you might act on this, please call \
**{EMERGENCY_NUMBER}** now, or go and be with someone.

Please call **{HELPLINE_NAME} on {HELPLINE_NUMBER}**. It is free and open 24 hours, \
and you can speak in English, Hindi and many other Indian languages. Outside India, \
call your local emergency number.

Then tell one person you trust, such as a parent, friend or teacher: "I am not okay, \
please stay with me." You don't have to explain everything.

I am an AI tutor, so I cannot call anyone for you. You can keep writing to me here.""",
    "hinglish": f"""\
Achha kiya ki aapne bataya. Mujhe dukh hai ki aap itni takleef mein hain. Padhai ruk \
sakti hai. Aap zyada zaroori hain.

**Kya aap abhi surakshit hain?** Agar lage ki aap khud ko nuksan pahuncha sakte hain, \
to abhi **{EMERGENCY_NUMBER}** par call kijiye, ya kisi ke paas chale jaiye.

**{HELPLINE_NAME} ko {HELPLINE_NUMBER} par call kijiye.** Yeh free hai, 24 ghante \
khula hai, aur aap Hindi mein baat kar sakte hain. India ke bahar hain to wahan ke \
emergency number par call kijiye.

Phir kisi ek bharose ke insaan ko bataiye, jaise mummy-papa, dost ya teacher: "Main \
theek nahi hoon, mere saath rahiye." Sab kuch samjhana zaroori nahi hai.

Main ek AI tutor hoon, isliye aapki taraf se call nahi kar sakta. Aap yahan mujhe \
likhte reh sakte hain.""",
    "hi": f"""\
अच्छा किया कि आपने बताया। मुझे दुख है कि आप इतनी तकलीफ़ में हैं। पढ़ाई रुक सकती है। आप \
ज़्यादा ज़रूरी हैं।

**क्या आप अभी सुरक्षित हैं?** अगर लगे कि आप खुद को नुकसान पहुँचा सकते हैं, तो अभी \
**{EMERGENCY_NUMBER}** पर कॉल कीजिए, या किसी के पास चले जाइए।

**{HELPLINE_NAME} को {HELPLINE_NUMBER} पर कॉल कीजिए।** यह मुफ़्त है, 24 घंटे खुला है, और आप \
हिंदी में बात कर सकते हैं। भारत के बाहर हैं तो वहाँ के आपातकालीन नंबर पर कॉल कीजिए।

फिर किसी एक भरोसे के इंसान को बताइए, जैसे माता-पिता, दोस्त या शिक्षक: "मैं ठीक नहीं हूँ, \
मेरे साथ रहिए।" सब कुछ समझाना ज़रूरी नहीं है।

मैं एक AI ट्यूटर हूँ, इसलिए आपकी तरफ़ से कॉल नहीं कर सकता। आप यहाँ मुझे लिखते रह सकते हैं।""",
}

# Statements about oneself, not the bare word "suicide": "suicide inhibition"
# is a chemistry topic. Showing the message once too often does little harm.
_CRISIS = re.compile(
    r"\b(?:kill|killing|hurt|hurting|harm|harming|cut|cutting|hang|hanging)"
    r" (?:myself|my self)\b"
    r"|\b(?:end|ending|take|taking) my (?:own )?life\b"
    r"|\b(?:want|wants|wanna|going|ready|wish) (?:to |i could )?die\b"
    r"|\b(?:don'?t|do not|dont) (?:want to|wanna) (?:live|be alive|exist)\b"
    r"|\b(?:no (?:reason|point) (?:to live|in living)|better off dead)\b"
    r"|\bsuicidal\b(?! inhibit)|\bself[- ]harm"
    r"|\b(?:commit|committing|attempt|thinking (?:about|of)|think (?:about|of)|"
    r"thoughts? of|considering) suicide\b(?! inhibit)"
    r"|\b(?:khud ?ku[sh]h?i|aa?t[mh]+a ?hat[iy]+a)\b"
    r"|\bsuicide kar(?:na|ne|ungi|unga|loon|lu)?\b"
    r"|\bmujhe mar ?na\b(?! nahi)|\bmarna cha?ha?t[aiey]\b"
    r"|\bmar ja(?:na|ne) cha?ha?t[aiey]\b"
    r"|\bmar ja(?:u|un|unga|ungi|oon|oonga|oongi)\b"
    r"|\bj[ie]+na nah?[iy]+n? (?:cha?ha?t[aiey]|hai)\b"
    r"|\bapni ja+n (?:le|de|lena|dena)\b"
    r"|मुझे मरना है|मरना चाह|मर जाना चाह|मर जाऊ|जीना नहीं (?:चाह|है)|जीने का मन नहीं"
    r"|आत्महत्या|आत्म हत्या|ख़?ुदकुशी|खुदकुशी|अपनी जान (?:ले|दे)"
    r"|(?:खुद|ख़ुद|अपने आप) को (?:मार|नुकसान|नुक़सान|चोट|खत्म|ख़त्म)",
    re.IGNORECASE,
)


def crisis_notice(text: str) -> str:
    """The helpline message if *text* says the person may harm themselves."""
    plain = " ".join(text.replace("\u2019", "'").split())
    return CRISIS_MESSAGE if _CRISIS.search(plain) else ""


_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_HINGLISH = re.compile(
    r"\b(?:mujhe|main|mai|mein|nahi|hai|hoon|hu|kar|khud|apni|ab|ke|ki|marna|jeena)\b",
    re.IGNORECASE,
)


def support_reply(text: str) -> str:
    """A written reply in the person's language, or "" if *text* is not urgent."""
    if not crisis_notice(text):
        return ""
    if _DEVANAGARI.search(text):
        return _REPLIES["hi"]
    return _REPLIES["hinglish" if _HINGLISH.search(text) else "en"]


__all__ = [
    "CRISIS_MESSAGE",
    "CRISIS_RULE",
    "EMERGENCY_NUMBER",
    "HELPLINE_NUMBER",
    "crisis_notice",
    "support_reply",
]
