"""Robot speech: English text to the sounds of the SSI-263, the speech chip of some Mockingboards.

  text -> words (numbers and abbreviations spelled out) -> phones (the ARPABET names used by pronouncing
  dictionaries, with a stress mark on vowels) -> the chip's sounds, each with a length, a pitch and a loudness.

The pronunciation rules and the list of exceptions are a2kit's own.
runtime/say.s plays the result on the Apple II: 5 bytes a sound, about 100 bytes a second.
"""
import os
import re
import sys
import unicodedata

# ---- words ----

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDINAL = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
# Before a name or a number, where the full stop ends nothing; and those that can end a sentence
ABBREVIATIONS = {"mr": "mister", "mrs": "missus", "ms": "miz", "dr": "doctor", "st": "saint", "vs": "versus", "prof": "professor"}
AT_END = {"etc": "et cetera", "jr": "junior", "sr": "senior", "inc": "incorporated"}
UNITS = {"kb": "kilobytes", "mb": "megabytes", "gb": "gigabytes", "hz": "hertz", "khz": "kilohertz", "mhz": "megahertz"}
SYMBOLS = {"&": " and ", "%": " percent ", "+": " plus ", "=": " equals ", "@": " at ", "/": " slash ", "#": " number ",
           "*": " star ", "][": " two "}
LETTERS = {"a": "EY1", "b": "B IY1", "c": "S IY1", "d": "D IY1", "e": "IY1", "f": "EH1 F", "g": "JH IY1", "h": "EY1 CH",
           "i": "AY1", "j": "JH EY1", "k": "K EY1", "l": "EH1 L", "m": "EH1 M", "n": "EH1 N", "o": "OW1", "p": "P IY1",
           "q": "K Y UW1", "r": "AA1 R", "s": "EH1 S", "t": "T IY1", "u": "Y UW1", "v": "V IY1",
           "w": "D AH1 B AH0 L Y UW0", "x": "EH1 K S", "y": "W AY1", "z": "Z IY1"}


