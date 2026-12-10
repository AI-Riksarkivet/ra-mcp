"""Endpoints and constants for archival object lookups."""

# Linked-data (JSON-LD) description of an archival object / agent.
ARCHIVE_DATA_BASE_URL = "https://data.riksarkivet.se/archive"
AGENT_DATA_BASE_URL = "https://data.riksarkivet.se/agent"

# Search API, used to resolve a reference code to an object id.
SEARCH_API_URL = "https://data.riksarkivet.se/api/records"

# Human-facing pages.
SOK_ARKIV_URL = "https://sok.riksarkivet.se/arkiv"
BILDVISNING_URL = "https://sok.riksarkivet.se/bildvisning"
OAI_PMH_URL = "https://oai-pmh.riksarkivet.se/OAI/"

REQUEST_TIMEOUT = 30

# Reference-code lookup. The Search API has no reference-code filter, so the code is sent
# as free text with one query per level (facet), run concurrently; the first exact match
# wins. Facets keep the result lists short: without them a short code such as
# SE/RA/420422/01 matches millions of records (every "SE", "RA") and takes 10-30 s.
REFERENCE_CODE_FACETS = (
    "ObjectType:RecordSet;Type:Fonds",
    "ObjectType:RecordSet;Type:Series",
    "ObjectType:Record",
)
REFERENCE_CODE_LOOKUP_LIMIT = 100
# Wall-clock budget for the whole lookup, retries included.
REFERENCE_CODE_LOOKUP_TIMEOUT = 15

# Children are listed one page at a time: a series can have thousands of volumes,
# and each child title needs its own JSON-LD request.
DEFAULT_CHILDREN_LIMIT = 20
MAX_CHILDREN_LIMIT = 50

# Contents are sorted by reference code when the object has at most this many parts
# (sorting needs every child's description; the API lists parts in no useful order).
SORT_CHILDREN_MAX = 100
CHILD_FETCH_CONCURRENCY = 16

# Thumbnails shown for a digitised object.
DEFAULT_THUMBNAILS = 8

# Safety bound for walking the isPartOf chain.
MAX_ANCESTOR_DEPTH = 12

# In-process cache of parsed objects (large series take seconds to fetch).
CACHE_TTL_SECONDS = 3600
CACHE_MAX_ENTRIES = 2048

# Swedish labels for the ArchiveUnitType concepts used by Riksarkivet.
LEVEL_LABELS_SV: dict[str, str] = {
    "Fonds": "Arkiv",
    "Collection": "Samling",
    "Series": "Serie",
    "SubSeries": "Underserie",
    "Volume": "Volym",
    "Dossier": "Akt",
    "Photography": "Fotografi",
    "MapDrawing": "Karta/ritning",
    "MotionPicture": "Film",
    "SoundRecording": "Ljudupptagning",
    "DigitalImage": "Digital bild",
    "DigitalFile": "Digital fil",
    "DigitalMedium": "Digitalt medium",
    "DigitalImageCopy": "Digital bildkopia",
    "Microfilm": "Mikrofilm",
    "MicrofilmCopy": "Mikrofilmskopia",
    "SearchUtility": "Sökmedel",
    "Component": "Komponent",
}
