-- Meal split: how the day's kcal target is shared across breakfast, lunch,
-- dinner and snacks, as whole percents adding up to 100 (0 = "I skip that
-- meal"). NULL = the default 25/30/35/10. Kept apart from the goal form's
-- fields so saving the form never resets it.
alter table hearth.body_profiles
    add column if not exists meal_split jsonb;