def number_words(n):
    """A whole number in words."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (" " + ONES[n % 10] if n % 10 else "")
    for size, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            return number_words(n // size) + " " + name + (" " + number_words(n % size) if n % size else "")


def spoken_number(text):
    digits = text.replace(",", "")
    if len(digits) > 12 or (digits[0] == "0" and len(digits) > 1 and "." not in digits):
        return " ".join(ONES[int(c)] for c in digits if c != ".")
    whole, _, part = digits.partition(".")
    if len(whole) == 4 and not part and "," not in text and 1100 <= int(whole) < 2000 and int(whole) % 100 >= 10:
        return number_words(int(whole[:2])) + " " + number_words(int(whole[2:]))     # a year
    said = number_words(int(whole or "0"))
    return said + " point " + " ".join(ONES[int(c)] for c in part) if part else said


def ordinal(text):
    words = number_words(int(text)).split()
    last = words[-1]
    words[-1] = ORDINAL.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return " ".join(words)


SPELL = "\x01"                                     # between letters that are said one by one: p.m., U.S.A.


def money(m):
    """$3.50, $1, $5 million, $5m"""
    whole, cents, size = m[1].replace(",", ""), m[2], m[3] or m[4]
    size = {"k": "thousand", "m": "million", "b": "billion", "bn": "billion"}.get(size.lower(), size) if size else ""
    if size:
        return "%s %s dollars" % (spoken_number(whole + (cents or "")), size)
    said = "%s dollar%s" % (spoken_number(whole), "" if int(whole) == 1 else "s")
    cents = int((cents or ".0")[1:].ljust(2, "0")[:2])
    return said + (" and %s cent%s" % (number_words(cents), "" if cents == 1 else "s") if cents else "")


def phrases(text):
    """The text as [(words, how it ends)]: '.', '?', '!' or ',' for a shorter stop."""
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u2014", ", ").replace("\u2013", ", ").replace("\u2026", "... ")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    capitals = text.isupper()                           # all of it: then capitals don't mean initials
    if capitals:
        text = text.lower()
    text = re.sub(r"\b((?:[A-Za-z]\.){2,})(\s+[A-Z]|\s*$)?", lambda m: SPELL.join(m[1].upper().strip(".").split("."))
                  + (". " + m[2].strip() if m[2] is not None and len(m[1]) < 5 else " " + (m[2] or "").strip()), text)     # p.m., U.S.A.
    text = re.sub(r"\$(\d+(?:,\d{3})*)(\.\d+)?(?:\s+(thousand|million|billion|trillion)\b|(k|m|bn?)\b(?![&-]))?", lambda m: money(m) + " ", text, flags=re.I)
    for symbol, said in SYMBOLS.items():
        text = text.replace(symbol, said)
    text = re.sub(r"\b[Nn]o\.\s*(?=\d)", "number ", text)
    text = re.sub(r"(\d+(?:,\d{3})*)(st|nd|rd|th)\b", lambda m: ordinal(m[1].replace(",", "")), text)
    text = re.sub(r"(\d)\s?(%s)\b" % "|".join(UNITS), lambda m: m[1] + " " + UNITS[m[2].lower()], text, flags=re.I)
    text = re.sub(r"\d+(?:,\d{3})*(?:\.\d+)?", lambda m: " " + spoken_number(m[0]) + " ", text)
    text = re.sub(r"\b(%s)\.(?=\s+\w)" % "|".join(ABBREVIATIONS), lambda m: ABBREVIATIONS[m[1].lower()], text, flags=re.I)
    text = re.sub(r"\b(%s)\.(\s+[a-z]|[,;:])?" % "|".join(AT_END), lambda m: AT_END[m[1].lower()] + (m[2] or "."), text, flags=re.I)
    text = re.sub(r"(?<=\w)\.(?=[A-Za-z])", " dot ", text)         # boot.dsk, example.com
    out, words = [], []
    for token in re.findall(r"[A-Za-z]+(?:['\x01][A-Za-z]+)*|[.?!]+|[,;:()\"]|--+", text):
        if token[0].isalpha():
            words.append(token)
        elif words:
            out.append((words, token[0] if token[0] in ".?!" else ","))
            words = []
    if words:
        out.append((words, "."))
    return out


# ---- pronunciation ----

EXCEPTIONS = {}
for line in """
a AH0|an AE0 N|and AE0 N D|any EH1 N IY0|are AA1 R|aren't AA1 R N T|as AE1 Z|at AE1 T
again AH0 G EH1 N|against AH0 G EH1 N S T|answer AE1 N S ER0|another AH0 N AH1 DH ER0|about AH0 B AW1 T|above AH0 B AH1 V
be B IY1|been B IH1 N|expert EH1 K S P ER0 T|extra EH1 K S T R AH0|excellent EH1 K S AH0 L AH0 N T|exercise EH1 K S ER0 S AY2 Z|assume AH0 S UW1 M|final F AY1 N AH0 L
private P R AY1 V AH0 T|column K AA1 L AH0 M|event IH0 V EH1 N T|offset AO1 F S EH2 T|temporary T EH1 M P ER0 EH2 R IY0|relative R EH1 L AH0 T IH0 V
reference R EH1 F R AH0 N S|prefer P R IH0 F ER1|refer R IH0 F ER1|resource R IY1 S AO2 R S|replace R IH0 P L EY1 S|password P AE1 S W ER2 D|therefore DH EH1 R F AO2 R
useful Y UW1 S F AH0 L|archive AA1 R K AY2 V|info IH1 N F OW0|filename F AY1 L N EY2 M|apply AH0 P L AY1|supply S AH0 P L AY1|reply R IH0 P L AY1|prefix P R IY1 F IH0 K S
exist IH0 G Z IH1 S T|release R IH0 L IY1 S|usage Y UW1 S IH0 JH|configuration K AH0 N F IH2 G Y ER0 EY1 SH AH0 N|access AE1 K S EH2 S|additional AH0 D IH1 SH AH0 N AH0 L
appropriate AH0 P R OW1 P R IY0 AH0 T|behavior B IH0 HH EY1 V Y ER0|behaviour B IH0 HH EY1 V Y ER0|git G IH1 T|github G IH1 T HH AH2 B|security S IH0 K Y UH1 R AH0 T IY0
recommend R EH2 K AH0 M EH1 N D|suite S W IY1 T|indicate IH1 N D IH0 K EY2 T|resolution R EH2 Z AH0 L UW1 SH AH0 N|prevent P R IH0 V EH1 N T|synopsis S IH0 N AA1 P S IH0 S
introduce IH2 N T R AH0 D UW1 S|setup S EH1 T AH2 P|maintain M EY0 N T EY1 N|execution EH2 K S AH0 K Y UW1 SH AH0 N|dynamic D AY0 N AE1 M IH0 K|consider K AH0 N S IH1 D ER0
late L EY1 T|latest L EY1 T AH0 S T|local L OW1 K AH0 L|locate L OW1 K EY2 T|implement IH1 M P L AH0 M AH0 N T|continue K AH0 N T IH1 N Y UW0|array AH0 R EY1
definition D EH2 F AH0 N IH1 SH AH0 N|especially AH0 S P EH1 SH AH0 L IY0|complete K AH0 M P L IY1 T|identifier AY0 D EH1 N T AH0 F AY2 ER0|query K W IH1 R IY0
success S AH0 K S EH1 S|developer D IH0 V EH1 L AH0 P ER0|develop D IH0 V EH1 L AH0 P|creation K R IY0 EY1 SH AH0 N|numeric N UW0 M EH1 R IH0 K|online AO2 N L AY1 N
series S IH1 R IY0 Z|management M AE1 N IH0 JH M AH0 N T|manage M AE1 N IH0 JH|image IH1 M IH0 JH|utility Y UW0 T IH1 L AH0 T IY0|copy K AA1 P IY0|copies K AA1 P IY0 Z
copied K AA1 P IY0 D|manual M AE1 N Y UW0 AH0 L|automatic AO2 T AH0 M AE1 T IH0 K|automatically AO2 T AH0 M AE1 T IH0 K L IY0|otherwise AH1 DH ER0 W AY2 Z
thing TH IH1 NG|government G AH1 V ER0 M AH0 N T|stomach S T AH1 M AH0 K|uncle AH1 NG K AH0 L|cousin K AH1 Z AH0 N|nephew N EH1 F Y UW0|baby B EY1 B IY0|guest G EH1 S T
soldier S OW1 L JH ER0|captain K AE1 P T AH0 N|officer AO1 F IH0 S ER0|pirate P AY1 R AH0 T|devil D EH1 V AH0 L|house HH AW1 S|mouse M AW1 S|goose G UW1 S
bedroom B EH1 D R UW2 M|garage G ER0 AA1 ZH|tower T AW1 ER0|castle K AE1 S AH0 L|museum M Y UW0 Z IY1 AH0 M|theater TH IY1 AH0 T ER0|theatre TH IY1 AH0 T ER0
restaurant R EH1 S T ER0 AA2 N T|hotel HH OW0 T EH1 L|mountain M AW1 N T AH0 N|fountain F AW1 N T AH0 N|curtain K ER1 T AH0 N|valley V AE1 L IY0|dungeon D AH1 N JH AH0 N
continent K AA1 N T IH0 N AH0 N T|temperature T EH1 M P R AH0 CH ER0|century S EH1 N CH ER0 IY0|tonight T AH0 N AY1 T|orange AO1 R IH0 N JH|banana B AH0 N AE1 N AH0
potato P AH0 T EY1 T OW2|tomato T AH0 M EY1 T OW2|onion AH1 N Y AH0 N|soup S UW1 P|group G R UW1 P|pizza P IY1 T S AH0|chocolate CH AO1 K L AH0 T|breakfast B R EH1 K F AH0 S T
supper S AH1 P ER0|owl AW1 L|tiger T AY1 G ER0|butterfly B AH1 T ER0 F L AY2|insect IH1 N S EH2 K T|silent S AY1 L AH0 N T|smooth S M UW1 DH|handsome HH AE1 N S AH0 M
foolish F UW1 L IH0 SH|fool F UW1 L|cool K UW1 L|lazy L EY1 Z IY0|crazy K R EY1 Z IY0|ancient EY1 N CH AH0 N T|polite P AH0 L AY1 T|innocent IH1 N AH0 S AH0 N T
famous F EY1 M AH0 S|impossible IH2 M P AA1 S AH0 B AH0 L|wonder W AH1 N D ER0|understand AH2 N D ER0 S T AE1 N D|understood AH2 N D ER0 S T UH1 D|under AH1 N D ER0
remember R IH0 M EH1 M B ER0|breathe B R IY1 DH|discover D IH0 S K AH1 V ER0|cover K AH1 V ER0|recover R IH0 K AH1 V ER0|escape IH0 S K EY1 P
driven D R IH1 V AH0 N|risen R IH1 Z AH0 N|shaken SH EY1 K AH0 N|lost L AO1 S T|dealt D EH1 L T|although AO2 L DH OW1|beside B IH0 S AY1 D|besides B IH0 S AY1 D Z
beyond B IH0 AA1 N D|maybe M EY1 B IY0|throughout TH R UW0 AW1 T|shall SH AE1 L|arrow AE1 R OW0|diamond D AY1 M AH0 N D|emerald EH1 M R AH0 L D|weapon W EH1 P AH0 N
missile M IH1 S AH0 L|alien EY1 L IY0 AH0 N|spaceship S P EY1 S SH IH2 P|engine EH1 N JH AH0 N|energy EH1 N ER0 JH IY0|enemy EH1 N AH0 M IY0|enemies EH1 N AH0 M IY0 Z
television T EH1 L AH0 V IH2 ZH AH0 N|welcome W EH1 L K AH0 M|goodbye G UH2 D B AY1|bye B AY1|congratulations K AH0 N G R AE2 CH AH0 L EY1 SH AH0 N Z
newspaper N UW1 Z P EY2 P ER0|english IH1 NG G L IH0 SH|england IH1 NG G L AH0 N D|america AH0 M EH1 R AH0 K AH0|american AH0 M EH1 R AH0 K AH0 N|europe Y UH1 R AH0 P
africa AE1 F R AH0 K AH0|asia EY1 ZH AH0|china CH AY1 N AH0|japan JH AH0 P AE1 N|california K AE2 L AH0 F AO1 R N Y AH0|chicago SH AH0 K AA1 G OW2|london L AH1 N D AH0 N
thirteen TH ER1 T IY1 N|fourteen F AO1 R T IY1 N|fifteen F IH1 F T IY1 N|sixteen S IH1 K S T IY1 N|seventeen S EH1 V AH0 N T IY1 N|eighteen EY1 T IY1 N|nineteen N AY1 N T IY1 N
seventy S EH1 V AH0 N T IY0|ninety N AY1 N T IY0|ninth N AY1 N TH|queue K Y UW1|cue K Y UW1|choir K W AY1 ER0|yacht Y AA1 T|isle AY1 L|island AY1 L AH0 N D
subtle S AH1 T AH0 L|whistle W IH1 S AH0 L|wrestle R EH1 S AH0 L|fasten F AE1 S AH0 N|listen L IH1 S AH0 N|muscle M AH1 S AH0 L|scissors S IH1 Z ER0 Z|honor AA1 N ER0|honour AA1 N ER0
rhythm R IH1 DH AH0 M|guitar G IH0 T AA1 R|guard G AA1 R D|biscuit B IH1 S K AH0 T|circuit S ER1 K AH0 T|bruise B R UW1 Z|cruise K R UW1 Z|chef SH EH1 F|chorus K AO1 R AH0 S
chaos K EY1 AA0 S|chemistry K EH1 M AH0 S T R IY0|chemical K EH1 M AH0 K AH0 L|anchor AE1 NG K ER0|ache EY1 K|afternoon AE2 F T ER0 N UW1 N|silence S AY1 L AH0 N S
everybody EH1 V R IY0 B AA2 D IY0|everyone EH1 V R IY0 W AH2 N|everything EH1 V R IY0 TH IH2 NG|everywhere EH1 V R IY0 W EH2 R|everyday EH1 V R IY0 D EY2|every EH1 V R IY0
anybody EH1 N IY0 B AA2 D IY0|anyone EH1 N IY0 W AH2 N|anything EH1 N IY0 TH IH2 NG|anywhere EH1 N IY0 W EH2 R|anyway EH1 N IY0 W EY2|nobody N OW1 B AA2 D IY0|nowhere N OW1 W EH2 R
somebody S AH1 M B AA2 D IY0|someone S AH1 M W AH2 N|something S AH1 M TH IH2 NG|somewhere S AH1 M W EH2 R|sometimes S AH1 M T AY2 M Z|somehow S AH1 M HH AW2
rise R AY1 Z|bother B AA1 DH ER0|engineer EH1 N JH AH0 N IH1 R|sewer S UW1 ER0|sheer SH IH1 R|housing HH AW1 Z IH0 NG|housed HH AW1 Z D|lively L AY1 V L IY0|hiss HH IH1 S|herring HH EH1 R IH0 NG
separated S EH1 P ER0 EY2 T IH0 D|separates S EH1 P ER0 EY2 T S|separating S EH1 P ER0 EY2 T IH0 NG|suit S UW1 T|tearful T IH1 R F AH0 L|theses TH IY1 S IY0 Z|younger Y AH1 NG G ER0
presented P R IH0 Z EH1 N T IH0 D|presenting P R IH0 Z EH1 N T IH0 NG|addressed AH0 D R EH1 S T|addressing AH0 D R EH1 S IH0 NG|pearl P ER1 L
increase IH0 N K R IY1 S|decrease D IH0 K R IY1 S|cease S IY1 S|lease L IY1 S|promise P R AA1 M IH0 S|purchase P ER1 CH AH0 S|focus F OW1 K AH0 S|loss L AO1 S
able EY1 B AH0 L|enable IH0 N EY1 B AH0 L|disable D IH0 S EY1 B AH0 L|level L EH1 V AH0 L|down D AW1 N|town T AW1 N|brown B R AW1 N
crown K R AW1 N|clown K L AW1 N|being B IY1 IH0 NG|source S AO1 R S|value V AE1 L Y UW0|library L AY1 B R EH2 R IY0|libraries L AY1 B R EH2 R IY0 Z
output AW1 T P UH2 T|input IH1 N P UH2 T|process P R AA1 S EH2 S|control K AH0 N T R OW1 L|device D IH0 V AY1 S|user Y UW1 Z ER0|itself IH0 T S EH1 L F
myself M AY0 S EH1 L F|himself HH IH0 M S EH1 L F|herself HH ER0 S EH1 L F|yourself Y AO0 R S EH1 L F|themselves DH EH0 M S EH1 L V Z|self S EH1 L F
item AY1 T AH0 M|within W IH0 DH IH1 N|unless AH0 N L EH1 S|exit EH1 G Z IH0 T|index IH1 N D EH0 K S|separate S EH1 P R AH0 T|original ER0 IH1 JH AH0 N AH0 L
interface IH1 N T ER0 F EY2 S|internet IH1 N T ER0 N EH2 T|header HH EH1 D ER0|avoid AH0 V OY1 D|certain S ER1 T AH0 N|register R EH1 JH IH0 S T ER0
previous P R IY1 V IY0 AH0 S|target T AA1 R G AH0 T|determine D IH0 T ER1 M AH0 N|problem P R AA1 B L AH0 M|network N EH1 T W ER2 K|sequence S IY1 K W AH0 N S
taken T EY1 K AH0 N|however HH AW0 EH1 V ER0|whenever W EH0 N EH1 V ER0|whatever W AH0 T EH1 V ER0|forever F AO0 R EH1 V ER0|protocol P R OW1 T AH0 K AO2 L
compatible K AH0 M P AE1 T AH0 B AH0 L|thus DH AH1 S|unique Y UW0 N IY1 K|context K AA1 N T EH0 K S T|purpose P ER1 P AH0 S|issue IH1 SH UW0|key K IY1
keyboard K IY1 B AO2 R D|initial IH0 N IH1 SH AH0 L|immediately IH0 M IY1 D IY0 AH0 T L IY0|algorithm AE1 L G ER0 IH2 DH AH0 M|individual IH2 N D AH0 V IH1 JH UW0 AH0 L
module M AA1 JH UW0 L|suffix S AH1 F IH0 K S|double D AH1 B AH0 L|history HH IH1 S T ER0 IY0|probably P R AA1 B AH0 B L IY0|hardware HH AA1 R D W EH2 R
software S AO1 F T W EH2 R|ensure IH0 N SH UH1 R|copyright K AA1 P IY0 R AY2 T|identical AY0 D EH1 N T IH0 K AH0 L|outside AW1 T S AY1 D|basic B EY1 S IH0 K
minor M AY1 N ER0|major M EY1 JH ER0|equal IY1 K W AH0 L|recent R IY1 S AH0 N T|component K AH0 M P OW1 N AH0 N T|alternative AO0 L T ER1 N AH0 T IH0 V
domain D OW0 M EY1 N|progress P R AA1 G R EH2 S|address AE1 D R EH2 S|database D EY1 T AH0 B EY2 S|data D EY1 T AH0|execute EH1 K S AH0 K Y UW2 T
operation AA2 P ER0 EY1 SH AH0 N|operating AA1 P ER0 EY2 T IH0 NG|document D AA1 K Y AH0 M AH0 N T|argument AA1 R G Y AH0 M AH0 N T|parameter P ER0 AE1 M AH0 T ER0
decimal D EH1 S AH0 M AH0 L|binary B AY1 N EH0 R IY0|primary P R AY1 M EH2 R IY0|available AH0 V EY1 L AH0 B AH0 L|necessary N EH1 S AH0 S EH2 R IY0|cache K AE1 SH
present P R EH1 Z AH0 N T|directory D ER0 EH1 K T ER0 IY0|specific S P AH0 S IH1 F IH0 K|particular P ER0 T IH1 K Y AH0 L ER0|regular R EH1 G Y AH0 L ER0
actually AE1 K CH AH0 L IY0|actual AE1 K CH UW0 AH0 L|general JH EH1 N R AH0 L|information IH2 N F ER0 M EY1 SH AH0 N|environment IH0 N V AY1 R AH0 N M AH0 N T
version V ER1 ZH AH0 N|format F AO1 R M AE2 T|create K R IY0 EY1 T|creates K R IY0 EY1 T S|created K R IY0 EY1 T IH0 D|allow AH0 L AW1|select S AH0 L EH1 K T
license L AY1 S AH0 N S|function F AH1 NG K SH AH0 N|integer IH1 N T AH0 JH ER0|property P R AA1 P ER0 T IY0|properties P R AA1 P ER0 T IY0 Z|proper P R AA1 P ER0
monitor M AA1 N AH0 T ER0|receiver R IH0 S IY1 V ER0|receive R IH0 S IY1 V|volume V AA1 L Y UW0 M|budget B AH1 JH IH0 T|reset R IY0 S EH1 T|preview P R IY1 V Y UW2
balloon B AH0 L UW1 N|november N OW0 V EH1 M B ER0|january JH AE1 N Y UW0 EH2 R IY0|february F EH1 B Y UW0 EH2 R IY0|april EY1 P R AH0 L|july JH UH0 L AY1
august AO1 G AH0 S T|october AA0 K T OW1 B ER0|december D IH0 S EH1 M B ER0|monday M AH1 N D EY0|tuesday T UW1 Z D EY0|wednesday W EH1 N Z D EY0
saturday S AE1 T ER0 D EY0|sunday S AH1 N D EY0|hi HH AY1|dragon D R AE1 G AH0 N|battery B AE1 T ER0 IY0|favorite F EY1 V ER0 AH0 T|favourite F EY1 V ER0 AH0 T
idle AY1 D AH0 L|cycle S AY1 K AH0 L|example IH0 G Z AE1 M P AH0 L|emulator EH1 M Y AH0 L EY2 T ER0|simulator S IH1 M Y AH0 L EY2 T ER0|narrate N EH1 R EY2 T
because B IH0 K AO1 Z|danger D EY1 N JH ER0|stranger S T R EY1 N JH ER0|ranger R EY1 N JH ER0|ginger JH IH1 N JH ER0|become B IH0 K AH1 M|believe B IH0 L IY1 V|both B OW1 TH|bought B AO1 T
brought B R AO1 T|build B IH1 L D|built B IH1 L T|building B IH1 L D IH0 NG|busy B IH1 Z IY0|buy B AY1|by B AY1
beautiful B Y UW1 T AH0 F AH0 L|blood B L AH1 D|body B AA1 D IY0|break B R EY1 K|bury B EH1 R IY0
can K AE1 N|can't K AE1 N T|come K AH1 M|comes K AH1 M Z|coming K AH1 M IH0 NG|could K UH1 D|couldn't K UH1 D AH0 N T
company K AH1 M P AH0 N IY0|country K AH1 N T R IY0|colour K AH1 L ER0|color K AH1 L ER0|computer K AH0 M P Y UW1 T ER0
course K AO1 R S|character K EH1 R IH0 K T ER0|children CH IH1 L D R AH0 N|child CH AY1 L D
do D UW1|does D AH1 Z|doesn't D AH1 Z AH0 N T|done D AH1 N|don't D OW1 N T|door D AO1 R|dead D EH1 D|doing D UW1 IH0 NG
early ER1 L IY0|earth ER1 TH|eight EY1 T|either IY1 DH ER0|else EH1 L S|enough IH0 N AH1 F|even IY1 V IH0 N
ever EH1 V ER0|eye AY1|eyes AY1 Z
father F AA1 DH ER0|few F Y UW1|find F AY1 N D|first F ER1 S T|floor F L AO1 R|for F AO1 R|four F AO1 R|friend F R EH1 N D
friends F R EH1 N D Z|from F R AH1 M|front F R AH1 N T|full F UH1 L|fourth F AO1 R TH|forty F AO1 R T IY0|flood F L AH1 D
get G EH1 T|give G IH1 V|given G IH1 V AH0 N|go G OW1|goes G OW1 Z|gone G AO1 N|going G OW1 IH0 NG|good G UH1 D
great G R EY1 T|girl G ER1 L|guess G EH1 S|guide G AY1 D|half HH AE1 F|ghost G OW1 S T|gold G OW1 L D
has HH AE1 Z|have HH AE1 V|haven't HH AE1 V AH0 N T|having HH AE1 V IH0 NG|he HH IY1|head HH EH1 D|hear HH IY1 R
heard HH ER1 D|heart HH AA1 R T|heavy HH EH1 V IY0|her HH ER1|here HH IY1 R|his HH IH1 Z|hello HH AH0 L OW1|hour AW1 ER0
hours AW1 ER0 Z|honest AA1 N AH0 S T|human HH Y UW1 M AH0 N|i AY1|i'm AY1 M|i've AY1 V|i'll AY1 L|i'd AY1 D
idea AY0 D IY1 AH0|if IH1 F|into IH1 N T UW0|is IH1 Z|isn't IH1 Z AH0 N T|it IH1 T
iron AY1 ER0 N|its IH1 T S|it's IH1 T S|kind K AY1 N D|know N OW1|laugh L AE1 F|learn L ER1 N|live L IH1 V|lived L IH1 V D
little L IH1 T AH0 L|lose L UW1 Z|love L AH1 V|machine M AH0 SH IY1 N|many M EH1 N IY0|me M IY1
memory M EH1 M ER0 IY0|mind M AY1 N D|minute M IH1 N AH0 T|money M AH1 N IY0|month M AH1 N TH|months M AH1 N TH S
more M AO1 R|most M OW1 S T|mother M AH1 DH ER0|move M UW1 V|movie M UW1 V IY0|moved M UW1 V D|my M AY1|music M Y UW1 Z IH0 K
neither N IY1 DH ER0|never N EH1 V ER0|no N OW1|none N AH1 N|nothing N AH1 TH IH0 NG|number N AH1 M B ER0|ocean OW1 SH AH0 N
of AH1 V|off AO1 F|often AO1 F AH0 N|oh OW1|old OW1 L D|on AA1 N|once W AH1 N S|one W AH1 N|only OW1 N L IY0|open OW1 P AH0 N
or AO1 R|other AH1 DH ER0|others AH1 DH ER0 Z|our AW1 ER0|over OW1 V ER0|own OW1 N|people P IY1 P AH0 L|picture P IH1 K CH ER0
piece P IY1 S|poor P UH1 R|pretty P R IH1 T IY0|program P R OW1 G R AE2 M|pull P UH1 L|push P UH1 SH|put P UH1 T
question K W EH1 S CH AH0 N|quiet K W AY1 AH0 T|ready R EH1 D IY0|read R IY1 D|real R IY1 L|really R IH1 L IY0|said S EH1 D
says S EH1 Z|school S K UW1 L|science S AY1 AH0 N S|sea S IY1|second S EH1 K AH0 N D|seven S EH1 V AH0 N|several S EH1 V R AH0 L
she SH IY1|shoe SH UW1|should SH UH1 D|shouldn't SH UH1 D AH0 N T|shoulder SH OW1 L D ER0|so S OW1|some S AH1 M
son S AH1 N|soul S OW1 L|special S P EH1 SH AH0 L|speech S P IY1 CH|stood S T UH1 D|sure SH UH1 R
sugar SH UH1 G ER0|sword S AO1 R D|tomorrow T AH0 M AA1 R OW2|toward T AH0 W AO1 R D
than DH AE1 N|that DH AE1 T|that's DH AE1 T S|the DH AH0|their DH EH1 R|them DH EH1 M|then DH EH1 N|there DH EH1 R
these DH IY1 Z|they DH EY1|they're DH EH1 R|this DH IH1 S|those DH OW1 Z|though DH OW1|thought TH AO1 T|through TH R UW1
to T UW1|today T AH0 D EY1|together T AH0 G EH1 DH ER0|too T UW1|touch T AH1 CH|trouble T R AH1 B AH0 L|truth T R UW1 TH
two T UW1|tough T AH1 F|tongue T AH1 NG|until AH0 N T IH1 L|up AH1 P|us AH1 S
use Y UW1 Z|used Y UW1 Z D|usual Y UW1 ZH UW0 AH0 L|usually Y UW1 ZH AH0 L IY0|very V EH1 R IY0|view V Y UW1|was W AA1 Z
video V IH1 D IY0 OW0|voice V OY1 S|wasn't W AA1 Z AH0 N T|water W AO1 T ER0|we W IY1|were W ER1|what W AH1 T|where W EH1 R
which W IH1 CH|who HH UW1|whole HH OW1 L|whom HH UW1 M|whose HH UW1 Z|why W AY1|wild W AY1 L D|wind W IH1 N D|with W IH1 DH
without W IH0 TH AW1 T|woman W UH1 M AH0 N|women W IH1 M AH0 N|won't W OW1 N T|wolf W UH1 L F|work W ER1 K|world W ER1 L D
worth W ER1 TH|would W UH1 D|wouldn't W UH1 D AH0 N T|word W ER1 D|worse W ER1 S|worry W ER1 IY0|write R AY1 T|you Y UW1
young Y AH1 NG|your Y AO1 R|you're Y UH1 R|yes Y EH1 S|year Y IH1 R|years Y IH1 R Z|hundred HH AH1 N D R AH0 D
thousand TH AW1 Z AH0 N D|million M IH1 L Y AH0 N|billion B IH1 L Y AH0 N|zero Z IH1 R OW0|eighth EY1 T TH|eleven IH0 L EH1 V AH0 N
doctor D AA1 K T ER0|mister M IH1 S T ER0|missus M IH1 S IH0 Z|cetera S EH1 T ER0 AH0|apple AE1 P AH0 L|robot R OW1 B AA2 T
behind B IH0 HH AY1 N D|between B IH0 T W IY1 N|before B IH0 F AO1 R|began B IH0 G AE1 N|begin B IH0 G IH1 N|during D UH1 R IH0 NG
upon AH0 P AA1 N|away AH0 W EY1|along AH0 L AO1 NG|across AH0 K R AO1 S|around AH0 R AW1 N D|among AH0 M AH1 NG|alone AH0 L OW1 N
already AO0 L R EH1 D IY0|also AO1 L S OW0|always AO1 L W EY2 Z|almost AO1 L M OW2 S T|animal AE1 N AH0 M AH0 L
climb K L AY1 M|climbing K L AY1 M IH0 NG|sew S OW1|steady S T EH1 D IY0|weather W EH1 DH ER0|clothes K L OW1 Z|bear B EH1 R
pear P EH1 R|wear W EH1 R|swear S W EH1 R|tear T EH1 R|road R OW1 D|broad B R AO1 D|language L AE1 NG G W AH0 JH|area EH1 R IY0 AH0
perhaps P ER0 HH AE1 P S|system S IH1 S T AH0 M|paper P EY1 P ER0|river R IH1 V ER0|clever K L EH1 V ER0|model M AA1 D AH0 L
modern M AA1 D ER0 N|product P R AA1 D AH0 K T|city S IH1 T IY0|study S T AH1 D IY0|limit L IH1 M AH0 T
travel T R AE1 V AH0 L|visit V IH1 Z AH0 T|finish F IH1 N IH0 SH|figure F IH1 G Y ER0|melody M EH1 L AH0 D IY0
""".strip().replace("\n", "|").split("|"):
    word, said = line.split(" ", 1)
    EXCEPTIONS[word] = said.split()

# Words that are said weakly in a sentence
WEAK = set("a an and are as at be been but by can could for from had has have he her him his i if in into is it its me my of on or our "
           "she should so some than that the their them then there they this to us was we were will with would you your".split())

V, C = "[aeiouy]", "[bcdfghjklmnpqrstvwxyz]"
SOFT = "[eiy]"
# One line a rule (- for nothing): what is before it, the letters, what is after it (regular expressions; ^ and $ are the word's ends), the phones.
# The first that fits is taken, then the next letters are looked at. Stress comes later: vowels here have none, or 0 for
# those that are always weak. Two dots or more in front: only as an ending, after an earlier vowel.
RULES_TEXT = r"""
- : ased : $ : EY S T
[aeiou] : sed : $ : Z D
(?:m|pr) : ove : - : UW V
(?:m|pr) : ov : ing$ : UW V
f : ine : [sd]?$ : AY N
^pr : o : (?:vid|vis|duc|tect|ces) : AH
scr : ib : [ei] : AY B
^un : kn : - : N
- : ng : f : NG
.. : ably : $ : AH0 B L IY0
.. : ically : $ : IH0 K L IY0
.. : ally : $ : AH0 L IY0
- : a : lse : AO
^w : a : n[dt] : AA
- : ase : $ : EY S
- : ase : d$ : EY S
^ph : ase : - : EY Z
^phr : ase : - : EY Z
.. : ative : $ : AH0 T IH0 V
^te : ch : - : K
^me : ch : a : K
^ar : ch : iv : K
.. : ction : - : K SH AH0 N
^ : cre : at : K R IY0
^cre : at : e : EY1 T
^cre : at : i : EY1 T
- : dj : - : JH
- : ear : [lntc]. : ER
[td] : ed : $ : IH0 D
qu : est : - : EH S T
^qu : e : st : EH
.. : ifies : $ : AH0 F AY2 Z
.. : ified : $ : AH0 F AY2 D
.. : ifying : $ : AH0 F AY2 IH0 NG
- : ious : - : IY0 AH0 S
[cst] : ious : - : AH0 S
- : ire : $ : AY ER0
- : ires : $ : AY ER0 Z
- : ired : $ : AY ER0 D
- : n : c[tk] : NG
.. : ory : $ : ER0 IY0
.. : ories : $ : ER0 IY0 Z
.. : ary : $ : EH2 R IY0
.. : aries : $ : EH2 R IY0 Z
^[^aeiouy]+ : o : [bcdfgklmnprstvz][aeiouy][^aeiouy]+[aiouy] : AA
^[^aeiouy]+ : o : [bcdfgklmnprstvz][aeiouy][^aeiouy]+e[a-z] : AA
^(?:ap|sup|re|im|com) : ply : $ : P L AY1
^(?:ap|sup|re|im|com) : pli : e[sd] : P L AY1
n : sion : - : SH AH0 N
- : sion : - : ZH AH0 N
- : tion : - : SH AH0 N
^ : us : [aei] : Y UW Z
^ : uni : [cfoqtv] : Y UW N IH0
[aeiouy].*[lg] : ure : [sd]?$ : Y ER0
^e : xc : [ei] : K S
^ : a : $ : AH0
- : are : $ : EH R
^ : ar : r : AH0 R
- : arr : - : AE R
w : ar : $ : AO R
w : ar : [^eiouy] : AO R
qu : ar : - : AO R
- : ar : [eiy][^aeiou]? : EH R
- : ar : a : AE R
.. : ard : $ : ER0 D
.. : ar : $ : ER0
.. : are : s?$ : EH0 R
.. : ward : s?$ : W ER0 D
- : ar : - : AA R
- : air : - : EH R
- : aigh : - : EY
- : ai : - : EY
- : ay : - : EY
- : augh : t : AO
- : augh : - : AE F
- : au : - : AO
- : aw : - : AO
^w : a : [st] : AA
^wh : a : t : AA
^sw : a : [nmp] : AA
qu : a : [nlsd] : AA
- : al : k : AO
- : al : m : AA
- : al : f$ : AE
- : al : ves$ : AE
- : a : ll : AO
^ : al : [lmtw] : AO L
- : a : ld : AO
- : a : lt : AO
.. : ally : $ : AH0 L IY0
... : able : $ : AH0 B AH0 L
.. : al : $ : AH0 L
.. : als : $ : AH0 L Z
- : ange : d?$ : EY N JH
- : ang : es$ : EY N JH
- : ang : e[rl] : EY N JH
- : ang : ing : EY N JH
- : a : ste$ : EY
.. : ace : $ : AH0 S
... : age : $ : IH0 JH
.. : ages : $ : IH0 JH IH0 Z
- : a : [bcdfgklmnpstvz]e$ : EY
- : a : [bcdfgklmnpstvz]e[dsr]s?$ : EY
- : a : [bcdfgklmnpstvz]e(?:ly|ment|ful|less) : EY
- : a : [bcdfgklmnpstvz]ing : EY
- : a : ti[ov] : EY
- : a : tions? : EY
- : a : cious : EY
- : a : [bcdfgklmnpstvz]i[aou] : EY
^.?. : a : [bdlpt][lr]e : EY
.. : ative : $ : AH0 T IH0 V
.... : ate : $ : EY
.. : ant : $ : AH0 N T
.. : ance : $ : AH0 N S
.. : an : $ : AH0 N
.. : as : $ : AH0 S
. : a : $ : AH0
- : a : - : AE
- : bb : - : B
- : mb : $ : M
- : mb : s$ : M
- : bt : $ : T
- : b : - : B
^ : ch : r : K
^s : ch : [^e] : K
s : ch : - : K
- : ch : [lrm] : K
- : ch : aracter : K
e : ch : o : K
- : tch : - : CH
- : ch : - : CH
- : ck : - : K
- : cc : [eiy] : K S
- : cc : - : K
- : ci : [aeo] : SH
- : cqu : - : K W
- : c : [eiy] : S
- : c : - : K
- : dg : es$ : JH
- : dge : - : JH
- : dg : - : JH
- : dd : - : D
[^aeiou]i : ed : $ : D
i : ed : $ : D
[td] : ed : $ : IH0 D
[aeiouy].*[pkfscxh] : ed : $ : T
.. : ed : $ : D
- : d : ur[ae] : JH
- : d : - : D
- : eau : - : OW
- : ear : [lnt] : ER
- : ear : - : IH R
- : eer : - : IH R
- : ere : $ : IH R
- : er : [iy] : EH R
- : err : - : EH R
- : er : - : ER
- : ea : d$ : EH
- : ea : lth : EH
- : ea : s?ur : EH
- : ea : th[er] : EH
- : ea : nt : EH
- : ea : - : IY
- : ee : - : IY
- : eigh : - : EY
c : ei : - : IY
- : ei : - : EY
- : ey : $ : IY0
- : ey : - : EY
- : eu : - : Y UW
[rljh] : ew : - : UW
^[cb]r : ew : - : UW
^vi : ew : - : Y UW
- : ew : - : Y UW
- : eo : - : IY AH0
[cs] : es : $ : IH0 Z
[sc]h : es : $ : IH0 Z
[xzg] : es : $ : IH0 Z
^[^aeiouy]* : es : $ : IY Z
[aeiouy].*[pkft] : es : $ : S
[aeiouy].* : es : $ : Z
[aeiouy].* : e : $ : -
^[^aeiouy]* : e : $ : IY
.. : ely : $ : L IY0
.. : eless : $ : L AH0 S
.. : eness : $ : N AH0 S
.. : ement : $ : M AH0 N T
.. : eful : $ : F AH0 L
[aeiouy].* : e : ly$ : -
[aeiouy].+[^aeiouy] : en : $ : AH0 N
.. : ent : $ : AH0 N T
.. : ents : $ : AH0 N T S
.. : ence : $ : AH0 N S
.. : el : $ : AH0 L
.. : els : $ : AH0 L Z
.. : et : $ : AH0 T
.. : ess : $ : AH0 S
.. : est : $ : AH0 S T
^r : e : [bcdfglmnpqrstvw][aeiouy] : IH0
^b : e : [cdfghlnstw][aeiouyhrw] : IH0
^d : e : [bcfglmnprstv][aeiouyrl] : IH0
^pr : e : [bcdfprstv][aeiouyrl] : IH0
- : e : [bcdfgklmnpstvz]e$ : IY
- : e : [bcdfgklmnpstvz]i[aou] : IY
^[^aeiouy]? : e : [vq][ie] : IY
.e : e : - : -
^r : e : set : IY0
- : e : - : EH
- : ff : - : F
- : f : - : F
- : gg : - : G
- : gh : $ : -
^ : gh : - : G
- : gh : t : -
i : gh : - : -
- : gh : - : F
^ : gn : - : N
- : gn : $ : N
- : gn : [esi] : N
^ : g : et : G
^ : g : i[lrfv] : G
^ : g : ear : G
- : gu : [ei] : G
- : g : [eiy] : JH
n : g : $ : -
- : g : - : G
^w : h : - : -
^r : h : - : -
- : h : $ : -
- : h : [bcdfgjklmnpqrstvwxz] : -
- : h : - : HH
- : igh : - : AY
- : ign : $ : AY N
- : ign : [seim] : AY N
- : i : nd$ : AY
- : i : nd[se] : AY
- : i : ld$ : AY
^t : i : ny : AY
^ : i : $ : AY
- : ier : $ : IY0 ER0
- : iest : $ : IY0 AH0 S T
[^aeiou][^aeiou]? : ied : $ : IY0 D
^.?[^aeiou] : ied : $ : AY D
^.?[^aeiou] : ies : $ : AY Z
^.?[^aeiou] : ie : $ : AY
- : ies : $ : IY0 Z
- : ie : $ : IY0
- : ie : t : AY AH0
- : ie : n[ct] : AY AH0
- : ie : - : IY
- : ir : e : AY R
- : irr : - : IH R
- : ir : [aiou] : AY R
- : ir : - : ER
.. : ine : $ : IY N
.. : ice : $ : IH0 S
.. : ive : $ : IH0 V
.. : ives : $ : IH0 V Z
.. : ite : $ : AY T
.. : ique : $ : IY K
- : ique : $ : IY K
.. : ify : $ : AH0 F AY2
.. : ity : $ : AH0 T IY0
.. : ities : $ : AH0 T IY0 Z
.. : ily : $ : AH0 L IY0
.. : ible : $ : AH0 B AH0 L
.. : ic : $ : IH0 K
.. : ical : $ : IH0 K AH0 L
.. : ing : $ : IH0 NG
.. : ings : $ : IH0 NG Z
.. : ish : $ : IH0 SH
.. : ism : $ : IH2 Z AH0 M
.. : ist : $ : IH0 S T
.. : in : $ : IH0 N
- : i : [bcdfgklmnpstvz]e$ : AY
- : i : [bcdfgklmnpstvz]e[dsrn]s?$ : AY
- : i : [bcdfgklmnpstvz]e(?:ly|ment|ful|less) : AY
- : i : [bcdfgklmnpstvz]ing : AY
^.?. : i : [bdft]le : AY
^[^aeiou]+ : i : [aou] : AY
- : io : n : Y AH0
- : iou : - : IY0 AH0
- : i : [aou] : IY0
- : i : $ : IY0
- : i : - : IH
- : j : - : JH
^ : kn : - : N
- : k : - : K
[^aeiouylr] : le : $ : AH0 L
[^aeiouylr] : les : $ : AH0 L Z
[aeiouy].*[^aeiouylr] : led : $ : AH0 L D
- : ll : - : L
- : l : - : L
- : mm : - : M
- : mn : $ : M
- : m : - : M
^(?:a|hu|fi|li|mo|lo|stro|you|lau) : nger : s?$ : NG G ER0
^[^aeiouy]*[aiou] : nger : s?$ : NG ER0
- : ng : $ : NG
- : ng : s$ : NG
- : ng : [st]h? : NG
^..?.? : ng : ing : NG
- : ng : ly : NG
- : n : g[elraou] : NG
- : n : k : NG
- : n : que : NG
- : n : x : NG
- : nn : - : N
- : n : - : N
- : ough : t : AO
^th : ough : $ : OW
^d : ough : $ : OW
^b : ough : - : AW
- : ough : - : AH F
- : our : $ : AO R
- : ou : rn : ER0
^y : our : - : AO R
- : ould : - : UH D
- : ou : nt : AW
- : ou : nd : AW
- : ou : s[et] : AW
- : ou : th : AW
- : ou : [ptcd] : AW
.. : ous : $ : AH0 S
.. : ously : $ : AH0 S L IY0
- : ou : - : AW
- : oar : - : AO R
- : oor : - : AO R
^w : or : [^en] : ER
.. : or : s?$ : ER0
- : orr : - : AO R
- : or : - : AO R
- : oa : - : OW
- : oe : $ : OW
- : oi : - : OY
- : oy : - : OY
- : oo : k : UH
^[fw] : oo : [dlt] : UH
- : oo : - : UW
- : ow : n$ : OW
^t : ow : n : AW
^d : ow : n : AW
^br : ow : - : AW
^cr : ow : - : AW
^fl : ow : er : AW
^t : ow : er : AW
^p : ow : - : AW
^sh : ow : er : AW
^[nhcv] : ow : - : AW
^all : ow : - : AW
.. : ow : s?$ : OW0
- : ow : - : OW
- : o : ld : OW
- : o : lt : OW
- : o : ll$ : OW
- : o : st$ : OW
- : o : ss : AO
- : o : ft : AO
- : o : ng : AO
- : o : gs?$ : AO
^m : o : th : AH
^br : o : th : AH
^s : o : n : AH
^m : o : n[dk] : AH
^c : o : m[fp] : AA
.. : ology : $ : AA L AH0 JH IY0
.. : ography : $ : AA G R AH0 F IY0
.. : ogy : $ : AH0 JH IY0
.. : ory : $ : ER0 IY0
.. : om : $ : AH0 M
.. : on : $ : AH0 N
.. : ons : $ : AH0 N Z
.. : ot : $ : AH0 T
.. : some : $ : S AH0 M
- : o : ve[dsr]?$ : OW
- : o : [bcdfgklmnpstxz]e$ : OW
- : o : [bcdfgklmnpstz]e[dsrn]s?$ : OW
- : o : [bcdfgklmnpstz]e(?:ly|ment|ful|less) : OW
- : o : [bcdfgklmnpstz]ing : OW
- : o : tions? : OW
- : o : [bcdfgklmnprstvz]i[aou] : OW
- : o : $ : OW
- : o : es$ : OW
- : o : s$ : OW
^[bcdfghlmnprstvwz]+ : o : [bcdfgklmnpstvz][aeiouy] : OW
^ : o : [bcdfgklmnpstvz][aeiou] : OW
- : o : [aeiu] : OW
- : o : - : AA
- : ph : - : F
^ : pn : - : N
^ : ps : y : S
- : pp : - : P
- : p : - : P
- : que : $ : K
- : qu : - : K W
- : q : - : K
- : rr : - : R
^w : r : - : R
- : r : - : R
^ : sch : - : S K
- : sc : [eiy] : S
^ : sh : - : SH
- : sh : - : SH
- : ssi : [ao] : SH
- : ssu : - : SH UH
- : sion : $ : ZH AH0 N
n : sion : $ : SH AH0 N
- : sur : e : ZH ER
- : s : ual : ZH
- : ss : $ : S
- : ss : - : S
[aeiouy] : s : [eiouy][^aeious] : Z
[aeiou] : se : $ : Z
[aeiou][aeiou] : s : [iy] : Z
[bdglmnrvwy] : s : $ : Z
[aeo][aeiouy] : s : $ : Z
^[^aeiou]*[aeio] : s : $ : S
[aeo] : s : $ : Z
- : s : m$ : Z AH0
^ : s : m : S
- : s : [mb] : Z
- : s : - : S
- : sten : $ : S AH0 N
- : stle : $ : S AH0 L
- : th : er : DH
- : the : $ : DH
- : th : ing$ : DH
[aeiou] : th : e : DH
- : th : - : TH
- : ttle : $ : T AH0 L
- : tt : - : T
- : s?ti : on : SH
- : ti : [ao] : SH
- : tur : [aei] : CH ER
- : tu : [ae] : CH UW
- : t : - : T
^ : un : - : AH N
^ : u : n[il] : Y UW
- : uy : - : AY
- : ur : e : Y UH R
- : urr : - : ER
- : ur : [aiou] : UH R
- : ur : - : ER
- : ue : $ : UW
- : ui : [ltc] : UW
[gq] : u : [aeiou] : W
^[bpf] : u : ll : UH
^[bp] : u : sh : UH
- : ue : s$ : UW
[rljd] : u : [bcdfgklmnpstvz][aeiouy] : UW
ch : u : [bcdfgklmnpstvz][aeiouy] : UW
- : u : [bcdfgklmnpstvz]e[dsr]?$ : Y UW
- : u : [bcdfgklmnpstvz]ing : Y UW
- : u : [bcdfgklmnpstvz]i[aou] : Y UW
.. : ual : $ : UW0 AH0 L
.. : ular : $ : Y AH0 L ER0
.. : ul : $ : AH0 L
.. : ully : $ : AH0 L IY0
.. : um : $ : AH0 M
.. : us : $ : AH0 S
.. : ut : $ : AH0 T
.. : ute : $ : UW T
[^aeiou] : u : [bcdfgklmnpstvz][aeiou] : Y UW
- : u : [aeio] : UW
- : u : $ : UW
- : u : - : AH
- : v : - : V
^ : wr : - : R
^ : who : [^a] : HH UW
^ : wh : - : W
- : w : $ : -
- : w : [bcdfgklmnprst] : -
- : w : - : W
^ : x : - : Z
- : x : i?ous : K SH
^e : x : [aeiou] : G Z
- : x : - : K S
^ : y : - : Y
^[^aeiouy]+ : y : $ : AY
^[^aeiouy]+ : y : [bcdfgklmnpstvz]l?e : AY
- : yr : [eia] : AY R
- : y : $ : IY0
[aeiou] : y : [aeiou] : Y
^[^aeiouy]+ : ying : $ : AY IH0 NG
- : ying : $ : IY0 IH0 NG
- : y : [^aeiouy] : IH
- : y : - : IY0
- : zz : - : Z
- : z : - : Z
"""
RULES = {}
for line in RULES_TEXT.strip().split("\n"):
    before, letters, after, said = (x if x != "-" else "" for x in line.split(" : "))
    if re.fullmatch(r"\.\.+", before):                # "..": an ending, so a vowel has to come before it
        before = "(?:[aeiou]|[^aeiou]y).*"
    rule = (re.compile("(?:%s)%s$" % (before.lstrip("^"), "") if before and before[0] != "^" else "%s$" % before) if before else None,
            re.compile(letters), re.compile(after) if after else None, said.split())
    first = letters.replace("s?", "")[0]
    for key in {letters[0], first}:
        RULES.setdefault(key, []).append(rule)

VOWELS = set("AA AE AH AO AW AY EH ER EY IH IY OW OY UH UW".split())
# Endings that put the stress on the vowel before them, or on the one before that
BEFORE = re.compile(r"(?:[st]ion|[st]ions|[sc]ious|[ct]ial|[ct]ian|ic|ics|ical|ity|ities|ify|logy|graphy|ience|ient|eous|ial|ual|ular|ium|ia|ive)$")
# Beginnings that leave the stress to what follows (not "better" or "reference", so most need one consonant after them)
PREFIX = re.compile(r"^(?:ex(?=[aeiou]|[cpt][a-z]*(?:[cp]t|nd|rn|in|ise|ose|ort|ect|ess|ire|ore|ang)(?:s|ed|ing|al|er|ly)?$)|de(?=scr|str|spi)|(?:aff|acc|app|att|ass|ann|supp|succ|suff|eff|opp|occ|corr|coll|comm)(?=[aeiourl])"
                    r"|a(?=[bcdfglmnprstvw][^bcdfgkpst]?[aeiou])|en(?=[a-z])|(?:be|de|re|pre|se)(?=[bcdfghjklmnpqstvw][aeiouyrlhw])"
                    r"|pro(?=vi|duc|pos|tect|nounc|mot|long|ceed)|(?:com|con|dis|em|im|in|mis|ob|per|sub|sur|sus|to|un)(?=[bcdfghjklmnpqrstvw])|for(?=get|give|bid))")
# Words of two syllables that have it on the second
SECOND = re.compile(r"(?:[rljs]ect|spect|[fc]ept|sist|quire|ceive|duce|clude|sume|plain|vide|pose|lieve|cide|nounce|tend|mit|ver[st]e?|pear|cord|form|tach|lay|low|noy|stroy|main|quest|vent)(?:s|ed|ing)?$")


def is_vowel(phone):
    return phone[:2] in VOWELS


def by_rule(word):
    """The word's phones by the rules, without stress."""
    out, i = [], 0
    while i < len(word):
        for before, letters, after, said in RULES.get(word[i], ()):
            m = letters.match(word, i)
            if m and m.end() > i and (not before or before.search(word[:i])) and (not after or after.match(word, m.end())):
                out += said
                i = m.end()
                break
        else:
            i += 1
    return out


