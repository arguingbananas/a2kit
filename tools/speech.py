"""Robot speech: English text to the sounds of the SSI-263, the speech chip of some Mockingboards.

  text -> words (numbers and abbreviations spelled out) -> phones (the ARPABET names used by pronouncing
  dictionaries, with a stress mark on vowels) -> the chip's sounds, each with a length, a pitch and a loudness.

The pronunciation rules and the list of exceptions are a2kit's own.
"""
import re

# ---- words ----

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDINAL = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
ABBREVIATIONS = {"mr": "mister", "mrs": "missus", "dr": "doctor", "st": "saint", "vs": "versus", "etc": "et cetera",
                 "jr": "junior", "sr": "senior", "no": "no", "kb": "kilobytes", "mb": "megabytes", "hz": "hertz"}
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


def phrases(text):
    """The text as [(words, how it ends)]: '.', '?', '!' or ',' for a shorter stop."""
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u2014", ", ").replace("\u2013", ", ")
    for symbol, said in SYMBOLS.items():
        text = text.replace(symbol, said)
    text = re.sub(r"\$(\d[\d,]*)", r"\1 dollars", text)
    text = re.sub(r"(\d+)(st|nd|rd|th)\b", lambda m: ordinal(m[1]), text)
    text = re.sub(r"\d[\d,]*\.?\d+|\d", lambda m: " " + spoken_number(m[0].rstrip(",")) + " ", text)
    text = re.sub(r"\b(%s)\.(?=\s)" % "|".join(ABBREVIATIONS), lambda m: ABBREVIATIONS[m[1].lower()], text, flags=re.I)
    out, words = [], []
    for token in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)*|[.?!]+|[,;:()\"]|--+", text):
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
a AH0|an AE0 N|and AE0 N D|any EH1 N IY0|anything EH1 N IY0 TH IH2 NG|are AA1 R|aren't AA1 R N T|as AE1 Z|at AE1 T
again AH0 G EH1 N|against AH0 G EH1 N S T|answer AE1 N S ER0|another AH0 N AH1 DH ER0|about AH0 B AW1 T|above AH0 B AH1 V
be B IY1|been B IH1 N|because B IH0 K AO1 Z|become B IH0 K AH1 M|believe B IH0 L IY1 V|both B OW1 TH|bought B AO1 T
brought B R AO1 T|build B IH1 L D|built B IH1 L T|building B IH1 L D IH0 NG|busy B IH1 Z IY0|buy B AY1|by B AY1
beautiful B Y UW1 T AH0 F AH0 L|blood B L AH1 D|body B AA1 D IY0|break B R EY1 K|bury B EH1 R IY0
can K AE1 N|can't K AE1 N T|come K AH1 M|comes K AH1 M Z|coming K AH1 M IH0 NG|could K UH1 D|couldn't K UH1 D AH0 N T
company K AH1 M P AH0 N IY0|country K AH1 N T R IY0|colour K AH1 L ER0|color K AH1 L ER0|computer K AH0 M P Y UW1 T ER0
course K AO1 R S|cover K AH1 V ER0|character K EH1 R IH0 K T ER0|children CH IH1 L D R AH0 N|child CH AY1 L D
do D UW1|does D AH1 Z|doesn't D AH1 Z AH0 N T|done D AH1 N|don't D OW1 N T|door D AO1 R|dead D EH1 D|doing D UW1 IH0 NG
early ER1 L IY0|earth ER1 TH|eight EY1 T|either IY1 DH ER0|else EH1 L S|enough IH0 N AH1 F|even IY1 V IH0 N
ever EH1 V ER0|every EH1 V R IY0|everything EH1 V R IY0 TH IH2 NG|everyone EH1 V R IY0 W AH2 N|eye AY1|eyes AY1 Z
father F AA1 DH ER0|few F Y UW1|find F AY1 N D|first F ER1 S T|floor F L AO1 R|for F AO1 R|four F AO1 R|friend F R EH1 N D
friends F R EH1 N D Z|from F R AH1 M|front F R AH1 N T|full F UH1 L|fourth F AO1 R TH|forty F AO1 R T IY0|flood F L AH1 D
get G EH1 T|give G IH1 V|given G IH1 V AH0 N|go G OW1|goes G OW1 Z|gone G AO1 N|going G OW1 IH0 NG|good G UH1 D
great G R EY1 T|group G R UW1 P|girl G ER1 L|guess G EH1 S|guide G AY1 D|half HH AE1 F|ghost G OW1 S T|gold G OW1 L D
has HH AE1 Z|have HH AE1 V|haven't HH AE1 V AH0 N T|having HH AE1 V IH0 NG|he HH IY1|head HH EH1 D|hear HH IY1 R
heard HH ER1 D|heart HH AA1 R T|heavy HH EH1 V IY0|her HH ER1|here HH IY1 R|his HH IH1 Z|hello HH AH0 L OW1|hour AW1 ER0
hours AW1 ER0 Z|honest AA1 N AH0 S T|human HH Y UW1 M AH0 N|i AY1|i'm AY1 M|i've AY1 V|i'll AY1 L|i'd AY1 D
idea AY0 D IY1 AH0|if IH1 F|image IH1 M IH0 JH|into IH1 N T UW0|is IH1 Z|isn't IH1 Z AH0 N T|island AY1 L AH0 N D|it IH1 T
iron AY1 ER0 N|its IH1 T S|it's IH1 T S|kind K AY1 N D|know N OW1|laugh L AE1 F|learn L ER1 N|live L IH1 V|lived L IH1 V D
listen L IH1 S AH0 N|little L IH1 T AH0 L|lose L UW1 Z|love L AH1 V|machine M AH0 SH IY1 N|many M EH1 N IY0|me M IY1
memory M EH1 M ER0 IY0|mind M AY1 N D|minute M IH1 N AH0 T|money M AH1 N IY0|month M AH1 N TH|months M AH1 N TH S
more M AO1 R|most M OW1 S T|mother M AH1 DH ER0|move M UW1 V|movie M UW1 V IY0|moved M UW1 V D|my M AY1|music M Y UW1 Z IH0 K
neither N IY1 DH ER0|never N EH1 V ER0|no N OW1|none N AH1 N|nothing N AH1 TH IH0 NG|number N AH1 M B ER0|ocean OW1 SH AH0 N
of AH1 V|off AO1 F|often AO1 F AH0 N|oh OW1|old OW1 L D|on AA1 N|once W AH1 N S|one W AH1 N|only OW1 N L IY0|open OW1 P AH0 N
or AO1 R|other AH1 DH ER0|others AH1 DH ER0 Z|our AW1 ER0|over OW1 V ER0|own OW1 N|people P IY1 P AH0 L|picture P IH1 K CH ER0
piece P IY1 S|poor P UH1 R|pretty P R IH1 T IY0|program P R OW1 G R AE2 M|pull P UH1 L|push P UH1 SH|put P UH1 T
question K W EH1 S CH AH0 N|quiet K W AY1 AH0 T|ready R EH1 D IY0|read R IY1 D|real R IY1 L|really R IH1 L IY0|said S EH1 D
says S EH1 Z|school S K UW1 L|science S AY1 AH0 N S|sea S IY1|second S EH1 K AH0 N D|seven S EH1 V AH0 N|several S EH1 V R AH0 L
she SH IY1|shoe SH UW1|should SH UH1 D|shouldn't SH UH1 D AH0 N T|shoulder SH OW1 L D ER0|so S OW1|some S AH1 M
something S AH1 M TH IH0 NG|son S AH1 N|soul S OW1 L|special S P EH1 SH AH0 L|speech S P IY1 CH|stood S T UH1 D|sure SH UH1 R
sugar SH UH1 G ER0|sword S AO1 R D|sometimes S AH1 M T AY2 M Z|tomorrow T AH0 M AA1 R OW2|toward T AH0 W AO1 R D
than DH AE1 N|that DH AE1 T|that's DH AE1 T S|the DH AH0|their DH EH1 R|them DH EH1 M|then DH EH1 N|there DH EH1 R
these DH IY1 Z|they DH EY1|they're DH EH1 R|this DH IH1 S|those DH OW1 Z|though DH OW1|thought TH AO1 T|through TH R UW1
to T UW1|today T AH0 D EY1|together T AH0 G EH1 DH ER0|too T UW1|touch T AH1 CH|trouble T R AH1 B AH0 L|truth T R UW1 TH
two T UW1|toward T AH0 W AO1 R D|tough T AH1 F|tongue T AH1 NG|under AH1 N D ER0|until AH0 N T IH1 L|up AH1 P|us AH1 S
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
modern M AA1 D ER0 N|product P R AA1 D AH0 K T|city S IH1 T IY0|study S T AH1 D IY0|copy K AA1 P IY0|limit L IH1 M AH0 T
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
- : a : lk : AO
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
- : dge : - : JH
- : dg : - : JH
- : dd : - : D
[^aeiou]i : ed : $ : D
i : ed : $ : D
[td] : ed : $ : IH0 D
[pkfscxh] : ed : $ : T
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
^b : e : [cdfghlnstw] : IH0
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
[^aeiouylr] : led : $ : AH0 L D
- : ll : - : L
- : l : - : L
- : mm : - : M
- : mn : $ : M
- : m : - : M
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
PREFIX = re.compile(r"^(?:ex(?=[aeiou])|(?:aff|acc|app|att|ass|ann|supp|succ|suff|eff|opp|occ|corr)(?=[aeiourl])|(?:a(?=[bcdfglmnprstw][^bcdfgkpst]?[aeiou])|be|com|con|de|dis|ex|en|em|for|im|in|mis|ob|per|pre|pro|re|sub|sur|sus|to|un)[bcdfghjklmnpqrstvw])")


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
        elif PREFIX.match(word) and len(full) > 1 and len(at) <= 3:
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
    if w in EXCEPTIONS:
        return list(EXCEPTIONS[w])
    if len(w) == 1:
        return LETTERS[w].split()
    if (word.isupper() and len(w) <= 5 and not (re.search("[aeiouy]", w) and len(w) > 3)) or not re.search("[aeiouy]", w):
        return [p for c in w if c in LETTERS for p in LETTERS[c].split()]
    for ending, said in (("n't", ["AH0", "N", "T"]), ("'ll", ["AH0", "L"]), ("'re", ["ER0"]), ("'ve", ["V"]), ("'d", ["D"]), ("'m", ["M"])):
        if w.endswith(ending) and len(w) > len(ending):
            return pronounce(w[:-len(ending)]) + said
    if w.endswith("'s"):
        return add_s(pronounce(w[:-2]))
    w = w.replace("'", "")
    for ending in ("s", "ed", "ing", "ly", "er", "ness", "less", "ful"):        # an exception with an ending
        stem = w[:-len(ending)]
        if w.endswith(ending) and len(stem) > 2:
            for s in (stem, stem + "e") + ((stem[:-1],) if stem[-1:] == stem[-2:-1] else ()):
                if s in EXCEPTIONS:
                    p = list(EXCEPTIONS[s])
                    if ending == "s":
                        return add_s(p)
                    if ending == "ed":
                        return p + (["IH0", "D"] if p[-1] in ("T", "D") else ["T"] if p[-1] in UNVOICED else ["D"])
                    return p + {"ing": ["IH0", "NG"], "ly": ["L", "IY0"], "er": ["ER0"], "ness": ["N", "AH0", "S"],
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
