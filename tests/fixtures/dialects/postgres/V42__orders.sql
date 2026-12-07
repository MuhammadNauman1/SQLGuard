-- PostgreSQL migration (Flyway style)
ALTER TABLE orders ADD COLUMN channel text;
ALTER TABLE orders ADD COLUMN region text NOT NULL DEFAULT 'eu'; -- expect: MEDIUM not-null-addition
ALTER TABLE orders ALTER COLUMN total TYPE numeric(14,4) USING total::numeric(14,4); -- expect: MEDIUM type-alteration
ALTER TABLE orders ALTER COLUMN customer_id SET NOT NULL; -- expect: MEDIUM not-null-enforcement
ALTER TABLE orders RENAME COLUMN ref TO external_ref; -- expect: MEDIUM rename
CREATE INDEX idx_orders_channel ON orders (channel); -- expect: MEDIUM blocking-index-build
CREATE INDEX CONCURRENTLY idx_orders_region ON orders (region);
ALTER TABLE orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers (id) NOT VALID;
ALTER TABLE orders VALIDATE CONSTRAINT fk_orders_customer;
DROP TABLE IF EXISTS orders_legacy; -- expect: HIGH destructive-ddl
INSERT INTO orders_archive SELECT * FROM orders WHERE created_at < now() - interval '2 years'; -- expect: MEDIUM select-star
DELETE FROM orders USING orders_archive a WHERE orders.id = a.id;
UPDATE orders SET channel = 'web' WHERE channel IS NULL;
INSERT INTO settings (key, value) VALUES ('orders.v42', 'done') ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;

CREATE OR REPLACE FUNCTION purge_tenant(p_table text, p_tenant text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE 'DELETE FROM ' || p_table || ' WHERE tenant = ''' || p_tenant || ''''; -- expect: HIGH dynamic-sql-concatenation
    EXECUTE format('DELETE FROM %I WHERE tenant = %L', p_table, p_tenant);
    EXECUTE format('UPDATE audit SET note = %s', p_tenant); -- expect: MEDIUM dynamic-sql-concatenation
END
$$;
