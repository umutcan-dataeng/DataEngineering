SELECT
    c.customer_state,
    AVG(DATEDIFF(o.order_delivered_customer_date, o.order_purchase_timestamp)) AS avg_delivery_days,
    COUNT(*) AS total_orders
FROM {{ ref('stg_orders') }} o   /*Alias işlemi*/
JOIN {{ ref('stg_customers') }} c ON o.customer_id = c.customer_id
GROUP BY c.customer_state
ORDER BY avg_delivery_days DESC