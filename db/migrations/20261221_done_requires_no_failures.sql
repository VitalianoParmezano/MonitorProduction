CREATE OR REPLACE VIEW unit_progress AS
SELECT u.id AS id_unit, u.id_batch, b.id_product,
       EXISTS (
           SELECT 1
           FROM tech_process tp
           JOIN tech_characteristics c ON c.id_tech_operation = tp.id_tech_operation
           WHERE tp.id_product = b.id_product
       )
       AND NOT EXISTS (
           SELECT 1
           FROM tech_process tp
           JOIN tech_characteristics c ON c.id_tech_operation = tp.id_tech_operation
           WHERE tp.id_product = b.id_product
             AND NOT EXISTS (
                 SELECT 1 FROM results r
                 WHERE r.id_unit = u.id AND r.id_characteristic = c.id
             )
       )
       AND NOT EXISTS (
           SELECT 1 FROM unit_verdicts v
           WHERE v.id_unit = u.id AND v.is_ok IS FALSE
       ) AS is_done,
       EXISTS (SELECT 1 FROM unit_verdicts v
               WHERE v.id_unit = u.id AND v.is_ok IS FALSE) AS has_defect
FROM units u
JOIN batches b ON b.id = u.id_batch;
