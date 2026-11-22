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

def find_documents(
    db,
    *,
    match=None,
    nrc=None,
    birth_place=None,
    birth_years=(),
    registration_place=None,
    registration_years=(),
    only_review=False,
    limit=50,
):
    """Return documents satisfying all supplied search conditions."""
    where = [
        "d.status = 'awaiting_confirmation'"
        if only_review
        else "d.status = 'confirmed'"
    ]
    params = []

    has_field = (
        "EXISTS (SELECT 1 FROM document_fields f "
        "WHERE f.document_id = d.id "
        "AND f.field_name = ? AND {test})"
    )

    if match:
        where.append(
            "d.id IN (SELECT document_id FROM search_index "
            "WHERE search_index MATCH ?)"
        )
        params.append(match)

    if nrc:
        where.append(has_field.format(test="f.value = ? COLLATE NOCASE"))
        params += ["nrc_number", nrc]

    if birth_place:
        where.append(has_field.format(test="f.value = ? COLLATE NOCASE"))
        params += ["place", birth_place]

    if birth_years:
        test = "(" + " OR ".join("f.value LIKE ?" for _ in birth_years) + ")"
        where.append(has_field.format(test=test))
        params += ["date"] + [f"%{year}%" for year in birth_years]

    if registration_place:
        where.append(has_field.format(test="f.value = ? COLLATE NOCASE"))
        params += ["place_of_registration", registration_place]

    if registration_years:
        test = "(" + " OR ".join("f.value LIKE ?" for _ in registration_years) + ")"
        where.append(has_field.format(test=test))
        params += ["registration_date"] + [
            f"%{year}%" for year in registration_years
        ]


    sql = (
        "SELECT d.id, d.original_name, d.status, d.created_at "
        "FROM documents d WHERE "
        + " AND ".join(where)
        + " ORDER BY d.id DESC LIMIT ?"
    )

    return db.execute(sql, params + [limit]).fetchall()


def match_expression(words):
    """Turn words into a safe full-text query. Each word may be the start of a longer word (jan finds Jane)."""
    tokens = [w for w in words if w][:10]
    return " ".join(f'"{t}"*' for t in tokens) or None


def words_in(text):
    return re.findall(r"[^\W_]+", text) # letters and digits only, so no special characters get through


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


def topic_search(
    db,
    birth_place,
    birth_year,
    registration_place,
    registration_year,
    only_review,
    limit,
):
    """Browse records using separate birth and registration filters."""

    docs = find_documents(
        db,
        birth_place=birth_place or None,
        birth_years=[birth_year] if birth_year else (),
        registration_place=registration_place or None,
        registration_years=[registration_year] if registration_year else (),
        only_review=only_review,
        limit=limit,
    )

    understood = (
        [f"place of birth: {birth_place}"] if birth_place else []
    ) + (
        [f"year of birth: {birth_year}"] if birth_year else []
    ) + (
        [f"place of registration: {registration_place}"]
        if registration_place else []
    ) + (
        [f"year of registration: {registration_year}"]
        if registration_year else []
    ) + (
        ["only records that need checking"] if only_review else []
    )

    return docs, [], understood



