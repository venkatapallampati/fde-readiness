# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # build_doc_chunks
# MAGIC
# MAGIC Builds `fde_lab.docs.doc_chunks` (one row per heading section of each project doc, written with MERGE on `chunk_id`) for vector search. The table has Change Data Feed on for the Delta Sync index.
# MAGIC
# MAGIC - Spec version: no STTM covers this table; the design is the M4 task request (v1). Update this line if an STTM is added.
# MAGIC - Source: every `.md` file in `/Volumes/fde_lab/docs/raw/`
# MAGIC - Split: STTMs (front matter has a `table` key) split on `# ` headings; other docs (`gold_model`, `data_profile`) on `# ` and `## `. `#` lines inside code fences are ignored. Front matter is stripped; its `version` is logged only.
# MAGIC - Size limit: a section over 1,500 characters is cut at line breaks (never mid-row) into pieces of at most 1,500 characters, ids `fact_orders::02::1`, `::2`, ... Every piece starts with the `<source_doc> — <section>` line; inside a markdown table it also repeats the table's header and `---` rows. A section that fits keeps the id `fact_orders::03`.
# MAGIC - Placeholder sections: a section whose whole body is "None" (the empty "Open Questions") is dropped; its number is still counted, so no other id changes (M3 follow-up from 4.5).
# MAGIC - Columns: `chunk_id` (primary key, e.g. `fact_orders::03`), `source_doc`, `section`, `doc_category` (`sttm`, `model` or `profile`; added for 4.3 filtered search), `content`. Values are listed in this order everywhere: Spark matches row values to the schema by position.
# MAGIC - `content` starts with `<source_doc> — <section>` so a chunk such as "Mapping" still names its table.
# MAGIC
# MAGIC All data quality checks run **before** the write, so a failed load leaves the existing table unchanged.

# COMMAND ----------

import logging
import posixpath
import re
from contextlib import contextmanager

from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("build_doc_chunks")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("source_volume", "/Volumes/fde_lab/docs/raw", "Volume folder with the .md docs")

SOURCE_VOLUME = dbutils.widgets.get("source_volume").strip().rstrip("/")
TARGET_TABLE = "fde_lab.docs.doc_chunks"
WHITESPACE_AT_EDGES = r"^\s+|\s+$"
STTM_HEADING_LEVELS = 1  # STTMs: "# Purpose", "# Mapping", ...
MAX_CHUNK_CHARS = 1500
DOC_CATEGORIES = {"gold_model": "model", "data_profile": "profile"}  # every STTM is "sttm"
EXPECTED_CHUNKS_PER_CATEGORY = {"sttm": 50, "model": 14, "profile": 13}  # after dropping 8 "None" sections
TABLE_SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")
PLACEHOLDER_SECTION = re.compile(r"^(?:[-*]\s*)?none\.?$", re.IGNORECASE)  # a section whose whole body is "None"
PLACEHOLDER_CONTENT = r"(?is)^[^\n]*\n\s*(?:[-*]\s*)?none\.?\s*$"  # the same, on a chunk's content after its prefix line
OTHER_HEADING_LEVELS = 2  # gold_model, data_profile: "## ..." (plus "# ..." so no section is swallowed)

SCHEMA = StructType(
    [
        StructField("chunk_id", StringType(), nullable=False),
        StructField("source_doc", StringType(), nullable=False),
        StructField("section", StringType(), nullable=False),
        StructField("doc_category", StringType(), nullable=False),
        StructField("content", StringType(), nullable=False),
    ]
)

# COMMAND ----------


@contextmanager
def step(name: str):
    """Attach the table name and transformation step to any failure."""
    logger.info("%s: starting step '%s'", TARGET_TABLE, name)
    try:
        yield
    except Exception as error:
        raise RuntimeError(f"{TARGET_TABLE}: step '{name}' failed: {error}") from error


