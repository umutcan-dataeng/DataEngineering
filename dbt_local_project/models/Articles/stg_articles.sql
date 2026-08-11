WITH ranked AS (
    SELECT
        domain,
        source,
        title,
        link,
        published_ts AS published_at,
        summary_clean AS summary,
        full_text,
        source_type,
        doc_type,
        extra,
        -- content_hash: makalenin içerik kimliği. full_text varsa onu, yoksa
        -- summary_clean'i hash'liyoruz (bazı kaynaklarda full_text NULL olabiliyor,
        -- bkz. "full_text IS NOT NULL" sorgusu notebook'ta zaten bu durumu doğruluyor).
        -- Amaç: aynı makale tekrar çekilirse (RSS'in doğası gereği olur) içerik
        -- değişmediyse aynı hash çıksın -> Faz B4'te gereksiz re-embed önlenir.
        sha2(COALESCE(full_text, summary_clean, ''), 256) AS content_hash,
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
    summary,
    source_type,
    doc_type,
    extra,
    content_hash
FROM ranked
WHERE rn = 1