def parse_natural(sentence, birth_places, registration_places, nrc_pattern):
    """Extract search details using separate birth and registration clauses."""

    text = sentence
    parsed = {
        "nrc": None,
        "birth_place": None,
        "birth_years": [],
        "registration_place": None,
        "registration_years": [],
        "words": [],
        "clarification": None,
    }

    found = re.search(nrc_pattern, text)
    if found:
        parsed["nrc"] = found.group(0)
        text = text[:found.start()] + " " + text[found.end():]

    birth_pattern = re.compile(r"\b(born|birth)\b", re.IGNORECASE)
    registration_pattern = re.compile(
        r"\b(registered|registration)\b", re.IGNORECASE
    )

    intent_patterns = {
        "birth": birth_pattern,
        "registration": registration_pattern,
    }

    fuzzy_pattern = re.compile(
        r"\b(around|about|circa|approximately|near)\b",
        re.IGNORECASE,
    )

    known_places = sorted(
        set(birth_places) | set(registration_places),
        key=len,
        reverse=True,
    )

    unclassified_values = []
    removed_spans = []
    clauses = list(re.finditer(
        r"[^,;]+?(?=\b(?:and|but)\b|[,;]|$)",
        text,
        re.IGNORECASE,
    ))

    def assign_place(category, place):
        key = f"{category}_place"
        existing = parsed[key]

        if existing and existing.casefold() != place.casefold():
            unclassified_values.append(place)
        else:
            parsed[key] = place

    for clause_match in clauses:
        clause = clause_match.group(0)
        clause_start = clause_match.start()

        intent_matches = []

        for category, pattern in intent_patterns.items():
            for match in pattern.finditer(clause):
                intent_matches.append((match.start(), category, match.end()))
                removed_spans.append((
                    clause_start + match.start(),
                    clause_start + match.end(),
                ))

        intent_matches.sort()

        def get_intent(position):
            preceding = [
                item for item in intent_matches
                if item[0] < position
            ]

            if not preceding:
                return None

            return preceding[-1][1]

        # Extract years within this clause.
        for year_match in re.finditer(
            r"\b(1[89]\d\d|20\d\d)\b",
            clause,
        ):
            intent = get_intent(year_match.start())

            if intent is None:
                unclassified_values.append(year_match.group(1))
            else:
                target = f"{intent}_years"

                preceding_intent = [
                    item for item in intent_matches
                    if item[0] < year_match.start()
                ]

                phrase_start = (
                    preceding_intent[-1][2]
                    if preceding_intent else 0
                )

                phrase = clause[phrase_start:year_match.start()]
                fuzzy = bool(fuzzy_pattern.search(phrase))

                spread = 2 if fuzzy else 0
                year_value = int(year_match.group(1))

                parsed[target].extend(range(
                    year_value - spread,
                    year_value + spread + 1,
                ))

            removed_spans.append((
                clause_start + year_match.start(),
                clause_start + year_match.end(),
            ))

        # Extract every occurrence of each known place.
        place_spans = []

        for place in known_places:
            for match in re.finditer(
                rf"\b{re.escape(place)}\b",
                clause,
                re.IGNORECASE,
            ):
                if any(
                    match.start() < end and match.end() > start
                    for start, end in place_spans
                ):
                    continue

                place_spans.append((match.start(), match.end()))

                intent = get_intent(match.start())

                if intent is None:
                    unclassified_values.append(place)
                else:
                    assign_place(intent, place)

                removed_spans.append((
                    clause_start + match.start(),
                    clause_start + match.end(),
                ))

    # Remove recognised values and intent words before keyword extraction.
    for start, end in sorted(set(removed_spans), reverse=True):
        text = text[:start] + " " + text[end:]

    parsed["clarification"] = None

    if unclassified_values:
        parsed["clarification"] = (
            "Please clarify your search. Are you looking for records based on "
            "Date or Place of Birth, or Date or Place of Registration? "
            "Please include words such as 'born' or 'registered'."
        )

    parsed["words"] = [
        word for word in words_in(text)
        if word.lower() not in STOP_WORDS and len(word) > 1
    ]

    return parsed

def natural_search(db, sentence, nrc_pattern, limit):
    """Search using natural language while keeping birth and registration separate."""

    birth_places = [
        row["value"] for row in db.execute(
            "SELECT DISTINCT f.value FROM document_fields f "
            "JOIN documents d ON d.id = f.document_id "
            "WHERE d.status = 'confirmed' "
            "AND f.field_name = 'place' AND f.value != ''"
        )
    ]

    registration_places = [
        row["value"] for row in db.execute(
            "SELECT DISTINCT f.value FROM document_fields f "
            "JOIN documents d ON d.id = f.document_id "
            "WHERE d.status = 'confirmed' "
            "AND f.field_name = 'place_of_registration' AND f.value != ''"
        )
    ]

    parsed = parse_natural(
        sentence,
        birth_places,
        registration_places,
        nrc_pattern,
    )

    understood = []

    if parsed["words"]:
        understood.append(f"words: {', '.join(parsed['words'])}")

    if parsed["nrc"]:
        understood.append(f"NRC number: {parsed['nrc']}")

    if parsed["birth_place"]:
        understood.append(f"place of birth: {parsed['birth_place']}")

    if parsed["birth_years"]:
        years = parsed["birth_years"]
        understood.append(
            f"year of birth: {years[0]}" if len(years) == 1
            else f"years of birth: {years[0]} to {years[-1]}"
        )

    if parsed["registration_place"]:
        understood.append(
            f"place of registration: {parsed['registration_place']}"
        )

    if parsed["registration_years"]:
        years = parsed["registration_years"]
        understood.append(
            f"year of registration: {years[0]}" if len(years) == 1
            else f"years of registration: {years[0]} to {years[-1]}"
        )

    if parsed["clarification"]:
        return [], [], understood, parsed["clarification"]

    docs = find_documents(
        db,
        match=match_expression(parsed["words"]),
        nrc=parsed["nrc"],
        birth_place=parsed["birth_place"],
        birth_years=parsed["birth_years"],
        registration_place=parsed["registration_place"],
        registration_years=parsed["registration_years"],
        limit=limit,
    )

    terms = (
        parsed["words"]
        + ([parsed["nrc"]] if parsed["nrc"] else [])
        + ([parsed["birth_place"]] if parsed["birth_place"] else [])
        + ([parsed["registration_place"]] if parsed["registration_place"] else [])
    )

    return docs, terms, understood, None


