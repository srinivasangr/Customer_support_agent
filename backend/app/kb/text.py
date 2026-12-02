import re

STOPWORDS = set(
    "a an and are as at be by can do does for from has have how i if in is it its my of on or our so "
    "that the their them then there this to was we what when where which who why will with you your me".split()
)


def words(text: str) -> list[str]:
    """Lowercase words without filler words; a simple plural 's' is dropped."""
    found = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]
    return [w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w for w in found]
