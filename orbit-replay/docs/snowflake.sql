CREATE TABLE IF NOT EXISTS ORBIT_EXPORT_HISTORY (
    run_id       VARCHAR NOT NULL,
    tile_id      VARCHAR NOT NULL,
    outcome      VARCHAR NOT NULL,
    failure_code VARCHAR,
    PRIMARY KEY (run_id, tile_id)
);

-- In a Snowflake CLI session, upload the generated CSV and load it once per environment.
CREATE STAGE IF NOT EXISTS ORBIT_FIXTURES;
-- PUT file:///tmp/orbit-history.csv @ORBIT_FIXTURES AUTO_COMPRESS=TRUE;
COPY INTO ORBIT_EXPORT_HISTORY
FROM @ORBIT_FIXTURES
FILE_FORMAT = (TYPE = CSV EMPTY_FIELD_AS_NULL = TRUE)
FILES = ('orbit-history.csv.gz')
ON_ERROR = ABORT_STATEMENT;
