-- Barcode lookup is scoped to the current order by the application.
ALTER TABLE units DROP CONSTRAINT IF EXISTS units_barcode_key;
ALTER TABLE units DROP CONSTRAINT IF EXISTS units_batch_barcode_key;
