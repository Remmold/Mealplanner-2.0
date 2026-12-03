-- Weight-loss journey: a calibration of the formula's daily burn from the user's
-- own weigh-ins + logged intake (set when they accept a weekly check-in), and
-- which week's check-in they last handled. Kept apart from the goal form's
-- fields so saving the form never resets the calibration.
alter table hearth.body_profiles
    add column if not exists tdee_adjust_kcal integer not null default 0
        check (tdee_adjust_kcal between -1500 and 1500),
    add column if not exists checkin_handled_week date;
