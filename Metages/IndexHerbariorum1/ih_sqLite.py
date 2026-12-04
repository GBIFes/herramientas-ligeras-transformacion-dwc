CREATE TABLE IF NOT EXISTS institutions
(
    irn INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    organization TEXT,
    herbarium_name TEXT,
    institution_type TEXT,

    country TEXT,
    state TEXT,
    city TEXT,

    specimen_total INTEGER,

    current_status TEXT,

    json_data TEXT
)
