{{ config(materialized='table') }}

SELECT
    domain,
    source,
    DATE(published_at) AS publish_date,
    COUNT(*) AS article_count
FROM {{ ref('stg_articles') }}
GROUP BY domain, source, DATE(published_at)
ORDER BY publish_date DESC