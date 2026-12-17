#!/usr/bin/env python3
"""Daily Job Digest & Notification for Everth Bolivar (Dual Profile).

Executes 2 independent daily job searches tailored to Everth Bolivar's CVs:
1. "SENIOR DATA ENGINEER | CLOUD (AWS), ETL, DATA WAREHOUSING & BI" (CV_BA_SDE_ESP.pdf)
   -> Email / Issue: "SENIOR DATA ENGINEER VACANTES <fecha>"
2. "AI PRODUCT & AGENTIC ENGINEER | ARQUITECTURA DE SISTEMAS IA, APIS Y AUTOMATIZACIÓN" (CV_BB_AI_PAE_ESP.pdf)
   -> Email / Issue: "AGENTIC ENGINEER VACANTES <fecha>"

Enforces strict English language filters (discards advanced/fluent/bilingual English requirements)
and delivers alerts via Gmail SMTP or guaranteed GitHub Issue assignments.
"""

import argparse
import datetime
import html as html_lib
import json
import os
import re
import smtplib
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Paths
REPO_ROOT = Path(__file__).resolve().parent.parent
SEEN_JOBS_FILE = REPO_ROOT / "job_scraper" / "seen_jobs.json"
LINKEDIN_CLI = REPO_ROOT / ".agents" / "skills" / "linkedin-search" / "cli" / "src" / "cli.ts"

# Geographic filters: ONLY Argentina and LATAM / South America / Worldwide remote roles
ALLOWED_LOCATIONS = {
    "argentina", "buenos aires", "córdoba", "cordoba", "rosario", "mendoza", "santa fe",
    "tucumán", "tucuman", "la plata", "mar del plata", "salta", "neuquén", "neuquen",
    "latin america", "latam", "latinoamérica", "latinoamerica", "américa latina", "america latina",
    "sudamérica", "sudamerica", "south america", "worldwide", "global", "anywhere"
}

DISALLOWED_LOCATIONS = {
    "india", "bengaluru", "bangalore", "mumbai", "delhi", "hyderabad", "pune", "noida", "chennai", "gurugram",
    "china", "beijing", "shanghai", "shenzhen",
    "canada", "toronto", "vancouver", "ontario", "montreal", "quebec", "ottawa", "alberta", "calgary",
    "united states", "usa", "us", "california", "new york", "texas", "washington", "chicago",
    "united kingdom", "uk", "london", "england", "scotland", "manchester",
    "australia", "sydney", "melbourne", "brisbane",
    "germany", "deutschland", "berlin", "munich", "frankfurt",
    "poland", "polska", "warsaw", "krakow", "wroclaw", "gdansk",
    "france", "paris",
    "japan", "tokyo",
    "netherlands", "amsterdam",
    "ireland", "dublin",
    "singapore", "new zealand", "switzerland", "sweden", "austria", "belgium", "denmark", "norway", "finland",
    "spain", "españa", "madrid", "barcelona", "valencia", "sevilla",
    "mexico", "méxico", "cdmx", "guadalajara", "monterrey",
    "colombia", "bogota", "bogotá", "medellin", "medellín", "cali",
    "chile", "santiago", "peru", "perú", "lima", "uruguay", "montevideo",
    "ecuador", "quito", "guayaquil", "costa rica", "san jose", "san josé",
    "panama", "panamá", "venezuela", "caracas", "bolivia", "paraguay", "guatemala",
    "dominican republic", "república dominicana"
}

# =====================================================================
# 1. MODALITY FILTER: Must be strictly Remote (100% Remoto / Remota),
#    EXCLUDING any hybrid ("hibrido", "hibrida") or onsite ("presencial")
# =====================================================================
DISQUALIFIED_MODALITY_PATTERNS = [
    # Hybrid patterns (Spanish & English)
    r"\b(h[ií]brid[oa]s?|hybrid)\b",
    r"\b(semi[- ]?presencial(?:es)?|semipresencial(?:es)?)\b",
    r"\bmodelo\s+h[ií]brid[oa]\b",
    r"\besquema\s+h[ií]brid[oa]\b",
    r"\bmodalidad\s+h[ií]brid[oa]\b",
    r"\bwork\s+model\s*[:\-–—]?\s*hybrid\b",
    r"\bhybrid\s+(?:work|model|role|position|setup|environment)\b",
    r"\bhybrid\s+\d+[\-\s]?\d*\s*(?:days?|times?|veces|d[ií]as)\b",
    r"\b\d+[\-\s]?\d*\s*(?:days?|d[ií]as|veces|times?)\s*(?:a\s+la\s+semana|por\s+semana|per\s+week|\/week)\s*(?:en\s+la\s+oficina|in\s+the\s+office|en\s+oficina|in\s+office|presencial|h[ií]brid[oa]|hybrid)?\b",
    r"\b(?:teletrabajo|remoto|home[- ]?office)\s+(?:en\s+un\s+|de\s+un\s+|al\s+|del\s+)?([1-9][0-9]?%)(?!\d)",
    r"(?<!\d)([1-9][0-9]?%)\s*(?:de\s+)?(?:teletrabajo|remoto|home[- ]?office)\b",
    r"\bposibilidad\s+de\s+teletrabajo\b",
    r"\bteletrabajo\s+parcial\b",
    r"\btrabajo\s+mixto\b",
    r"\bmodalidad\s+mixta\b",
    r"\bsemi[- ]?remot[oa]\b",
    r"\bremoto\s+temporal\b",
    r"\btemporarily[-_ ]remote\b",

    # Presencial / On-site patterns (Spanish & English)
    r"\b(presencial(?:es)?|presencialidad|presencialmente|on[- ]?site|in[- ]?person)\b",
    r"\bmodalidad\s+presencial\b",
    r"\btrabajo\s+presencial\b",
    r"\ben\s+(?:la\s+|las\s+)?oficina(?:s)?\b",
    r"\bir\s+a\s+la\s+oficina\b",
    r"\basistir\s+a\s+la\s+oficina\b",
    r"\bacudir\s+a\s+la\s+oficina\b",
    r"\bvisitar\s+la\s+oficina\b",
    r"\basistencia\s+a\s+(?:la\s+|las\s+)?oficina(?:s)?\b",
    r"\btrabajo\s+en\s+oficina(?:s)?\b",
    r"\binstalaciones\s+de\s+la\s+(?:central|empresa|sede|oficina)\b",
    r"\boffice[- ]based\b",
    r"\bwork\s+from\s+office\b",
]

COMPILED_MODALITY_DISQUALIFIED = re.compile("|".join(DISQUALIFIED_MODALITY_PATTERNS), re.IGNORECASE)

MODALITY_NEGATION = re.compile(
    r"\b(no|not|nada|cero|sin|100%\s+remoto,\s*no|100%\s+remoto\s+sin)\s+(?:es\s+|d[ií]as\s+|de\s+)?(h[ií]brid[oa]s?|presencial(?:es)?|presencialidad|presencialmente|hybrid|on[- ]?site|en\s+(?:la\s+)?oficina)\b",
    re.IGNORECASE
)

REMOTE_CONFIRMATION_PATTERN = re.compile(
    r"\b(remot[oa]s?|remote|teletrabajo|home[- ]?office|work\s+from\s+home|wfh)\b",
    re.IGNORECASE
)


def has_disqualified_modality(text: str) -> tuple[bool, str]:
    """Check if job mentions hybrid or on-site modality (not 100% remote)."""
    if not text:
        return False, ""
    clean = clean_html_text(text)

    for m in COMPILED_MODALITY_DISQUALIFIED.finditer(clean):
        # Check if preceded by negation (e.g. 'no presencial', 'nada de presencial', 'no híbrido')
        start = max(0, m.start() - 30)
        span = clean[start:min(len(clean), m.end() + 15)]
        if MODALITY_NEGATION.search(span):
            continue
        return True, m.group(0)

    return False, ""


def is_confirmed_remote(text: str) -> bool:
    """Verify that the job text confirms remote / teletrabajo modality."""
    if not text:
        return False
    return bool(REMOTE_CONFIRMATION_PATTERN.search(clean_html_text(text)))


