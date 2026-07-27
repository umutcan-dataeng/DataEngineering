SELECT
    domain,
    source,
    title,
    link,
    published_ts AS published_at,
    summary_clean AS summary
FROM {{ source('articles_raw', 'raw_articles') }}
WHERE published_ts IS NOT NULL