def stressed(word, phones):
    """Put the stress marks on: one vowel gets 1, others with a full sound 2 or 0."""
    at = [i for i, p in enumerate(phones) if is_vowel(p)]
    free = [i for i in at if not p_weak(phones[i])]
    if not at:
        return phones
    full = free or at
    main = full[0]
    if len(at) > 1:
        if BEFORE.search(word):
            tail = 2 if re.search(r"(?:ity|ities|ify|ical|logy|graphy|ience|ient|eous|ial|ual|ular|ium|ia)$", word) else 1
            if re.search(r"(?:ical|ify|ity|ities|logy|graphy)$", word):
                main = at[-3] if len(at) > 2 else at[0]
            else:
                main = at[max(0, len(at) - 1 - min(tail, len(at) - 1))]
            if phones[main] == "AH0":
                main = full[-1]
        elif PREFIX.match(word) and len(full) > 1 and (len(at) <= 3 or SECOND.search(word)):
            main = full[1]
    out = []
    for i, p in enumerate(phones):
        if is_vowel(p):
            base = p[:2]
            if i == main:
                p = base + "1"
            elif len(p) == 2:
                far = abs(at.index(i) - at.index(main)) > 1
                if base in ("AE", "AA", "AH", "EH") and not far and i < main:
                    p = "AH0" if base != "EH" else "IH0"
                elif base in ("AE", "AA", "AH", "EH") and i > main and not far:
                    p = "AH0"
                else:
                    p = base + ("2" if base in ("AY", "EY", "OW", "AW", "OY", "AO", "UW", "AE", "AA") else "0")
        out.append(p)
    return out


