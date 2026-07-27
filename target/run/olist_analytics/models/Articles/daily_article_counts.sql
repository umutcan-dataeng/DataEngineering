
  
  
  
  create or replace view `workspace`.`dbt_uokumus`.`daily_article_counts`
  
  as (
    SELECT
    domain,
    source,
    DATE(published_at) AS publish_date,
    COUNT(*) AS article_count
FROM `workspace`.`dbt_uokumus`.`stg_articles`
GROUP BY domain, source, DATE(published_at)
ORDER BY publish_date DESC
  )