# ---------- the page ----------

@bp.get("/search")
@permission_required("search")
def page():
    db = get_db()
    config = current_app.config
    mode = request.args.get("mode", "keyword")
    mode = mode if mode in MODES else "keyword"
    q = request.args.get("q", "").strip()[:300]

    birth_place = request.args.get("birth_place", "").strip()[:100]
    birth_year = request.args.get("birth_year", "").strip()
    registration_place = request.args.get("registration_place", "").strip()[:100]
    registration_year = request.args.get("registration_year", "").strip()

    only_review = request.args.get("review") == "1"

    search_status = (
        "awaiting_confirmation" if only_review else "confirmed"
    )

    place_query = """
        SELECT DISTINCT f.value
        FROM document_fields f
        JOIN documents d ON d.id = f.document_id
        WHERE d.status = ?
          AND f.field_name = ?
          AND f.value != ''
        ORDER BY f.value
    """

    birth_places = [
        r["value"] for r in db.execute(
            place_query, (search_status, "place")
        )
    ]

    registration_places = [
        r["value"] for r in db.execute(
            place_query, (search_status, "place_of_registration")
        )
    ]

    context = {
        "mode": mode,
        "q": q,
        "birth_place": birth_place,
        "birth_year": birth_year,
        "registration_place": registration_place,
        "registration_year": registration_year,
        "only_review": only_review,
        "birth_places": birth_places,
        "registration_places": registration_places,
        "searched": False,
        "results": [],
        "understood": [],
        "elapsed_ms": 0,
        "error": None,
    }

    asked = bool(q) if mode != "topic" else (request.args.get("go") == "1")

    if (
        (birth_year and not re.fullmatch(r"\d{4}", birth_year))
        or (registration_year and not re.fullmatch(r"\d{4}", registration_year))
    ):
        context["error"] = "Both year fields must contain four digits, for example 1980."
        return render_template("search.html", **context)

    if not asked:
        return render_template("search.html", **context)

    limit = config["SEARCH_MAX_RESULTS"]
    started = time.perf_counter()

    if mode == "keyword":
        docs, terms, understood = keyword_search(
            db, q, config["NRC_PATTERN"], limit
        )
    elif mode == "topic":
        docs, terms, understood = topic_search(
            db,
            birth_place,
            birth_year,
            registration_place,
            registration_year,
            only_review,
            limit,
        )
    else:
        docs, terms, understood, clarification = natural_search(
            db, q, config["NRC_PATTERN"], limit
        )

        if clarification:
            context["error"] = clarification
            context["understood"] = understood
            return render_template("search.html", **context)

    results = add_details(db, docs, terms)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)

    record(
        "search",
        detail=(
            f"mode={mode}; q={q[:100]}; "
            f"birth_place={birth_place[:50]}; birth_year={birth_year}; "
            f"registration_place={registration_place[:50]}; "
            f"registration_year={registration_year}; "
            f"results={len(results)}; ms={elapsed_ms}"
        ),
    )

    context.update(
        searched=True,
        results=results,
        understood=understood,
        elapsed_ms=elapsed_ms,
    )

    return render_template("search.html", **context)