def p_weak(phone):
    return phone[-1] == "0"


def pronounce(word):
    """The phones of one word: 'speech' -> ['S', 'P', 'IY1', 'CH']."""
    w = word.lower()
    if SPELL in w:
        return [p for c in w if c in LETTERS for p in LETTERS[c].split()]
    if re.fullmatch("[A-Z]{2,5}s", word):               # CPUs
        return add_s(pronounce(word[:-1]))
    if w in EXCEPTIONS:
        return list(EXCEPTIONS[w])
    if len(w) == 1:
        return LETTERS[w].split()
    if (word.isupper() and len(w) <= 5 and not (re.search("[aeiouy]", w) and len(w) > 3)) or not re.search("[aeiouy]", w):
        return [p for c in w if c in LETTERS for p in LETTERS[c].split()]
    if word[-1:].isupper():                             # DIDN'T, LET'S: loud, not initials as in IBM's
        word = w
    for ending, said in (("n't", ["AH0", "N", "T"]), ("'ll", ["AH0", "L"]), ("'re", ["ER0"]), ("'ve", ["V"]), ("'d", ["D"]), ("'m", ["M"])):
        if w.endswith(ending) and len(w) > len(ending):
            return pronounce(word[:-len(ending)]) + said
    if w.endswith("'s"):
        return add_s(pronounce(word[:-2]))
    w = w.replace("'", "")
    for ending in ("s", "ed", "ing", "ly", "er", "ness", "less", "ful"):        # an exception with an ending
        stem = w[:-len(ending)]
        if w.endswith(ending) and len(stem) > 2 and not (ending == "s" and stem[-1] == "s"):
            for s in ((stem,) if ending == "s" else (stem, stem + "e")) + ((stem[:-1],) if stem[-1:] == stem[-2:-1] else ()):
                if s in EXCEPTIONS:
                    p = list(EXCEPTIONS[s])
                    if ending == "s":
                        return add_s(p)
                    if ending == "ed":
                        return p + (["IH0", "D"] if p[-1] in ("T", "D") else ["T"] if p[-1] in UNVOICED else ["D"])
                    return (p[:-1] if ending == "ly" and p[-1] == "L" else p) + {"ing": ["IH0", "NG"], "ly": ["L", "IY0"], "er": ["ER0"], "ness": ["N", "AH0", "S"],
                                "less": ["L", "AH0", "S"], "ful": ["F", "AH0", "L"]}[ending]
    return stressed(w, by_rule(w))