# =====================================================================
# 1B. RESIDENCY FILTER: Must allow candidates residing in Argentina
# =====================================================================
FOREIGN_COUNTRIES_AND_CITIES = (
    r"chile|espa[ñn]a|spain|m[eé]xico|mexico|colombia|per[uú]|peru|uruguay|ecuador|"
    r"costa\s+rica|panam[aá]|panama|venezuela|bolivia|paraguay|guatemala|"
    r"rep[uú]blica\s+dominicana|republica\s+dominicana|el\s+salvador|honduras|nicaragua|"
    r"puerto\s+rico|brasil|brazil|estados\s+unidos|ee\.?\s*uu\.?|usa|united\s+states|"
    r"canad[aá]|canada|reino\s+unido|united\s+kingdom|uni[oó]n\s+europea|union\s+europea|"
    r"europa|europe|portugal|alemania|francia|italia|"
    r"madrid|barcelona|valencia|sevilla|bilbao|m[aá]laga|malaga|zaragoza|"
    r"santiago\s+de\s+chile|valpara[ií]so|valparaiso|vi[ñn]a\s+del\s+mar|"
    r"cdmx|ciudad\s+de\s+m[eé]xico|ciudad\s+de\s+mexico|guadalajara|monterrey|quer[eé]taro|puebla|"
    r"bogot[aá]|bogota|medell[ií]n|medellin|cali|barranquilla|cartagena|"
    r"lima|arequipa|montevideo|quito|guayaquil|san\s+jos[eé]|san\s+jose|caracas|asunci[oó]n|asuncion|la\s+paz|santo\s+domingo"
)

FOREIGN_RESIDENCY_PATTERNS = [
    re.compile(
        rf"\b(?:residencia|residir|residente[s]?|residenciad[oa]s?|residiendo|radicad[oa]s?|ubicad[oa]s?|localizad[oa]s?|basad[oa]s?|domiciliad[oa]s?|domicilio|vivir|viviendo|encontrarse|reside|residing|located|based|living)\b[^.;\n]{{0,35}}\b(?:{FOREIGN_COUNTRIES_AND_CITIES})\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:{FOREIGN_COUNTRIES_AND_CITIES})\b[^.;\n]{{0,20}}\b(?:only|solamente|[uú]nicamente|unicamente|excluyente|obligatorio|residencia|residente[s]?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:solo|s[oó]lo|solamente|[uú]nicamente|unicamente|exclusiv(?:o|a|amente)|only(?:\s+in|\s+for)?|aplicable\s+(?:solo\s+)?a|v[aá]lido\s+(?:solo\s+)?(?:en|para)|dirigido\s+a\s+residentes\s+de)\b[^.;\n]{{0,25}}\b(?:{FOREIGN_COUNTRIES_AND_CITIES})\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:100%\s+)?(?:remot[oa]|teletrabajo|home[- ]?office|remote)\s*(?:(?:en|desde|para|in|from)\s+|[-–—:/\(]\s*)?(?:{FOREIGN_COUNTRIES_AND_CITIES})\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:{FOREIGN_COUNTRIES_AND_CITIES})\s*[-–—:/\(]\s*(?:100%\s+)?(?:remot[oa]|teletrabajo|remote)\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:permiso|autorizaci[oó]n|visa|derecho)\s+(?:de\s+|para\s+)?(?:trabajo|trabajar|residencia)\s+(?:en|para|vigente\s+en)\s+(?:{FOREIGN_COUNTRIES_AND_CITIES})\b",
        re.IGNORECASE,
    ),
]

FOREIGN_PAYROLL_PATTERN = re.compile(
    r"\b(?:"
    r"rut\s+(?:vigente|chileno)|c[eé]dula\s+de\s+identidad\s+chilena|residencia\s+definitiva\s+en\s+chile|fonasa|isapre|"
    r"nie\s+(?:vigente|en\s+vigor)|dni\s+espa[ñn]ol|seguridad\s+social\s+espa[ñn]ola|alta\s+en\s+(?:la\s+)?seguridad\s+social|contrato\s+indefinido\s+en\s+espa[ñn]a|"
    r"imss|infonavit|curp|rfc\s+activo|prestaciones\s+(?:de\s+ley|superiores\s+a\s+las\s+de\s+ley)|"
    r"ingreso\s+a\s+planilla|en\s+planilla\s+desde|essalud|"
    r"cesant[ií]as|caja\s+de\s+compensaci[oó]n\s+familiar|"
    r"vale[- ]refei[cç][aã]o|vale[- ]alimenta[cç][aã]o"
    r")\b",
    re.IGNORECASE,
)

CLAUSE_ALLOWS_ARGENTINA = re.compile(
    r"\b(?:argentina|latam|latinoam[eé]rica|am[eé]rica\s+latina|sudam[eé]rica|south\s+america|cualquier\s+pa[ií]s|todo\s+el\s+mundo|worldwide|anywhere)\b",
    re.IGNORECASE,
)
CLAUSE_STRICT_ARGENTINA = re.compile(r"\bargentina\b", re.IGNORECASE)
ELIGIBLE_GOB_REGIONS = {
    "south_america", "sudamérica", "sudamerica", "latin_america", "latam",
    "latinoamérica", "latinoamerica", "américa latina", "america latina",
    "americas", "worldwide", "global", "anywhere", "spanish_speaking",
}


def _extract_clause_window(text: str, start: int, end: int) -> str:
    left = max(text.rfind(".", 0, start), text.rfind(";", 0, start), text.rfind("\n", 0, start))
    win_start = max(0, left + 1, start - 120)
    right_candidates = [pos for pos in (text.find(".", end), text.find(";", end), text.find("\n", end)) if pos != -1]
    win_end = min([len(text), end + 120] + right_candidates)
    return text[win_start:win_end]


def has_foreign_residency_restriction(text: str) -> tuple[bool, str]:
    """Detect if the job restricts residency, remote work or local payroll to countries outside Argentina."""
    if not text:
        return False, ""
    clean = clean_html_text(text)

    for pat in FOREIGN_RESIDENCY_PATTERNS:
        for m in pat.finditer(clean):
            clause = _extract_clause_window(clean, m.start(), m.end())
            if CLAUSE_ALLOWS_ARGENTINA.search(clause):
                continue
            return True, m.group(0)

    for m in FOREIGN_PAYROLL_PATTERN.finditer(clean):
        clause = _extract_clause_window(clean, m.start(), m.end())
        if CLAUSE_STRICT_ARGENTINA.search(clause):
            continue
        return True, m.group(0)

    return False, ""


def is_gob_eligible_from_argentina(attrs: dict) -> bool:
    """Verify that a Get on Board remote job accepts candidates residing in Argentina."""
    remote_mod = str(attrs.get("remote_modality") or "").lower()
    if remote_mod and remote_mod not in ("fully_remote", "remote_local"):
        return False

    tenants = (attrs.get("location_tenants") or {}).get("data") or []
    regions = (attrs.get("location_regions") or {}).get("data") or []
    cities = (attrs.get("location_cities") or {}).get("data") or []
    countries = [c for c in (attrs.get("countries") or []) if isinstance(c, str) and c.strip().lower() != "remote"]

    if remote_mod == "fully_remote" and not (tenants or regions or cities or countries):
        return True
    if not (tenants or regions or cities or countries):
        return True

    for t in tenants:
        tid = str(t.get("id") or "").lower()
        tname = str((t.get("attributes") or {}).get("name") or "").lower()
        if "argentina" in tid or "argentina" in tname:
            return True

    for c in countries:
        if "argentina" in c.lower():
            return True

    for c in cities:
        cname = str((c.get("attributes") or {}).get("name") or "").lower()
        if "argentina" in cname or any(ar in cname for ar in ("buenos aires", "córdoba", "cordoba", "rosario", "mendoza", "santa fe")):
            return True

    for r in regions:
        rid = str(r.get("id") or "").lower()
        rname = str((r.get("attributes") or {}).get("name") or "").lower()
        if rid in ELIGIBLE_GOB_REGIONS or rname in ELIGIBLE_GOB_REGIONS:
            return True

    return False


