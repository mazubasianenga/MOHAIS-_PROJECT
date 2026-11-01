"""Search: keyword, topic and natural language. All three work on the data already stored:
the search index (words in the text) and the document_fields table (name, NRC number, date, place).
Nothing here sends data outside the server."""
import re
import time
from flask import Blueprint, current_app, render_template, request
from markupsafe import Markup, escape
from .audit import record
from .auth import permission_required
from .model import get_db

bp = Blueprint("search", __name__)

MODES = ("keyword", "topic", "natural")

# Everyday words that carry no meaning for a search. They are ignored in natural-language search.
STOP_WORDS = {
    "a", "an", "the", "of", "in", "on", "at", "for", "from", "to", "with", "by", "and", "or", "who", "whose",
    "was", "were", "is", "are", "be", "been", "born", "registered", "living", "lived", "named", "called",
    "find", "show", "get", "search", "look", "looking", "list", "give", "me", "please", "all", "any",
    "record", "records", "document", "documents", "scan", "scans", "card", "cards", "nrc", "number", "numbers",
    "person", "people", "someone", "anyone", "about", "around", "circa", "approximately", "near", "year", "that", "have", "has",
}


# ---------- finding documents ----------

def find_documents(db, *, match=None, nrc=None, place=None, years=(), only_review=False, limit=50):
    """Return the documents that satisfy ALL the conditions given. A condition left out is not applied."""
    where, params = ["d.status != 'failed'"], []
    has_field = "EXISTS (SELECT 1 FROM document_fields f WHERE f.document_id = d.id AND f.field_name = ? AND {test})"

    if match:                                                  # words in the OCR text, through the search index
        where.append("d.id IN (SELECT document_id FROM search_index WHERE search_index MATCH ?)")
        params.append(match)
    if nrc:                                                    # exact NRC number
        where.append(has_field.format(test="f.value = ? COLLATE NOCASE"))
        params += ["nrc_number", nrc]
    if place:                                                  # exact place, ignoring capital letters
        where.append(has_field.format(test="f.value = ? COLLATE NOCASE"))
        params += ["place", place]
    if years:                                                  # any of these years appears in the date
        test = "(" + " OR ".join("f.value LIKE ?" for _ in years) + ")"
        where.append(has_field.format(test=test))
        params += ["date"] + [f"%{y}%" for y in years]
    if only_review:
        where.append("d.status = 'needs_review'")

    sql = ("SELECT d.id, d.original_name, d.status, d.created_at FROM documents d WHERE "
           + " AND ".join(where) + " ORDER BY d.id DESC LIMIT ?")
    return db.execute(sql, params + [limit]).fetchall()


def match_expression(words):
    """Turn words into a safe full-text query. Each word may be the start of a longer word (jan finds Jane)."""
    tokens = [w for w in words if w][:10]
    return " ".join(f'"{t}"*' for t in tokens) or None


def words_in(text):
    return re.findall(r"[^\W_]+", text)                        # letters and digits only, so no special characters get through


# ---------- showing a result with the matching words highlighted ----------

def _highlighter(terms):
    pieces = [re.escape(t) + (r"\w*" if t.isalnum() else "") for t in sorted(set(terms), key=len, reverse=True) if t]
    return re.compile("|".join(pieces), re.IGNORECASE) if pieces else None


def make_snippet(text, terms, width=90):
    """A short piece of the OCR text around the first match, with matches inside <mark>. Everything else is escaped."""
    text = " ".join(text.split())
    pattern = _highlighter(terms)
    start = 0
    if pattern:
        first = pattern.search(text)
        if first:
            start = max(0, first.start() - width)
    piece = text[start:start + 2 * width]
    out = Markup("…") if start > 0 else Markup("")
    position = 0
    if pattern:
        for m in pattern.finditer(piece):
            out += escape(piece[position:m.start()]) + Markup("<mark>") + escape(m.group(0)) + Markup("</mark>")
            position = m.end()
    out += escape(piece[position:])
    if start + 2 * width < len(text):
        out += Markup("…")
    return out


def add_details(db, documents, terms):
    """Attach the stored fields and a highlighted snippet to each document found."""
    ids = [d["id"] for d in documents]
    if not ids:
        return []
    marks = ",".join("?" * len(ids))                           # only question marks are put in the SQL, never user text
    fields = {}
    for row in db.execute(f"SELECT document_id, field_name, value, needs_review FROM document_fields"
                          f" WHERE document_id IN ({marks})", ids):
        fields.setdefault(row["document_id"], {})[row["field_name"]] = row
    texts = {r["document_id"]: r["text"] for r in
             db.execute(f"SELECT document_id, text FROM ocr_results WHERE document_id IN ({marks})", ids)}
    return [{"id": d["id"], "name": d["original_name"], "status": d["status"], "created": d["created_at"],
             "fields": fields.get(d["id"], {}), "snippet": make_snippet(texts.get(d["id"], ""), terms)}
            for d in documents]


# ---------- the three search methods ----------

