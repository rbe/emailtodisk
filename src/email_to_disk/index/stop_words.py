"""Words that get no second pass: function words, German and English (feature 42, decision 2a).

The second pass (`trigram`) finds a word inside a longer one: "Zahlung" in
"Mietzahlung". For a function word that is noise: "der" lies inside "fordert"
and "geänderten", "und" inside "Kündigungsfrist". A bare word of ``--text``
that is in `STOP_WORDS` is therefore not searched inside longer words; the
word table still finds it as a word, and it is never dropped from the query.

Membership rule: a word is in the list only if it is a function word AND a
reader would not type it in order to find a compound that contains it.
Articles, pronouns, prepositions, conjunctions, auxiliary and modal verb
forms, and common particles and adverbs ("auch", "noch", "nicht", "sehr")
qualify when the second condition holds. Written by hand from general
knowledge of the two languages, not taken from a package.

What does not: a content word, however noisy. "Zahlung", "Frist", "Plan",
"Tag", "Amt", "Zeit" and "Ende" are nouns people search for and stay
searchable inside compounds. So do function-word forms that are also a noun
people look for in compounds: "waren" (Backwaren), "wohl" (Kindeswohl), "soll"
(Sollzinsen), "laut" (Wortlaut; left to the owner). When in doubt, leave a
word out: a missing entry costs a few unrelated hits, a wrong one hides a
compound.

The entries below are written as the languages spell them; `STOP_WORDS` holds
them folded as the index folds (`match_fold`: case, diacritics, ß as ss), so a
comparison is made on the folded form. The fold has a price, accepted: "für"
also stops "fur", "über" also "uber", and "würde" also "wurde" and the noun
"Würde". A transliteration ("fuer", "ueber") is not caught.
"""

from __future__ import annotations

from email_to_disk.index.search_fold import match_fold

_GERMAN_TEXT = """
aber alle allem allen aller alles als also am an ander andere anderem anderen anderer anderes
anders auch auf aus bei beide beiden beim bin bis bist da dabei dadurch dafür dagegen daher
dahin damit danach daneben dann daran darauf daraus darin darüber darum davon davor dazu dazwischen
dein deine deinem deinen deiner deines dem den denn der deren des deshalb dessen dich die dies
diese diesem diesen dieser dieses dir doch dort du durch ein eine einem einen einer eines einige
einigen einiger einmal er es etwa etwas euch euer eure eurem euren eurer fast für gegen gewesen
hab habe haben habt hast hat hatte hatten hattest hattet hier hin hinter ich ihm ihn ihnen ihr
ihre ihrem ihren ihrer ihres im immer in indem ins ist ja jede jedem jeden jeder jedes jedoch
jene jenem jenen jener jenes kann kannst kein keine keinem keinen keiner keines können könnte
man manche manchem manchen mancher manches mehr mein meine meinem meinen meiner meines mich
mir mit muss musst müssen musste nach nachdem neben nicht nichts noch nun nur ob oder ohne sehr sei
seid sein seine seinem seinen seiner seines seit sich sie sind so solche solchem solchen solcher
sollen sollte sollten sondern sonst sowie sowohl über um und uns unser unsere unserem unseren
unserer unter viel viele vielen vom von vor während war warst was weder weil weiter welche
welchem welchen welcher welches wenn wer werde werden werdet wie wieder will wir wird wirst wo
wollen wollte wollten würde würden zu zum zur zwar zwischen
das dass daß schon jetzt wegen trotz obwohl worden mal eben erst gar ganz selbst bereits denen
möchte konnten halt pro statt
"""

_ENGLISH_TEXT = """
about above after again against all also am an and any are as at be because been before being
below between both but by can cannot could did do does doing down during each few for from further
had has have having he her here hers herself him himself his how if in into is it its itself just
me more most my myself no nor not now of off on once only or other ought our ours ourselves out over
own same shall she should so some such than that the their theirs them themselves then there these
they this those through to too under until up upon very was we were what when where which while who
whom why will with would you your yours yourself yourselves
must may might us yet via within without among
"""

STOP_WORDS: frozenset[str] = frozenset(
    match_fold(word) for word in (*_GERMAN_TEXT.split(), *_ENGLISH_TEXT.split())
)


def is_stop_word(word: str) -> bool:
    """Whether ``word`` (any case or spelling the table folds alike) is a function word."""
    return match_fold(word) in STOP_WORDS