# =====================================================================
# 2. LANGUAGE FILTER: Exclude "english", "advanced english",
#    "intermediate english", prefer vacancies written in Spanish
# =====================================================================
SPANISH_STOPWORDS = {
    "de", "la", "el", "en", "y", "a", "los", "del", "se", "las", "por", "un", "para",
    "con", "no", "una", "su", "al", "lo", "como", "más", "pero", "sus", "le", "ya",
    "este", "esta", "entre", "cuando", "muy", "sin", "sobre", "también", "hasta",
    "hay", "donde", "quien", "desde", "todo", "todos", "nos", "durante", "uno", "les",
    "ni", "contra", "otros", "ese", "eso", "esto", "antes", "algunos", "unos", "experiencia",
    "requisitos", "conocimiento", "habilidades", "empresa", "modalidad", "funciones",
    "buscamos", "nuestro", "nuestra", "equipo", "trabajo", "años", "beneficios", "remoto",
    "vacante", "datos", "desarrollo", "diseño", "proyectos", "tecnología", "profesional"
}

ENGLISH_STOPWORDS = {
    "the", "and", "to", "of", "a", "in", "is", "that", "for", "you", "it", "with", "on",
    "as", "are", "at", "be", "this", "have", "from", "or", "one", "had", "by", "word",
    "but", "not", "what", "all", "were", "we", "when", "your", "can", "said", "there",
    "use", "an", "each", "which", "she", "do", "how", "their", "if", "will", "up",
    "other", "about", "out", "many", "then", "them", "these", "so", "some", "her",
    "would", "make", "like", "him", "into", "time", "has", "look", "two", "more",
    "write", "go", "see", "number", "way", "could", "people", "my", "than", "first",
    "been", "call", "who", "its", "now", "find", "requirements", "responsibilities",
    "experience", "role", "team", "work", "looking", "skills", "qualifications", "our",
    "join", "we're", "you'll", "what", "about", "benefits", "remote", "company"
}


def is_text_in_english(text: str) -> tuple[bool, str]:
    """Detect if the text is predominantly written in English instead of Spanish."""
    if not text:
        return False, ""
    clean = clean_html_text(text).lower()
    words = re.findall(r"\b[a-záéíóúñü]{2,}\b", clean)
    if len(words) < 6:
        return False, ""

    es_count = sum(1 for w in words if w in SPANISH_STOPWORDS)
    en_count = sum(1 for w in words if w in ENGLISH_STOPWORDS)

    if len(words) >= 15:
        if en_count >= 5 and en_count > es_count:
            return True, f"vacante redactada en inglés (palabras EN: {en_count}, ES: {es_count})"
        if es_count < 5 and en_count >= 6:
            return True, f"vacante redactada en inglés (palabras EN: {en_count}, ES: {es_count})"
    else:
        if es_count == 0 and en_count >= 3:
            return True, f"vacante redactada en inglés (palabras EN: {en_count}, ES: {es_count})"

    return False, ""


# Strict patterns to exclude any job mentioning 'english', 'ingles'/'inglés' or English requirements
EXPLICIT_ENGLISH_PATTERNS = [
    r"\benglish\b",
    r"\bingl[eé]s\b",
    r"\b(?:bilingual|biling[uü]e)\b",
    r"\b(c1|c2)\s*(level|nivel)?\b",
    r"\b(b1|b2)\s*(level|nivel)\b",
    r"\bcv\s+(in\s+english|en\s+ingl[eé]s)\b",
    r"\b(submit|send)\s+(your\s+)?(cv|resume|application)\s+in\s+english\b",
    r"\b(interview|entrevista)[s]?\s+(in\s+english|en\s+ingl[eé]s)\b",
]

COMPILED_EXPLICIT_ENGLISH = re.compile("|".join(EXPLICIT_ENGLISH_PATTERNS), re.IGNORECASE)

# Common HTML cleaner for descriptions
def clean_html_text(text: str) -> str:
    if not text:
        return ""
    no_html = re.sub(r"<[^>]+>", " ", html_lib.unescape(text))
    return re.sub(r"\s+", " ", no_html).strip()


def has_english_requirement_or_content(text: str) -> tuple[bool, str]:
    """Check if text is written in English or mentions 'english'/'ingles'/'inglés' anywhere."""
    if not text:
        return False, ""
    clean = clean_html_text(text)

    # 1. Check if the whole text is predominantly written in English
    is_en, reason_en = is_text_in_english(clean)
    if is_en:
        return True, reason_en

    # 2. Strictly exclude any mention of 'english' or 'ingles'/'inglés' (no negation bypass)
    m = COMPILED_EXPLICIT_ENGLISH.search(clean)
    if m:
        return True, f"contiene '{m.group(0)}'"

    return False, ""


# Backward-compatible aliases
has_advanced_english_requirement = has_english_requirement_or_content
has_intermediate_or_higher_english = has_english_requirement_or_content

# Negative patterns that disqualify or heavily penalize junior/unrelated roles
COMMON_NEGATIVE_PATTERNS = [
    r"\b(junior|jr|trainee|intern|practicante|pasante)\b",
    r"\b(php|wordpress|ruby|rails|\.net|c#|flutter|swift|ios|android)\b",
    r"\b(qa\s*tester|qa\s*manual|scrum\s*master|ux\s*designer|ui\s*designer)\b",
]

