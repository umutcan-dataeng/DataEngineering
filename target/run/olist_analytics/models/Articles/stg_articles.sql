
  
  
  
  create or replace view `workspace`.`dbt_uokumus`.`stg_articles`
  
  as (
    SELECT
    domain,
    source,
    title,
    link,
    published_ts AS published_at,
    summary_clean AS summary
FROM `workspace`.`default`.`raw_articles`
WHERE published_ts IS NOT NULL
  )
