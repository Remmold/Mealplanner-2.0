-- "Day pace": an opt-in line on Today showing how much of the day has passed and
-- roughly what the user would have eaten by now if on track, built from their
-- meal times. NULL = off; otherwise {enabled, day_start, day_end, breakfast_start,
-- breakfast_end, lunch_start, lunch_end, dinner_start, dinner_end} as "HH:MM".
-- Kept apart from the goal form's fields so saving the form never resets it.
alter table hearth.body_profiles
    add column if not exists day_pace jsonb;