UNVOICED = set("P T K F TH S SH CH HH".split())


def add_s(p):
    return p + (["IH0", "Z"] if p[-1] in ("S", "Z", "SH", "ZH", "CH", "JH") else ["S"] if p[-1] in UNVOICED else ["Z"])


# ---- the chip's sounds ----

# phone: the chip's sounds (its number, ms). Lengths are for a stressed vowel in the middle of a sentence.
# "AH0" is the weak vowel of "about"; "L." and "R." come before no vowel, "C+R" after a consonant, "S+stop" before P, T or K.
# These tables, LOUD, STRETCH, TUNE and the chip's settings below were tuned by a search on 48 sentences, scored by a speech recognizer
# listening to an emulated SSI-263 (a2picoMb), and checked on 48 others.
SOUNDS = {
    "AA": ((0x1A, 162),), "AE": ((0x0C, 228),), "AH": ((0x18, 112),), "AO": ((0x10, 309),), "EH": ((0x0A, 125),),
    "ER": ((0x1C, 150),), "IH": ((0x07, 100),), "IY": ((0x01, 285),), "UH": ((0x15, 112),), "UW": ((0x16, 150),),
    "AW": ((0x0F, 125), (0x16, 88),), "AY": ((0x0E, 238), (0x06, 88),), "EY": ((0x08, 100), (0x06, 88),),
    "OW": ((0x12, 112), (0x16, 38),), "OY": ((0x11, 112), (0x06, 70),), "P": ((0x27, 100),), "T": ((0x28, 100),),
    "K": ((0x29, 100),), "B": ((0x24, 100),), "D": ((0x25, 88),), "G": ((0x2B, 25), (0x26, 62),),
    "CH": ((0x28, 75), (0x32, 70),), "JH": ((0x25, 75), (0x31, 75),), "F": ((0x34, 125),), "V": ((0x33, 75),),
    "TH": ((0x36, 125),), "DH": ((0x35, 62),), "S": ((0x30, 125),), "Z": ((0x2F, 100),), "SH": ((0x32, 69),),
    "ZH": ((0x31, 100),), "HH": ((0x2C, 52),), "M": ((0x37, 61),), "N": ((0x38, 75),), "NG": ((0x38, 100),),
    "L": ((0x20, 75),), "R": ((0x1C, 88),), "W": ((0x17, 75),), "Y": ((0x04, 62),), "AH0": ((0x18, 100),),
    "AO+R": ((0x11, 150),), "Y+UW": ((0x14, 75), (0x16, 88),), "L.": ((0x22, 70),), "R.": ((0x1C, 122),),
    "C+R": ((0x1C, 62),), "S+stop": ((0x30, 100),),
}
# Loudness, 0-15: vowels by stress, other sounds as "other" unless they are here
LOUD = {"stressed": 13, "other": 12, "weak word": 11, "weak": 10,
        "B": 6, "D": 6, "G": 6, "S": 6, "Z": 9, "SH": 15, "V": 9, "F": 15, "M": 6, "DH": 9}
