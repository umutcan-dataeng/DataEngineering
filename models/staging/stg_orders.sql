SELECT
    order_id,
    customer_id,
    order_status,
    order_purchase_timestamp,
    order_delivered_customer_date
FROM {{ source('olist_raw', 'olist_orders') }}
WHERE order_delivered_customer_date IS NOT NULL