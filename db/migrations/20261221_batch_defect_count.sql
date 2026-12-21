-- Count each saved out-of-spec submission on its order.
ALTER TABLE batches
    ADD COLUMN IF NOT EXISTS defect_count INT NOT NULL DEFAULT 0
    CHECK (defect_count >= 0);
