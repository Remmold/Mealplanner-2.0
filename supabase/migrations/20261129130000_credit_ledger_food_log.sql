-- AI food logging debits credits as action_type 'food_log'; the original check
-- constraint only knew the three meal-planning actions, so every debit 500'd.
alter table hearth.credit_ledger drop constraint if exists credit_ledger_action_type_check;
alter table hearth.credit_ledger add constraint credit_ledger_action_type_check
    check (action_type in ('recipe_gen', 'chat_turn', 'weekly_plan', 'food_log'));
