WITH ranked AS (
    SELECT
        domain,
        source,
        title,
        link,
        published_ts AS published_at,
        summary_clean AS summary,
        ROW_NUMBER() OVER (PARTITION BY link ORDER BY published_ts DESC) AS rn
    FROM {{ source('articles_raw', 'raw_articles') }}
    WHERE published_ts IS NOT NULL
)

SELECT
    domain,
    source,
    title,
    link,
    published_at,
    summary
FROM ranked
WHERE rn = 1 