# Profile Definitions
PROFILES = {
    "sde": {
        "id": "sde",
        "name": "SENIOR DATA ENGINEER | CLOUD (AWS), ETL, DATA WAREHOUSING & BI",
        "subtitle": "Cloud (AWS), ETL, Data Warehousing, Snowflake, Databricks, Airflow, PySpark & BI",
        "email_subject": "SENIOR DATA ENGINEER VACANTES {date}",
        "issue_title": "SENIOR DATA ENGINEER VACANTES {date} ({count} nuevas vacantes)",
        "issue_label": "job-digest-sde",
        "html_file": "daily_digest_sde.html",
        "theme_color_primary": "#1e3a8a",
        "theme_color_secondary": "#2563eb",
        "theme_gradient": "linear-gradient(135deg, #0f172a 0%, #1e3a8a 50%, #2563eb 100%)",
        "theme_icon": "🏢",
        "linkedin_queries": [
            # Argentina
            {"query": "Senior Data Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "Data Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "ETL Developer", "location": "Argentina", "remote": "remote"},
            {"query": "AWS Data Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "Data Warehouse Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "Ingeniero de Datos", "location": "Argentina", "remote": "remote"},
            # Latinoamérica / Sudamérica Remoto
            {"query": "Senior Data Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "Data Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "Ingeniero de Datos", "location": "Latin America", "remote": "remote"},
            {"query": "Snowflake Data Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "Databricks Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "AWS Data Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "Analytics Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "ETL Developer", "location": "Latin America", "remote": "remote"},
            {"query": "Data Engineer", "location": "South America", "remote": "remote"},
            {"query": "Ingeniero de Datos", "location": "South America", "remote": "remote"},
        ],
        "gob_categories": ["data-science-analytics", "programming"],
        "gob_keywords": [
            "data engineer", "ingeniero de datos", "analytics engineer", "etl",
            "snowflake", "databricks", "aws glue", "redshift", "airflow",
            "spark", "pyspark", "data warehouse", "powercenter", "teradata", "sql"
        ],
        "skills_patterns": [
            ("Snowflake", r"\bsnowflake\b"),
            ("Databricks", r"\bdatabricks\b"),
            ("AWS / Cloud", r"\b(aws|glue|redshift|s3|emr)\b"),
            ("Airflow", r"\bairflow\b"),
            ("Spark / PySpark", r"\b(spark|pyspark)\b"),
            ("Python", r"\bpython\b"),
            ("ETL / Pipelines", r"\b(etl|elt|pipeline[s]?)\b"),
            ("Data Warehouse", r"\b(data\s*warehouse|dwh|data\s*mart)\b"),
            ("Informatica / PowerCenter", r"\b(informatica|powercenter)\b"),
            ("SQL / Relacional", r"\b(sql|postgresql|postgres|oracle|teradata)\b"),
            ("Analytics Engineer", r"\banalytics\s*engineer\b"),
            ("Data Engineer", r"\b(data\s*engineer|ingeniero\s*de\s*datos)\b"),
            ("BI / Reporting", r"\b(power\s*bi|microstrategy|tableau|cognos)\b"),
            ("Big Data", r"\bbig\s*data\b"),
            ("Docker", r"\bdocker\b"),
        ],
        "role_regex": r"\b(data\s*engineer|ingeniero\s*de\s*datos|analytics\s*engineer|etl\s*developer|data\s*architect|arquitecto\s*de\s*datos)\b",
        "primary_skills": ["Snowflake", "Databricks", "AWS / Cloud", "Airflow", "Spark / PySpark"],
        "secondary_skills": ["Python", "ETL / Pipelines", "Data Warehouse", "Informatica / PowerCenter", "SQL / Relacional"],
    },
    "agentic": {
        "id": "agentic",
        "name": "AI PRODUCT & AGENTIC ENGINEER | ARQUITECTURA DE SISTEMAS IA, APIS Y AUTOMATIZACIÓN",
        "subtitle": "Flujos Agénticos Multi-LLM, APIs de LLMs, Python FastAPI, Chatbots, OCR & AWS Cloud",
        "email_subject": "AGENTIC ENGINEER VACANTES {date}",
        "issue_title": "AGENTIC ENGINEER VACANTES {date} ({count} nuevas vacantes)",
        "issue_label": "job-digest-agentic",
        "html_file": "daily_digest_agentic.html",
        "theme_color_primary": "#4f46e5",
        "theme_color_secondary": "#7c3aed",
        "theme_gradient": "linear-gradient(135deg, #09090b 0%, #311042 40%, #6d28d9 100%)",
        "theme_icon": "🤖",
        "linkedin_queries": [
            # Argentina
            {"query": "AI Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "Agentic Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "AI Product Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "Generative AI", "location": "Argentina", "remote": "remote"},
            {"query": "Python FastAPI", "location": "Argentina", "remote": "remote"},
            {"query": "AI Backend Engineer", "location": "Argentina", "remote": "remote"},
            {"query": "Inteligencia Artificial", "location": "Argentina", "remote": "remote"},
            # Latinoamérica / Sudamérica Remoto
            {"query": "AI Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "Agentic Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "Generative AI Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "LLM Engineer", "location": "Latin America", "remote": "remote"},
            {"query": "AI Solutions Architect", "location": "Latin America", "remote": "remote"},
            {"query": "Python FastAPI", "location": "Latin America", "remote": "remote"},
            {"query": "AI Developer", "location": "Latin America", "remote": "remote"},
            {"query": "Ingeniero Inteligencia Artificial", "location": "Latin America", "remote": "remote"},
            {"query": "AI Engineer", "location": "South America", "remote": "remote"},
            {"query": "Python FastAPI", "location": "South America", "remote": "remote"},
        ],
        "gob_categories": ["machine-learning-ai", "programming", "data-science-analytics"],
        "gob_keywords": [
            "ai", "ia", "artificial intelligence", "inteligencia artificial",
            "agent", "agente", "agentic", "llm", "genai", "generative ai",
            "fastapi", "python", "chatbot", "rag", "langchain", "llamaindex",
            "openai", "claude", "ocr", "computer vision", "machine learning"
        ],
        "skills_patterns": [
            ("Flujos Agénticos / Multi-Agent", r"\b(agentic|agent[s]?\s*de\s*ia|ai\s*agent[s]?|multi[- ]agent|langchain|llamaindex|crewai|autogen)\b"),
            ("Generative AI & LLMs", r"\b(llm[s]?|generative\s*ai|genai|ia\s*generativa|prompt\s*engineering|rag|vector\s*db|fine[- ]tuning)\b"),
            ("LLM Providers (Claude/OpenAI)", r"\b(openai|anthropic|claude|gemini|llama|mistral|ollama|deepseek|hugging\s*face)\b"),
            ("Chatbots & WhatsApp", r"\b(chatbot[s]?|whatsapp\s*api|conversational\s*ai|telegram\s*bot)\b"),
            ("Visión Computacional & OCR", r"\b(ocr|computer\s*vision|visi[oó]n\s*artificial|image\s*recognition)\b"),
            ("FastAPI & Python", r"\b(fastapi|python\s*backend|python)\b"),
            ("APIs RESTful & Backend", r"\b(rest\s*api|apis\s*restful|express|node\.?js|jwt|rbac)\b"),
            ("Frontend (React/TypeScript)", r"\b(react|typescript|javascript|pwa)\b"),
            ("Cloud AWS & DevOps", r"\b(aws|docker|ci[/-]cd|github\s*actions|linux)\b"),
            ("Bases de Datos & SQL", r"\b(postgresql|postgres|mysql|sql|redis|mongodb|qdrant|chroma|pinecone)\b"),
            ("Automatización de Procesos", r"\b(automatizaci[oó]n|process\s*automation|workflow)\b"),
            ("AI Architecture", r"\b(ai\s*architect|arquitecto\s*de\s*ia|solution[s]?\s*architect)\b"),
        ],
        "role_regex": r"\b(agentic\s*engineer|ai\s*product\s*engineer|ai\s*engineer|ingeniero\s*de\s*ia|ingeniero\s*de\s*inteligencia\s*artificial|generative\s*ai\s*engineer|llm\s*engineer|ai\s*backend\s*engineer|ai\s*developer|desarrollador\s*ia|ai\s*solutions\s*architect)\b",
        "primary_skills": [
            "Flujos Agénticos / Multi-Agent",
            "Generative AI & LLMs",
            "LLM Providers (Claude/OpenAI)",
            "Chatbots & WhatsApp",
            "FastAPI & Python",
            "AI Architecture",
        ],
        "secondary_skills": [
            "Visión Computacional & OCR",
            "APIs RESTful & Backend",
            "Cloud AWS & DevOps",
            "Bases de Datos & SQL",
            "Automatización de Procesos",
        ],
    },
}


def score_and_enrich_job(job: dict, profile_key: str) -> tuple[int, str, list[str]]:
    """Score a job against the selected candidate profile (sde or agentic)."""
    p_cfg = PROFILES[profile_key]
    title = (job.get("title") or "").strip()
    company = (job.get("company") or "").strip()
    location = (job.get("location") or "").strip()
    description = (job.get("description") or "").strip()
    text = f"{title} {company} {location} {description}".lower()

    # Disqualification if hybrid or on-site
    has_mod, _ = has_disqualified_modality(text)
    if has_mod:
        return 10, "BAJO", []

    # Disqualification if not confirmed remote
    if not is_confirmed_remote(text):
        return 10, "BAJO", []

    # Disqualification if English content or English requirement
    has_eng, _ = has_english_requirement_or_content(text)
    if has_eng:
        return 10, "BAJO", []

    # Disqualification if residency restricted outside Argentina
    has_res, _ = has_foreign_residency_restriction(text)
    if has_res:
        return 10, "BAJO", []

    # Disqualification / heavy penalty for junior or completely unrelated stacks
    for neg in COMMON_NEGATIVE_PATTERNS:
        if re.search(neg, text):
            return 10, "BAJO", []

    score = 40  # Base score for remote tech role in Hispanic / LATAM region

    # Seniority bonus
    if re.search(r"\b(senior|sr|lead|principal|architect|arquitecto|staff|head|founder)\b", text):
        score += 25
    elif re.search(r"\b(semi[- ]?senior|ssr|mid|middle)\b", text):
        score += 10

    # Direct Role Match
    if re.search(p_cfg["role_regex"], text):
        score += 25

    matched_skills = []
    primary_skills = set(p_cfg.get("primary_skills", []))
    secondary_skills = set(p_cfg.get("secondary_skills", []))

    for skill_name, pattern in p_cfg["skills_patterns"]:
        if re.search(pattern, text):
            matched_skills.append(skill_name)
            if skill_name in primary_skills:
                score += 15
            elif skill_name in secondary_skills:
                score += 10
            else:
                score += 5

    # Cap between 10 and 100
    final_score = max(10, min(100, score))

    if final_score >= 80:
        fit_level = "EXCELENTE"
    elif final_score >= 65:
        fit_level = "ALTO"
    elif final_score >= 45:
        fit_level = "BUENO"
    else:
        fit_level = "GENERAL"

    return final_score, fit_level, matched_skills


def is_hispanic_or_latam_job(job: dict) -> bool:
    """Ensure the job belongs to a Spanish-speaking country or Latin America."""
    portal = job.get("portal", "")
    if portal == "Get on Board":
        return True

    loc = (job.get("location") or "").lower()
    has_disallowed = any(d in loc for d in DISALLOWED_LOCATIONS)
    has_allowed = any(a in loc for a in ALLOWED_LOCATIONS)

    if has_disallowed and not has_allowed:
        return False
    if has_allowed:
        return True
    return False


def find_bun() -> str:
    """Locate Bun executable on the system."""
    import shutil
    bun_path = shutil.which("bun")
    if bun_path:
        return bun_path
    home = Path.home()
    windows_bun = home / ".bun" / "bin" / "bun.exe"
    if windows_bun.exists():
        return str(windows_bun)
    return "bun"


def load_seen_jobs() -> dict:
    """Load existing seen jobs dictionary, initializing dual-profile namespaces."""
    if not SEEN_JOBS_FILE.exists():
        return {"seen": {}, "seen_sde": {}, "seen_agentic": {}}
    try:
        data = json.loads(SEEN_JOBS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"seen": {}, "seen_sde": {}, "seen_agentic": {}}

        # Migrate or ensure profile keys exist
        if "seen_sde" not in data:
            data["seen_sde"] = dict(data.get("seen", {}))
        if "seen_agentic" not in data:
            data["seen_agentic"] = {}
        if "seen" not in data:
            data["seen"] = {}

        return data
    except Exception as e:
        print(f"[WARN] Error loading seen_jobs.json: {e}, starting fresh.", file=sys.stderr)
        return {"seen": {}, "seen_sde": {}, "seen_agentic": {}}


def save_seen_jobs(data: dict):
    """Save seen jobs dictionary atomically."""
    SEEN_JOBS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_file = SEEN_JOBS_FILE.with_suffix(".tmp")
    temp_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_file.replace(SEEN_JOBS_FILE)


def run_linkedin_search(bun_bin: str, query: str, location: str, remote: str = "remote", limit: int = 15) -> list:
    """Run a single search query via the linkedin-search CLI."""
    cmd = [
        bun_bin,
        "run",
        str(LINKEDIN_CLI),
        "search",
        "-q",
        query,
        "-l",
        location,
        "--remote",
        remote,
        "--jobage",
        "7",
        "--limit",
        str(limit),
        "--format",
        "json",
    ]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            cwd=REPO_ROOT,
        )
        data = json.loads(res.stdout)
        results = data.get("results", [])
        formatted = []
        if isinstance(results, list):
            for r in results:
                r["portal"] = "LinkedIn"
                formatted.append(r)
        return formatted
    except subprocess.CalledProcessError as e:
        print(f"[WARN] LinkedIn search failed for '{query}' in '{location}': {e.stderr}", file=sys.stderr)
        return []
    except Exception as e:
        print(f"[WARN] Unexpected error in LinkedIn search '{query}': {e}", file=sys.stderr)
        return []


def fetch_linkedin_description(bun_bin: str, job_id: str) -> str:
    """Fetch description for a LinkedIn job ID via CLI with HTTP guest API fallback."""
    if not job_id or not str(job_id).isdigit():
        return ""
    cmd = [bun_bin, "run", str(LINKEDIN_CLI), "detail", str(job_id), "--format", "json"]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=12,
            cwd=REPO_ROOT,
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            desc = (data.get("description") or "").strip()
            if desc:
                return desc
    except Exception:
        pass

    # Fallback: LinkedIn guest jobPosting endpoint
    detail_url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
    req = urllib.request.Request(
        detail_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept-Language": "es-ES,es;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            page_html = resp.read().decode("utf-8", errors="replace")
            m = re.search(
                r'<div[^>]+class="[^"]*(?:show-more-less-html__markup|description__text)[^"]*"[^>]*>(.*?)</div>',
                page_html,
                re.DOTALL | re.IGNORECASE,
            )
            raw_fragment = m.group(1) if m else page_html
            return clean_html_text(raw_fragment)
    except Exception:
        return ""


def run_getonboard_search(categories: list, keywords: list) -> list:
    """Fetch remote positions from Get on Board API for given categories & keywords."""
    print(f"[INFO] Buscando vacantes en Get on Board ({', '.join(categories)})...")
    results = []
    headers = {"User-Agent": "AIJobSearch/2.0 (+https://github.com/ebolivar1000/ai-job-search-es)"}

    for cat in categories:
        url = (
            f"https://www.getonbrd.com/api/v0/categories/{cat}/jobs?per_page=50"
            f"&expand[]=company&expand[]=location_tenants&expand[]=location_regions&expand[]=location_cities"
        )
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                payload = json.loads(response.read().decode("utf-8", errors="replace"))
                for item in payload.get("data", []):
                    attrs = item.get("attributes", {})
                    # Solo vacantes 100% remotas elegibles desde Argentina
                    if not attrs.get("remote") or not is_gob_eligible_from_argentina(attrs):
                        continue
                    if str(attrs.get("lang", "")).lower().startswith("en"):
                        continue

                    title = attrs.get("title", "")
                    title_lower = title.lower()

                    if any(kw in title_lower for kw in keywords):
                        comp = attrs.get("company", {}).get("data", {}).get("attributes", {}).get("name") or "Empresa Confidencial"
                        link = item.get("links", {}).get("public_url") or f"https://www.getonbrd.com/jobs/{item.get('id')}"
                        zone = attrs.get("remote_zone") or "LATAM / 100% Remoto"
                        pub_ts = attrs.get("published_at")
                        date_str = datetime.date.today().strftime("%Y-%m-%d")
                        if pub_ts:
                            try:
                                date_str = datetime.date.fromtimestamp(pub_ts).strftime("%Y-%m-%d")
                            except Exception:
                                pass

                        raw_parts = [
                            attrs.get("description_headline"),
                            attrs.get("description"),
                            attrs.get("functions_headline"),
                            attrs.get("functions"),
                            attrs.get("desirable_headline"),
                            attrs.get("desirable"),
                            attrs.get("benefits_headline"),
                            attrs.get("benefits"),
                            attrs.get("projects"),
                        ]
                        full_desc = " ".join(str(p) for p in raw_parts if isinstance(p, str) and p.strip())

                        job_dict = {
                            "id": f"gob_{item.get('id')}",
                            "title": title,
                            "company": comp,
                            "location": f"100% Remoto ({zone})",
                            "url": link,
                            "date": date_str,
                            "description": full_desc,
                            "portal": "Get on Board",
                        }
                        results.append(job_dict)
        except Exception as e:
            print(f"[WARN] Error fetching Get on Board category '{cat}': {e}", file=sys.stderr)

    print(f"[INFO] Get on Board: {len(results)} posiciones remotas obtenidas.")
    return results


def generate_html_email(new_jobs: list, today_str: str, profile_key: str) -> str:
    """Build a modern HTML email tailored to the selected profile."""
    p_cfg = PROFILES[profile_key]
    job_cards_html = ""
    excellent_count = sum(1 for j in new_jobs if j.get("fit_score", 0) >= 80)
    high_count = sum(1 for j in new_jobs if 65 <= j.get("fit_score", 0) < 80)

    for j in new_jobs:
        title = j.get("title", "Posición sin título")
        company = j.get("company", "Empresa no especificada")
        loc = j.get("location", "Remoto")
        url = j.get("url", "#")
        date_posted = j.get("date", "Reciente")
        portal = j.get("portal", "LinkedIn")
        score = j.get("fit_score", 50)
        fit_level = j.get("fit_level", "BUENO")
        skills = j.get("matched_skills", [])

        portal_bg = "#0077b5" if portal == "LinkedIn" else "#00b493"

        if fit_level == "EXCELENTE":
            fit_badge = f'<span style="background-color: #fef08a; color: #854d0e; font-size: 11px; font-weight: 700; padding: 4px 10px; border-radius: 9999px; border: 1px solid #fde047; margin-right: 6px;">🌟 Match {score}% · Excelente</span>'
            border_left = "4px solid #eab308"
        elif fit_level == "ALTO":
            fit_badge = f'<span style="background-color: #dbeafe; color: #1e40af; font-size: 11px; font-weight: 700; padding: 4px 10px; border-radius: 9999px; border: 1px solid #bfdbfe; margin-right: 6px;">⭐ Match {score}% · Alto</span>'
            border_left = "4px solid #3b82f6"
        else:
            fit_badge = f'<span style="background-color: #f1f5f9; color: #334155; font-size: 11px; font-weight: 600; padding: 4px 10px; border-radius: 9999px; margin-right: 6px;">🎯 Match {score}%</span>'
            border_left = "4px solid #cbd5e1"

        skills_pills_html = ""
        if skills:
            pills = "".join(
                f'<span style="display: inline-block; background-color: #f8fafc; color: #475569; font-size: 11px; font-weight: 500; padding: 2px 8px; border-radius: 4px; border: 1px solid #e2e8f0; margin-right: 4px; margin-bottom: 4px;">{s}</span>'
                for s in skills[:6]
            )
            skills_pills_html = f'<div style="margin-top: 8px; margin-bottom: 10px;">{pills}</div>'

        btn_bg = p_cfg.get("theme_color_secondary", "#2563eb")

        job_cards_html += f"""
        <div style="background-color: #ffffff; border-radius: 8px; border: 1px solid #e2e8f0; border-left: {border_left}; padding: 18px; margin-bottom: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; flex-wrap: wrap; gap: 6px;">
                <h3 style="margin: 0; color: #1e293b; font-size: 17px; font-weight: 600; flex: 1; min-width: 250px;">{title}</h3>
                <div>
                    {fit_badge}
                    <span style="background-color: {portal_bg}; color: #ffffff; font-size: 11px; font-weight: 700; padding: 3px 8px; border-radius: 9999px; margin-right: 4px;">{portal}</span>
                    <span style="background-color: #e0f2fe; color: #0369a1; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 9999px;">100% Remoto</span>
                </div>
            </div>
            <p style="margin: 0 0 4px 0; color: #475569; font-size: 14px;">
                🏢 <strong>{company}</strong> &nbsp;|&nbsp; 📍 {loc} &nbsp;|&nbsp; 📅 {date_posted}
            </p>
            {skills_pills_html}
            <div style="margin-top: 10px;">
                <a href="{url}" target="_blank" style="display: inline-block; background-color: {btn_bg}; color: #ffffff; text-decoration: none; padding: 8px 14px; border-radius: 6px; font-size: 13px; font-weight: 500;">
                    Ver Vacante en {portal} &rarr;
                </a>
            </div>
        </div>
        """

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{p_cfg['name']} - Everth Bolivar</title>
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; margin: 0; padding: 24px; color: #334155;">
        <div style="max-width: 680px; margin: 0 auto; background-color: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05);">
            <div style="background: {p_cfg['theme_gradient']}; padding: 28px 24px; color: #ffffff;">
                <h1 style="margin: 0 0 6px 0; font-size: 21px; font-weight: 700;">{p_cfg['theme_icon']} {p_cfg['name']}</h1>
                <p style="margin: 0; font-size: 14px; opacity: 0.95;">
                    Búsqueda activa para <strong>Everth Bolivar</strong> &bull; {today_str}
                </p>
                <p style="margin: 4px 0 0 0; font-size: 12px; opacity: 0.85;">
                    {p_cfg['subtitle']}
                </p>
                <div style="margin-top: 14px;">
                    <span style="display: inline-block; background-color: rgba(255,255,255,0.2); padding: 4px 10px; border-radius: 6px; font-size: 12px; margin-right: 6px;">📊 Total nuevas: <strong>{len(new_jobs)}</strong></span>
                    <span style="display: inline-block; background-color: rgba(254,240,138,0.3); color: #fef08a; padding: 4px 10px; border-radius: 6px; font-size: 12px; margin-right: 6px;">🌟 Calce Excelente: <strong>{excellent_count}</strong></span>
                    <span style="display: inline-block; background-color: rgba(219,234,254,0.3); color: #dbeafe; padding: 4px 10px; border-radius: 6px; font-size: 12px;">⭐ Calce Alto: <strong>{high_count}</strong></span>
                </div>
            </div>
            <div style="padding: 24px; background-color: #f1f5f9;">
                <p style="margin: 0 0 18px 0; font-size: 15px; color: #334155;">
                    Se encontraron <strong>{len(new_jobs)} nuevas vacantes</strong> filtradas (100% remoto desde Argentina, en español, sin menciones de inglés) y ordenadas por compatibilidad:
                </p>
                {job_cards_html}
            </div>
            <div style="padding: 16px 24px; background-color: #ffffff; text-align: center; border-top: 1px solid #e2e8f0; font-size: 12px; color: #94a3b8;">
                Generado automáticamente por AI Job Search &bull; Santa Fe, Argentina
            </div>
        </div>
    </body>
    </html>
    """
    return html


def write_github_step_summary(new_jobs: list, today_str: str, profile_key: str):
    """Write an interactive Markdown summary table to $GITHUB_STEP_SUMMARY if available."""
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    p_cfg = PROFILES[profile_key]
    try:
        lines = [
            f"# {p_cfg['theme_icon']} {p_cfg['name']} - {today_str}",
            "",
            f"Se encontraron **{len(new_jobs)} nuevas vacantes remotas** acordes al perfil de **Everth Bolivar** ({p_cfg['subtitle']}).",
            "",
            "| Calce | Posición | Empresa | Portal | Ubicación | Tags Tecnológicos |",
            "|:---:|:---|:---|:---:|:---|:---|",
        ]
        for j in new_jobs:
            score = j.get("fit_score", 50)
            fit_level = j.get("fit_level", "BUENO")
            title = j.get("title", "Posición")
            url = j.get("url", "#")
            company = j.get("company", "Empresa")
            portal = j.get("portal", "LinkedIn")
            loc = j.get("location", "Remoto")
            skills = ", ".join(f"`{s}`" for s in j.get("matched_skills", [])) or "-"

            if fit_level == "EXCELENTE":
                badge = f"🌟 **{score}%**"
            elif fit_level == "ALTO":
                badge = f"⭐ **{score}%**"
            else:
                badge = f"🎯 {score}%"

            lines.append(f"| {badge} | [{title}]({url}) | {company} | **{portal}** | {loc} | {skills} |")

        lines.append("")
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print(f"[INFO] Resumen de {len(new_jobs)} vacantes ({profile_key}) agregado a GITHUB_STEP_SUMMARY.")
    except Exception as e:
        print(f"[WARN] Error al escribir en GITHUB_STEP_SUMMARY: {e}", file=sys.stderr)


def _smtp_login_direct(server: smtplib.SMTP, user: str, password: str) -> None:
    """Authenticate using AUTH PLAIN directly if supported so 535 raises SMTPAuthenticationError cleanly."""
    auth_features = server.esmtp_features.get("auth", "").upper()
    if "PLAIN" in auth_features:
        server.user = user
        server.password = password
        server.auth("PLAIN", server.auth_plain, initial_response_ok=True)
    else:
        server.login(user, password)


def send_email(subject: str, html_content: str, recipient: str) -> bool:
    """Send HTML email via Gmail SMTP using App Password with IPv4, SSL/TLS, and retries."""
    smtp_user = os.environ.get("GMAIL_USER", "ebolivar1000@gmail.com").strip()
    raw_password = os.environ.get("GMAIL_APP_PASSWORD", "")
    smtp_password = "".join(raw_password.split())

    if not smtp_password:
        print("[WARN] GMAIL_APP_PASSWORD no está configurado en las variables de entorno ni en GitHub Secrets.", file=sys.stderr)
        print(f"[INFO] Resumen preparado: '{subject}' para {recipient} (envío omitido por falta de contraseña).")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"AI Job Search <{smtp_user}>"
    msg["To"] = recipient

    part = MIMEText(html_content, "html", "utf-8")
    msg.attach(part)

    # Force IPv4 resolution
    original_getaddrinfo = socket.getaddrinfo

    def ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        return original_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)

    ssl_context = ssl.create_default_context()
    configs = [
        {"port": 465, "ssl": True, "name": "Puerto 465 (SSL)"},
        {"port": 587, "ssl": False, "name": "Puerto 587 (STARTTLS)"},
    ]
    max_attempts_per_config = 3

    try:
        socket.getaddrinfo = ipv4_getaddrinfo
        for cfg in configs:
            for attempt in range(1, max_attempts_per_config + 1):
                try:
                    print(f"[INFO] Intentando enviar correo '{subject}' vía {cfg['name']} (intento {attempt}/{max_attempts_per_config})...")
                    if cfg["ssl"]:
                        with smtplib.SMTP_SSL("smtp.gmail.com", cfg["port"], context=ssl_context, timeout=30) as server:
                            server.ehlo()
                            _smtp_login_direct(server, smtp_user, smtp_password)
                            server.sendmail(smtp_user, recipient, msg.as_string())
                    else:
                        with smtplib.SMTP("smtp.gmail.com", cfg["port"], timeout=30) as server:
                            server.ehlo()
                            server.starttls(context=ssl_context)
                            server.ehlo()
                            _smtp_login_direct(server, smtp_user, smtp_password)
                            server.sendmail(smtp_user, recipient, msg.as_string())

                    print(f"[OK] Correo enviado exitosamente a {recipient}: '{subject}'")
                    return True
                except smtplib.SMTPAuthenticationError as auth_err:
                    print(f"[ERROR] Error de autenticación SMTP de Gmail (535 BadCredentials): GMAIL_APP_PASSWORD inválido o revocado, actualizar en GitHub Secrets. Detalle: {auth_err}", file=sys.stderr)
                    return False
                except Exception as e:
                    print(f"[WARN] Falló intento {attempt} con {cfg['name']}: {type(e).__name__} - {e}", file=sys.stderr)
                    if attempt < max_attempts_per_config:
                        time.sleep(2 * attempt)
    finally:
        socket.getaddrinfo = original_getaddrinfo

    print(f"[ERROR] No se pudo enviar el correo a {recipient} tras agotar todos los protocolos y reintentos.", file=sys.stderr)
    return False


def create_github_issue_digest(new_jobs: list, today_str: str, recipient: str, profile_key: str) -> bool:
    """Fallback notification: create a GitHub Issue mentioning @ebolivar1000 in the body.

    GitHub automatically dispatches a single mention email containing the full issue body
    directly to the owner's email (ebolivar1000@gmail.com) without assignment/close spam.
    """
    gh_token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY", "ebolivar1000/ai-job-search-es")
    p_cfg = PROFILES[profile_key]

    if not gh_token:
        print("[WARN] No hay GH_TOKEN disponible para enviar notificación mediante GitHub Issue.", file=sys.stderr)
        return False

    title = p_cfg["issue_title"].format(date=today_str, count=len(new_jobs))
    print(f"[INFO] Enviando notificación de vacantes mediante GitHub Issue a {repo}: '{title}'...")

    lines = [
        f"## {p_cfg['theme_icon']} {p_cfg['name']} - {today_str}",
        "",
        f"Hola @ebolivar1000, se encontraron **{len(new_jobs)} nuevas vacantes** filtradas (100% remoto desde Argentina, en español, sin menciones de inglés) y ordenadas por compatibilidad con el perfil de **Everth Bolivar** ({p_cfg['subtitle']}).",
        "",
        "| Calce | Posición | Empresa | Portal | Ubicación | Tecnologías |",
        "|:---:|:---|:---|:---:|:---|:---|",
    ]
    for j in new_jobs[:60]:
        score = j.get("fit_score", 50)
        fit_level = j.get("fit_level", "BUENO")
        j_title = j.get("title", "Posición")
        url = j.get("url", "#")
        company = j.get("company", "Empresa")
        portal = j.get("portal", "LinkedIn")
        loc = j.get("location", "Remoto")
        skills = ", ".join(f"`{s}`" for s in j.get("matched_skills", [])) or "-"

        if fit_level == "EXCELENTE":
            badge = f"🌟 **{score}%**"
        elif fit_level == "ALTO":
            badge = f"⭐ **{score}%**"
        else:
            badge = f"🎯 {score}%"

        lines.append(f"| {badge} | [{j_title}]({url}) | {company} | **{portal}** | {loc} | {skills} |")

    lines.append("")
    lines.append("---")
    lines.append(f"💡 *Notificación generada automáticamente por [AI Job Search](https://github.com/{repo}) para el perfil {p_cfg['name']}.*")
    body = "\n".join(lines)
    if len(body) > 60000:
        body = body[:59900] + "\n\n*(Lista recortada por límite de longitud)*"

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {gh_token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "AIJobSearch-Digest",
    }

    issue_label = p_cfg["issue_label"]

    # Crear nuevo issue mencionando a @ebolivar1000 en el cuerpo (sin asignar ni cerrar previos)
    payload = json.dumps({
        "title": title,
        "body": body,
        "labels": [issue_label]
    }).encode("utf-8")

    req_create = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues",
        data=payload,
        headers=headers,
        method="POST"
    )
    try:
        with urllib.request.urlopen(req_create, timeout=15) as resp:
            created = json.loads(resp.read().decode("utf-8"))
            iss_url = created.get("html_url")
            print(f"[OK] Notificación publicada en GitHub Issue: {iss_url}")
            print(f"[OK] GitHub enviará la notificación por correo directamente a {recipient}!")
            return True
    except Exception as e:
        print(f"[ERROR] Error al crear GitHub Issue ({profile_key}): {e}", file=sys.stderr)
        return False


def execute_profile_search(profile_key: str, bun_bin: str, seen_dict: dict, dry_run: bool = False, force_save: bool = False) -> tuple[list, dict]:
    """Execute search, filtering, scoring and delivery for a specific profile."""
    p_cfg = PROFILES[profile_key]
    print("\n" + "=" * 70)
    print(f"🚀 INICIANDO BÚSQUEDA PARA: {p_cfg['name']}")
    print("=" * 70)

    all_found = []
    seen_urls_in_batch = set()

    # 1. Búsqueda en Get on Board
    gob_jobs = run_getonboard_search(p_cfg["gob_categories"], p_cfg["gob_keywords"])
    for r in gob_jobs:
        url = r.get("url", "").rstrip("/")
        if url and url not in seen_urls_in_batch:
            seen_urls_in_batch.add(url)
            all_found.append(r)

    # 2. Búsqueda en LinkedIn
    for item in p_cfg["linkedin_queries"]:
        q = item["query"]
        l = item["location"]
        rem = item["remote"]
        print(f"[INFO] [{profile_key.upper()}] LinkedIn: '{q}' en '{l}' (remoto)...")
        results = run_linkedin_search(bun_bin, q, l, rem)
        for r in results:
            if not is_hispanic_or_latam_job(r):
                continue
            url = r.get("url", "").rstrip("/")
            if url and url not in seen_urls_in_batch:
                seen_urls_in_batch.add(url)
                all_found.append(r)

    print(f"[INFO] [{profile_key.upper()}] Total posiciones obtenidas (en región hispanohablante): {len(all_found)}")

    # Deduplicar contra el historial del perfil
    stored_urls = {v.get("url", "").rstrip("/") for v in seen_dict.values() if isinstance(v, dict)}
    stored_pairs = {(v.get("company", "").strip().lower(), v.get("title", "").strip().lower()) for v in seen_dict.values() if isinstance(v, dict)}

    new_jobs = []
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    today_str = datetime.date.today().strftime("%d/%m/%Y")
    discarded_english_count = 0
    discarded_modality_count = 0
    discarded_residency_count = 0

    for j in all_found:
        url = j.get("url", "").rstrip("/")
        comp = j.get("company", "").strip().lower()
        tit = j.get("title", "").strip().lower()

        if url in stored_urls or (comp, tit) in stored_pairs:
            continue

        # 1. Filtro rápido de modalidad en título y datos básicos
        basic_text = f"{j.get('title', '')} {j.get('company', '')} {j.get('location', '')}"
        has_mod_basic, mod_basic_term = has_disqualified_modality(basic_text)
        if has_mod_basic:
            print(f"[FILTRO MODALIDAD - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por modalidad: '{mod_basic_term}'")
            discarded_modality_count += 1
            continue

        # 2. Filtro rápido de idioma en título y datos básicos
        has_eng_basic, eng_basic_term = has_english_requirement_or_content(basic_text)
        if has_eng_basic:
            print(f"[FILTRO IDIOMA - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por idioma: '{eng_basic_term}'")
            discarded_english_count += 1
            continue

        # 2B. Filtro rápido de residencia fuera de Argentina en título y datos básicos
        has_res_basic, res_basic_term = has_foreign_residency_restriction(basic_text)
        if has_res_basic:
            print(f"[FILTRO RESIDENCIA - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por restricción: '{res_basic_term}'")
            discarded_residency_count += 1
            continue

        # 3. Si no tiene descripción (LinkedIn) y parece vacante prometedora, consultar detalle
        description = j.get("description", "")
        if not description and j.get("portal") == "LinkedIn":
            j_id = j.get("id")
            if j_id and str(j_id).isdigit():
                description = fetch_linkedin_description(bun_bin, str(j_id))
                j["description"] = description

        full_text = f"{j.get('title', '')} {j.get('company', '')} {j.get('location', '')} {description}"

        # 4. Filtro profundo de modalidad (híbrido / presencial / días en oficina) en descripción
        if description:
            has_mod_desc, mod_desc_term = has_disqualified_modality(full_text)
            if has_mod_desc:
                print(f"[FILTRO MODALIDAD - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por modalidad en descripción: '{mod_desc_term}'")
                discarded_modality_count += 1
                continue

            # 5. Confirmación estricta de trabajo 100% remoto (solo vacantes remoto o remota)
            if not is_confirmed_remote(full_text):
                print(f"[FILTRO MODALIDAD - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por no confirmar trabajo 100% remoto")
                discarded_modality_count += 1
                continue

            # 6. Filtro profundo de idioma (inglés/redacción en inglés) en descripción
            has_eng_desc, eng_desc_term = has_english_requirement_or_content(full_text)
            if has_eng_desc:
                print(f"[FILTRO IDIOMA - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por idioma en descripción: '{eng_desc_term}'")
                discarded_english_count += 1
                continue

            # 7. Filtro profundo de residencia fuera de Argentina en descripción
            has_res_desc, res_desc_term = has_foreign_residency_restriction(full_text)
            if has_res_desc:
                print(f"[FILTRO RESIDENCIA - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por restricción en descripción: '{res_desc_term}'")
                discarded_residency_count += 1
                continue
        else:
            has_eng_desc, eng_desc_term = has_english_requirement_or_content(full_text)
            if has_eng_desc:
                print(f"[FILTRO IDIOMA - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por idioma: '{eng_desc_term}'")
                discarded_english_count += 1
                continue
            has_res_desc, res_desc_term = has_foreign_residency_restriction(full_text)
            if has_res_desc:
                print(f"[FILTRO RESIDENCIA - {profile_key.upper()}] Descartada '{j.get('title')}' ({j.get('company')}) por restricción: '{res_desc_term}'")
                discarded_residency_count += 1
                continue

        # Puntuar la vacante según el perfil activo
        fit_score, fit_level, matched_skills = score_and_enrich_job(j, profile_key)

        # Filtrar vacantes no afines (< 35% fit)
        if fit_score < 35:
            continue

        j["fit_score"] = fit_score
        j["fit_level"] = fit_level
        j["matched_skills"] = matched_skills

        job_id = j.get("id") or str(len(seen_dict) + 1)
        j_record = {
            "title": j.get("title"),
            "company": j.get("company"),
            "location": j.get("location"),
            "url": j.get("url"),
            "date": j.get("date"),
            "first_seen": now_iso,
            "status": "new",
            "fit": fit_level.lower(),
            "fit_score": fit_score,
            "matched_skills": matched_skills,
            "portal": j.get("portal", "LinkedIn"),
            "profile": profile_key,
        }
        seen_dict[job_id] = j_record
        stored_urls.add(url)
        stored_pairs.add((comp, tit))
        new_jobs.append(j)

    # Ordenar por afinidad
    new_jobs.sort(key=lambda x: x.get("fit_score", 0), reverse=True)

    print(f"[INFO] [{profile_key.upper()}] Vacantes descartadas por modalidad híbrida/presencial: {discarded_modality_count}")
    print(f"[INFO] [{profile_key.upper()}] Vacantes descartadas por idioma (inglés / no español): {discarded_english_count}")
    print(f"[INFO] [{profile_key.upper()}] Vacantes descartadas por residencia fuera de Argentina: {discarded_residency_count}")
    print(f"[INFO] [{profile_key.upper()}] Nuevas vacantes 100% remotas desde Argentina encontradas: {len(new_jobs)}")

    if new_jobs:
        # 1. Guardar archivo HTML local
        digest_html_file = REPO_ROOT / "job_scraper" / p_cfg["html_file"]
        digest_html_file.parent.mkdir(parents=True, exist_ok=True)
        html_body = generate_html_email(new_jobs, today_str, profile_key)
        digest_html_file.write_text(html_body, encoding="utf-8")
        print(f"[INFO] [{profile_key.upper()}] Reporte HTML guardado en {digest_html_file}")

        # 2. Agregar a GITHUB_STEP_SUMMARY
        write_github_step_summary(new_jobs, today_str, profile_key)

        # 3. Título del email según el requerimiento del usuario
        email_subject = p_cfg["email_subject"].format(date=today_str)
        recipient = os.environ.get("GMAIL_USER", "ebolivar1000@gmail.com")

        if dry_run:
            print(f"[DRY-RUN] Simulación [{profile_key.upper()}]: se enviarían {len(new_jobs)} vacantes a {recipient} con asunto '{email_subject}'.")
            return new_jobs, seen_dict

        # Intentar envío directo vía Gmail SMTP
        email_sent = send_email(email_subject, html_body, recipient)

        # Si SMTP falla, canal de respaldo garantizado vía GitHub Issue
        if not email_sent:
            print(f"[INFO] [{profile_key.upper()}] SMTP no disponible. Activando canal de respaldo garantizado mediante GitHub Issue...")
            issue_sent = create_github_issue_digest(new_jobs, today_str, recipient, profile_key)
            if issue_sent:
                email_sent = True
                print(f"[OK] [{profile_key.upper()}] Notificación garantizada entregada mediante GitHub Issue.")

        if not email_sent and not force_save:
            print(f"[WARN] [{profile_key.upper()}] No se pudo entregar por SMTP ni Issue. Se preserva historial para reintento.", file=sys.stderr)
    else:
        print(f"[INFO] [{profile_key.upper()}] No se encontraron nuevas vacantes acordes hoy.")

    return new_jobs, seen_dict


def main():
    parser = argparse.ArgumentParser(description="Daily Job Digest & Notification for Everth Bolivar (Dual Profile)")
    parser.add_argument("--profile", choices=["sde", "agentic", "all"], default="all", help="Perfil a buscar: 'sde', 'agentic', o 'all' (ambos)")
    parser.add_argument("--force-save", action="store_true", help="Guardar vacantes en seen_jobs.json incluso si no se envía el correo")
    parser.add_argument("--dry-run", action="store_true", help="Ejecutar búsqueda y reporte sin enviar correo ni alterar historial")
    args = parser.parse_args()

    bun_bin = find_bun()
    print(f"[INFO] Using Bun binary: {bun_bin}")

    seen_data = load_seen_jobs()
    seen_sde = seen_data.get("seen_sde", {})
    seen_agentic = seen_data.get("seen_agentic", {})

    profiles_to_run = ["sde", "agentic"] if args.profile == "all" else [args.profile]

    results_summary = {}

    for p in profiles_to_run:
        target_dict = seen_sde if p == "sde" else seen_agentic
        found_jobs, updated_dict = execute_profile_search(
            p,
            bun_bin,
            target_dict,
            dry_run=args.dry_run,
            force_save=args.force_save,
        )
        if p == "sde":
            seen_sde = updated_dict
        else:
            seen_agentic = updated_dict
        results_summary[p] = len(found_jobs)

    if not args.dry_run:
        seen_data["seen_sde"] = seen_sde
        seen_data["seen_agentic"] = seen_agentic
        # Combinar para compatibilidad hacia atrás
        combined_seen = dict(seen_data.get("seen", {}))
        combined_seen.update(seen_sde)
        combined_seen.update(seen_agentic)
        seen_data["seen"] = combined_seen
        save_seen_jobs(seen_data)
        print("[INFO] Historial dual guardado exitosamente en seen_jobs.json")

    print("\n" + "=" * 70)
    print("RESUMEN DE EJECUCIÓN DUAL:")
    for p, count in results_summary.items():
        p_name = PROFILES[p]["name"]
        print(f"  - {p.upper()} ({p_name}): {count} vacantes")
    print("=" * 70)


if __name__ == "__main__":
    main()