def keyword_search(db, text, nrc_pattern, limit):
    """Words, or an NRC number, or both. Returns (documents, terms_to_highlight, understood)."""
    nrc = None
    found = re.search(nrc_pattern, text)
    if found:
        nrc = found.group(0)
        text = text.replace(nrc, " ")
    words = words_in(text)
    docs = find_documents(db, match=match_expression(words), nrc=nrc, limit=limit)
    understood = ([f"NRC number: {nrc}"] if nrc else []) + ([f"words: {', '.join(words)}"] if words else [])
    return docs, words + ([nrc] if nrc else []), understood


def topic_search(db, place, year, only_review, limit):
    """Browse by place and year. With nothing chosen it lists the newest documents."""
    docs = find_documents(db, place=place or None, years=[year] if year else (), only_review=only_review, limit=limit)
    understood = ([f"place: {place}"] if place else []) + ([f"year: {year}"] if year else []) \
        + (["only records that need checking"] if only_review else [])
    return docs, [], understood


def parse_natural(sentence, known_places, nrc_pattern):
    """Understand a sentence with simple rules (no cloud AI, so data never leaves the server).
    It looks for: an NRC number, a year (with 'around' meaning plus or minus 2), a place we already know, and other words."""
    text = sentence
    parsed = {"nrc": None, "place": None, "years": [], "words": []}

    found = re.search(nrc_pattern, text)
    if found:
        parsed["nrc"] = found.group(0)
        text = text.replace(found.group(0), " ")

    fuzzy = re.search(r"\b(around|about|circa|approximately|near)\b", text, re.IGNORECASE) is not None
    year = re.search(r"\b(1[89]\d\d|20\d\d)\b", text)
    if year:
        spread = 2 if fuzzy else 0
        parsed["years"] = list(range(int(year.group(1)) - spread, int(year.group(1)) + spread + 1))
        text = text.replace(year.group(0), " ", 1)

    for place in sorted(known_places, key=len, reverse=True):  # longest first, so 'Kapiri Mposhi' beats 'Kapiri'
        if re.search(rf"\b{re.escape(place)}\b", text, re.IGNORECASE):
            parsed["place"] = place
            text = re.sub(rf"\b{re.escape(place)}\b", " ", text, count=1, flags=re.IGNORECASE)
            break

    parsed["words"] = [w for w in words_in(text) if w.lower() not in STOP_WORDS and len(w) > 1]
    return parsed


def natural_search(db, sentence, nrc_pattern, limit):
    known = [r["value"] for r in db.execute(
        "SELECT DISTINCT value FROM document_fields WHERE field_name = 'place' AND value != ''")]
    p = parse_natural(sentence, known, nrc_pattern)
    docs = find_documents(db, match=match_expression(p["words"]), nrc=p["nrc"], place=p["place"],
                          years=p["years"], limit=limit)
    understood = []
    if p["words"]:
        understood.append(f"words: {', '.join(p['words'])}")
    if p["nrc"]:
        understood.append(f"NRC number: {p['nrc']}")
    if p["place"]:
        understood.append(f"place: {p['place']}")
    if p["years"]:
        understood.append(f"year: {p['years'][0]}" if len(p["years"]) == 1 else f"years: {p['years'][0]} to {p['years'][-1]}")
    terms = p["words"] + ([p["nrc"]] if p["nrc"] else []) + ([p["place"]] if p["place"] else [])
    return docs, terms, understood


# ---------- the page ----------

@bp.get("/search")
@permission_required("search")
def page():
    db = get_db()
    config = current_app.config
    mode = request.args.get("mode", "keyword")
    mode = mode if mode in MODES else "keyword"
    q = request.args.get("q", "").strip()[:300]
    place = request.args.get("place", "").strip()[:100]
    year = request.args.get("year", "").strip()
    only_review = request.args.get("review") == "1"
    places = [r["value"] for r in db.execute(
        "SELECT DISTINCT value FROM document_fields WHERE field_name = 'place' AND value != '' ORDER BY value")]

    context = {"mode": mode, "q": q, "place": place, "year": year, "only_review": only_review, "places": places,
               "searched": False, "results": [], "understood": [], "elapsed_ms": 0, "error": None}

    asked = bool(q) if mode != "topic" else (request.args.get("go") == "1")
    if year and not re.fullmatch(r"\d{4}", year):
        context["error"] = "Year must have four digits, for example 1980."
        return render_template("search.html", **context)
    if not asked:
        return render_template("search.html", **context)

    limit = config["SEARCH_MAX_RESULTS"]
    started = time.perf_counter()
    if mode == "keyword":
        docs, terms, understood = keyword_search(db, q, config["NRC_PATTERN"], limit)
    elif mode == "topic":
        docs, terms, understood = topic_search(db, place, year, only_review, limit)
    else:
        docs, terms, understood = natural_search(db, q, config["NRC_PATTERN"], limit)
    results = add_details(db, docs, terms)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)

    record("search", detail=f"mode={mode}; q={q[:100]}; place={place[:50]}; year={year}; "
                            f"results={len(results)}; ms={elapsed_ms}")
    context.update(searched=True, results=results, understood=understood, elapsed_ms=elapsed_ms)
    return render_template("search.html", **context)