# Lengths: how much longer or shorter a sound is in these places
STRETCH = {"weak": 0.65, "weak word": 0.75, "before unvoiced": 0.85, "last": 1.35,
           "last consonant": 1.0, "consonant": 1.0}
# The tune: start and end of a phrase, how far a stressed vowel rises, and its last word (parts of the pitch)
TUNE = {"start": 1.08, "end": 1.012, "stress": 0.11, ".": 0.72, ",": 0.95, "?": 1.35}
PAUSE = 0x00


def sentence(words, end, pitch=101.0, speed=1.0):
    """[(sound, ms, Hz, loudness 0-15)] for one phrase and the pause after it."""
    phones = []                                     # (phone, in a weak word)
    for n, word in enumerate(words):
        p = pronounce(word)
        weak = word.lower() in WEAK and len(words) > 1 and n < len(words) - 1
        if word.lower() == "the" and n + 1 < len(words) and is_vowel(pronounce(words[n + 1])[0]):
            p = ["DH", "IY0"]
        if word.lower() == "to" and weak:
            p = ["T", "UH0"]
        phones += [(x, weak) for x in p]
    last = max((i for i, x in enumerate(phones) if is_vowel(x[0])), default=0)
    out = []
    for i, (phone, weak) in enumerate(phones):
        vowel = is_vowel(phone)
        base, mark = (phone[:2], phone[2:]) if vowel else (phone, "")
        nxt = phones[i + 1][0] if i + 1 < len(phones) else ""
        prv = phones[i - 1][0] if i else ""
        to_vowel = bool(nxt) and is_vowel(nxt)
        key, stretch, rise = base, 1.0, 0.0
        loud = LOUD.get(phone, LOUD["other"])
        if vowel:
            if mark == "0":
                stretch, loud = STRETCH["weak"], LOUD["weak"]
            elif weak:
                stretch, loud = STRETCH["weak word"], LOUD["weak word"]
            elif mark == "1":
                rise, loud = TUNE["stress"], LOUD["stressed"]
            if phone == "AH0":
                key = phone
            elif base == "AO" and nxt == "R":
                key = "AO+R"
            elif base == "UW" and prv == "Y":
                key = "Y+UW"
            if nxt in UNVOICED:
                stretch *= STRETCH["before unvoiced"]
            if i >= last:
                stretch *= STRETCH["last"]
        else:
            stretch = STRETCH["last consonant" if i > last else "consonant"]
            if phone in ("L", "R") and not to_vowel:
                key = phone + "."
            elif phone == "R" and prv and not is_vowel(prv):
                key = "C+R"
            elif phone == "S" and nxt in ("P", "T", "K"):
                key = "S+stop"
        place = i / max(1, len(phones) - 1)
        tune = TUNE["start"] + (TUNE["end"] - TUNE["start"]) * place + rise
        if i >= last:
            tune = TUNE["." if end == "!" else end]
        out += [(s, ms * stretch / speed, pitch * tune, loud) for s, ms in SOUNDS[key]]
    out.append((PAUSE, {",": 220, ".": 500, "!": 500, "?": 500}[end] / speed, pitch, 0))
    return out