def split_front_matter(text: str):
    """Return (front matter dict of top-level scalar keys, body). No front matter -> ({}, text)."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            meta = {}
            for line in lines[1:end]:
                match = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*?)[ \t]*$", line)
                if match:
                    meta[match.group(1)] = match.group(2)
            return meta, "\n".join(lines[end + 1:])
    return {}, text  # opening --- never closed: treat as plain text


def split_sections(body: str, max_level: int):
    """Split on headings of level 1..max_level, skipping heading-like lines inside code fences.

    Returns a list of (section, text). Text before the first heading becomes 'Preamble'.
    """
    heading = re.compile(rf"^#{{1,{max_level}}}[ \t]+(.*\S)[ \t]*$")
    sections = []
    title, lines, in_fence = "Preamble", [], False
    for line in body.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
        match = None if in_fence else heading.match(line)
        if match:
            sections.append((title, "\n".join(lines)))
            title, lines = match.group(1).strip(), []
        else:
            lines.append(line)
    sections.append((title, "\n".join(lines)))
    return sections


def cut_section(prefix: str, text: str):
    """Return the contents for one section: one chunk if it fits, else pieces of <= MAX_CHUNK_CHARS.

    Cuts only at line breaks. Each piece starts with `prefix`; a piece that begins inside a markdown
    table also repeats the table's header and separator rows.
    """
    whole = f"{prefix}\n{text}".strip()
    if len(whole) <= MAX_CHUNK_CHARS:
        return [whole]

    lines = text.split("\n")
    pieces, current, body_lines = [], [prefix], 0
    table_header = None  # (header row, separator row) while inside a table
    for index, line in enumerate(lines):
        is_row = is_header = False
        if line.startswith("|"):
            next_line = lines[index + 1] if index + 1 < len(lines) else ""
            if table_header is None and TABLE_SEPARATOR.match(next_line.strip()):
                table_header = (line, next_line)  # this line is the header row
                is_header = True
            elif table_header is not None and line != table_header[1]:
                is_row = True
        else:
            table_header = None

        if body_lines == 0 and not line.strip():
            continue  # no blank lines at the start of a piece
        # A header row must fit together with its separator row, so the two never land in different pieces.
        needed = [line, table_header[1]] if is_header else [line]
        if body_lines > 0 and len("\n".join(current + needed).rstrip()) > MAX_CHUNK_CHARS:
            pieces.append("\n".join(current).strip())
            current, body_lines = [prefix], 0
            if is_row:
                current.extend(table_header)
        current.append(line)
        body_lines += 1
    pieces.append("\n".join(current).strip())
    return pieces


def build_chunks(source_doc: str, text: str):
    """Return (version, chunk rows, sections cut) for one doc. Sections with no body are dropped."""
    meta, body = split_front_matter(text.replace("\r\n", "\n").replace("\r", "\n"))
    is_sttm = "table" in meta
    max_level = STTM_HEADING_LEVELS if is_sttm else OTHER_HEADING_LEVELS
    doc_category = "sttm" if is_sttm else DOC_CATEGORIES.get(source_doc)
    if doc_category is None:
        raise ValueError(f"{source_doc}: no doc_category rule for this document")
    rows, sections_cut, section_number = [], 0, 0
    for section, section_text in split_sections(body, max_level):
        section_text = section_text.strip()
        if not section_text:
            continue
        section_number += 1  # counted before the placeholder skip, so later chunk ids never shift
        if PLACEHOLDER_SECTION.match(section_text):
            continue  # "None." alone: only the title is left to match, and it ranked above real answers (4.5)
        base_id = f"{source_doc}::{section_number:02d}"
        contents = cut_section(f"{source_doc} — {section}", section_text)
        if len(contents) == 1:
            rows.append((base_id, source_doc, section, doc_category, contents[0]))
        else:
            sections_cut += 1
            rows.extend(
                (f"{base_id}::{piece}", source_doc, section, doc_category, content)
                for piece, content in enumerate(contents, start=1)
            )
    return meta.get("version"), rows, sections_cut


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read source

# COMMAND ----------

with step("read source"):
    raw_docs = (
        spark.read.format("text")
        .option("wholetext", True)
        .option("pathGlobFilter", "*.md")
        .load(SOURCE_VOLUME)
        .select(F.col("_metadata.file_path").alias("file_path"), F.col("value").alias("text"))
        .orderBy("file_path")
        .collect()
    )
    if not raw_docs:
        raise ValueError(f"no .md files found in {SOURCE_VOLUME}")
    logger.info("%s: read source files in=%d out=%d", TARGET_TABLE, len(raw_docs), len(raw_docs))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Split into chunks

# COMMAND ----------

with step("split into chunks"):
    chunk_rows, sections_cut = [], 0
    for doc in raw_docs:
        source_doc = posixpath.splitext(posixpath.basename(doc["file_path"]))[0]
        if source_doc.startswith("_"):
            logger.info("%s: skipping %s (templates and other _ files are not indexed)", TARGET_TABLE, source_doc)
            continue
        version, rows, doc_sections_cut = build_chunks(source_doc, doc["text"])
        if not rows:
            raise ValueError(f"{source_doc}: no sections found")
        logger.info("%s: %s version=%s rows in=1 out=%d", TARGET_TABLE, source_doc, version, len(rows))
        chunk_rows.extend(rows)
        sections_cut += doc_sections_cut

    doc_chunks = spark.createDataFrame(chunk_rows, SCHEMA)
    chunk_count = len(chunk_rows)
    pieces_created = sum(1 for row in chunk_rows if row[0].count("::") == 2)
    logger.info("%s: split rows in=%d out=%d", TARGET_TABLE, len(raw_docs), chunk_count)
    logger.info("%s: sections cut=%d, pieces created=%d", TARGET_TABLE, sections_cut, pieces_created)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks

# COMMAND ----------

with step("data quality checks"):
    string_columns = [name for name, data_type in doc_chunks.dtypes if data_type == "string"]

    def count_if(condition):
        return F.count(F.when(condition, 1))

    actual = (
        doc_chunks.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct("chunk_id").alias("distinct_chunk_ids"),
            *[count_if(F.col(c).isNull()).alias(f"null_{c}") for c in string_columns],
            count_if(F.trim(F.col("content")) == "").alias("empty_content"),
            *[
                count_if(
                    (F.col(c) != F.trim(F.col(c)))
                    | (F.col(c) != F.regexp_replace(F.col(c), WHITESPACE_AT_EDGES, ""))
                ).alias(f"untrimmed_{c}")
                for c in string_columns
            ],
            count_if(F.length("content") > MAX_CHUNK_CHARS).alias("chunks_over_limit"),
            count_if(~F.col("doc_category").isin(*EXPECTED_CHUNKS_PER_CATEGORY)).alias("unknown_doc_category"),
            count_if(~F.col("content").startswith(F.concat(F.col("source_doc"), F.lit(" — ")))).alias(
                "content_without_prefix"
            ),
            count_if(F.col("content").rlike(PLACEHOLDER_CONTENT)).alias("placeholder_chunks"),
            *[
                count_if(F.col("doc_category") == category).alias(f"chunks_{category}")
                for category in EXPECTED_CHUNKS_PER_CATEGORY
            ],
            F.max(F.length("content")).alias("longest_chunk_length"),
        )
        .first()
        .asDict()
    )

    logger.info("%s: DQ checks rows in=%d out=%d", TARGET_TABLE, chunk_count, actual["row_count"])
    logger.info("%s: row count=%d", TARGET_TABLE, actual["row_count"])
    logger.info(
        "%s: longest chunk length=%d characters (limit %d)",
        TARGET_TABLE,
        actual["longest_chunk_length"],
        MAX_CHUNK_CHARS,
    )

    expected = {
        "row_count": chunk_count,
        "distinct_chunk_ids": chunk_count,  # chunk_id is unique
        **{f"null_{c}": 0 for c in string_columns},  # chunk_id and the rest are not null
        "empty_content": 0,
        "chunks_over_limit": 0,  # longest chunk <= MAX_CHUNK_CHARS
        "unknown_doc_category": 0,  # doc_category is sttm, model or profile
        "content_without_prefix": 0,  # content starts with "<source_doc> — "; catches columns swapped by position
        "placeholder_chunks": 0,  # no chunk whose body is only "None"
        **{f"chunks_{category}": count for category, count in EXPECTED_CHUNKS_PER_CATEGORY.items()},
        **{f"untrimmed_{c}": 0 for c in string_columns},  # content = trim(content), and so on
    }

    failures = []
    for check, expected_value in expected.items():
        logger.info("%s: check %s expected=%d actual=%d", TARGET_TABLE, check, expected_value, actual[check])
        if actual[check] != expected_value:
            failures.append(f"{check} expected {expected_value}, got {actual[check]}")

    if failures:
        raise ValueError("; ".join(failures))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Write

# COMMAND ----------

with step("write target table"):
    # Create once with the primary key and Change Data Feed (needed by the Delta Sync index).
    # Later runs MERGE, so only new, changed or removed chunks produce change records and get re-embedded.
    spark.sql(
        f"""
        CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (
            chunk_id STRING NOT NULL,
            source_doc STRING NOT NULL,
            section STRING NOT NULL,
            doc_category STRING NOT NULL,
            content STRING NOT NULL,
            CONSTRAINT doc_chunks_pk PRIMARY KEY (chunk_id)
        ) TBLPROPERTIES (delta.enableChangeDataFeed = true)
        """
    )
    # Covers a table created before CDF was added to the CREATE statement.
    spark.sql(f"ALTER TABLE {TARGET_TABLE} SET TBLPROPERTIES (delta.enableChangeDataFeed = true)")

    doc_chunks.createOrReplaceTempView("new_chunks")
    spark.sql(
        f"""
        MERGE INTO {TARGET_TABLE} t USING new_chunks s ON t.chunk_id = s.chunk_id
        WHEN MATCHED AND (
            t.content <> s.content OR t.section <> s.section OR NOT (t.doc_category <=> s.doc_category)
        ) THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
        WHEN NOT MATCHED BY SOURCE THEN DELETE
        """
    )
    merge_metrics = spark.sql(f"DESCRIBE HISTORY {TARGET_TABLE} LIMIT 1").first()["operationMetrics"]
    logger.info(
        "%s: merge inserted=%s updated=%s deleted=%s (a rerun with unchanged docs should be 0/0/0)",
        TARGET_TABLE,
        merge_metrics.get("numTargetRowsInserted"),
        merge_metrics.get("numTargetRowsUpdated"),
        merge_metrics.get("numTargetRowsDeleted"),
    )

    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != actual["row_count"]:
        raise ValueError(f"written row count expected {actual['row_count']}, got {written_count}")
