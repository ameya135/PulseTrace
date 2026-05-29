ALTER TABLE evaluation_results DROP CONSTRAINT IF EXISTS evaluation_results_tier_used_check;
ALTER TABLE evaluation_results ADD CONSTRAINT evaluation_results_tier_used_check
  CHECK (tier_used IN (1, 2, 3, 4));