def speak(text, pitch=101.0, speed=1.0):
    return [s for words, end in phrases(text) for s in sentence(words, end, pitch, speed)]


# ---- the chip's registers ----

XCK = 1022727.0                                     # the Apple II's clock, which times the chip
RATE = 12                                           # one frame = 4096 * (16 - RATE) / XCK: 16 ms
FILTER = 0xDE
ARTICULATION = 4


def chip(sounds):
    """5 bytes a sound: what goes into the chip's registers 0-4. A sound longer than 4 frames is sent in parts."""
    frame = 4096 * (16 - RATE) / XCK * 1000
    out, owed = bytearray(), 0.0
    for sound, ms, hz, loud in sounds:
        n = max(1, round((ms + owed) / frame))
        owed = max(-frame, min(frame, ms + owed - n * frame))
        # pitch = XCK / (8 * (4096 - I)); I's top bit is register 2's bit 3, the next 5 are register 1's top 5
        steps = max(0, min(31, round((2048 - XCK / (8 * hz)) / 64)))
        stop = sound in (0x24, 0x25, 0x27, 0x28, 0x29)          # its silence and burst are one sound: not in parts
        while n:
            part = min(n, 4)
            out += bytes(((4 - part) << 6 | sound, steps << 3, RATE << 4 | 8, ARTICULATION << 4 | loud, FILTER))
            n = 0 if stop else n - part
    return bytes(out)


# ---- playing it ----

PLAYER = 0x0C00                                     # where say.bin goes (runtime/say.s)
SLOT_BYTE = 0x0C03
STATUS_ADDR = 0x0C04
SOUNDS_ADDR = 0x0D00
LIMIT = (0xC000 - SOUNDS_ADDR) // 5 - 1             # sounds that fit, with the end mark
END = bytes((0, 0, 0, 0x80, 0))
HOW = {0: "still speaking?", 1: "spoken to the end", 2: "stopped by a key", 3: "no speech chip answered in that slot"}


def seconds(data):
    """How long the chip takes for these sounds."""
    return sum(4 - (data[i] >> 6) for i in range(0, len(data), 5)) * 4096 * (16 - RATE) / XCK


def player_image(slot, data):
    """The player with its slot, and the sounds after it."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "say.bin"), "rb") as f:
        img = bytearray(f.read())
    img[SLOT_BYTE - PLAYER] = slot
    return bytes(img).ljust(SOUNDS_ADDR - PLAYER, b"\0") + data + END


def main():
    import argparse
    import time

    import a2hdr
    import send
    ap = argparse.ArgumentParser(description="Speak English text in a robot voice, on a Mockingboard with an SSI-263 speech chip "
                                 "(an A2Pico with a2picoMb imitates one). Experimental.")
    ap.add_argument("text", nargs="?", help="what to say")
    ap.add_argument("--file", help="say what is in this text file instead")
    ap.add_argument("--port", help="serial port to the Apple II (leave out to only convert)")
    a2hdr.add_baud_arg(ap)
    ap.add_argument("--mockingboard", type=int, default=4, metavar="SLOT", help="the Mockingboard's slot (default 4)")
    ap.add_argument("--pitch", type=float, default=101.0, help="how high the voice is, 70-250 Hz (default %(default)g)")
    ap.add_argument("--speed", type=float, default=1.0, help="faster (above 1) or slower, 0.5-2")
    ap.add_argument("--phones", action="store_true", help="print how each word is pronounced")
    a = ap.parse_args()
    if (a.text is None) == (a.file is None):
        sys.exit("give the text to say, or --file")
    if not 1 <= a.mockingboard <= 7:
        sys.exit("--mockingboard: a slot, 1-7")
    if not 70 <= a.pitch <= 250:
        sys.exit("--pitch: 70-250 Hz")
    if not 0.5 <= a.speed <= 2:
        sys.exit("--speed: 0.5-2")
    text = a.text
    if a.file:
        with open(a.file, encoding="utf-8") as f:
            text = f.read()
    if a.phones:
        for words, _ in phrases(text):
            for word in words:
                print("%-16s %s" % (word, " ".join(pronounce(word))))
    data = chip(speak(text, a.pitch, a.speed))
    if not data:
        sys.exit("there is nothing to say in that")
    if len(data) // 5 > LIMIT:
        sys.exit("too long: %d sounds, and %d fit (about %d minutes)" % (len(data) // 5, LIMIT, LIMIT * 0.05 / 60))
    secs = seconds(data)
    print("%.1f s of speech, %d bytes" % (secs, len(data)), file=sys.stderr)
    if not a.port:
        return
    port = send.open_port(a.port, a.baud)
    s = send.Sender(port)
    s.send_blob(player_image(a.mockingboard, data), PLAYER)
    print("speaking" if s.finish(PLAYER) else send.PROBABLY_STARTED, file=sys.stderr)
    end, late = time.time() + secs, 0
    time.sleep(0.5)                                 # (with no chip there it has returned by then)
    while True:                                     # the receiver answers again once the player has returned
        try:
            how = send.read_memory(port, STATUS_ADDR, 1, retries=1)[0]
            break
        except OSError:
            left = end - time.time()
            late += left <= 0
            if late > 5:
                sys.exit("the Apple II doesn't answer after the speech")
            time.sleep(min(max(left, 0.2), 30))     # now and then: a key may have stopped it
    print(HOW.get(how, "status %d" % how), file=sys.stderr)
    if how == 3:
        sys.exit(1)


if __name__ == "__main__":
    main()
